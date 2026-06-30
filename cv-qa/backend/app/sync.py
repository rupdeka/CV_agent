from __future__ import annotations

import base64
import json
import os
import shutil
import threading
from datetime import datetime, timezone
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from watchdog.events import FileSystemEventHandler
from watchdog.observers import Observer

from .config import INDEX_DIR, SYNC_DIR
from .models import SyncStatus


_STATE_PATH = SYNC_DIR / "sync_state.json"
_OBSERVER: Observer | None = None
_LOCK = threading.Lock()


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _load_state() -> dict:
    if not _STATE_PATH.exists():
        return {
            "sync_folder": str(SYNC_DIR / "out"),
            "last_sync_at": None,
            "last_pull_at": None,
            "last_error": None,
        }
    return json.loads(_STATE_PATH.read_text(encoding="utf-8"))


def _save_state(state: dict) -> None:
    _STATE_PATH.write_text(json.dumps(state, indent=2), encoding="utf-8")


def _key_path() -> Path:
    return SYNC_DIR / "sync_key.b64"


def _get_or_create_key() -> bytes:
    kp = _key_path()
    if kp.exists():
        return base64.b64decode(kp.read_text(encoding="utf-8").strip())
    key = AESGCM.generate_key(bit_length=256)
    kp.write_text(base64.b64encode(key).decode("ascii"), encoding="utf-8")
    return key


def _encrypt_bytes(plain: bytes, key: bytes) -> dict:
    aes = AESGCM(key)
    nonce = os.urandom(12)
    cipher = aes.encrypt(nonce, plain, associated_data=None)
    return {"nonce": base64.b64encode(nonce).decode("ascii"), "ciphertext": base64.b64encode(cipher).decode("ascii")}


def _decrypt_bytes(payload: dict, key: bytes) -> bytes:
    aes = AESGCM(key)
    nonce = base64.b64decode(payload["nonce"])
    cipher = base64.b64decode(payload["ciphertext"])
    return aes.decrypt(nonce, cipher, associated_data=None)


def configure_sync_folder(sync_folder: str) -> SyncStatus:
    st = _load_state()
    st["sync_folder"] = sync_folder
    st["last_error"] = None
    _save_state(st)
    start_watcher()  # restart watcher on new folder
    return get_status()


def get_status() -> SyncStatus:
    st = _load_state()
    return SyncStatus(sync_folder=st["sync_folder"], last_sync_at=st.get("last_sync_at"), last_error=st.get("last_error"))


def _parse_iso(ts: str | None) -> datetime | None:
    if not ts:
        return None
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except Exception:
        return None


def _remote_manifest(folder: Path) -> dict | None:
    p = folder / "manifest.json"
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None


def pull_if_newer() -> None:
    """
    If the cloud folder has a newer manifest than our local last_pull_at/last_sync_at,
    decrypt and restore INDEX_DIR from the encrypted artifact.
    """
    st = _load_state()
    folder = Path(st["sync_folder"])
    if not folder.exists():
        return

    manifest = _remote_manifest(folder)
    if not manifest:
        return
    remote_ts = _parse_iso(manifest.get("created_at"))
    if not remote_ts:
        return

    local_ts = _parse_iso(st.get("last_pull_at")) or _parse_iso(st.get("last_sync_at"))
    if local_ts and remote_ts <= local_ts:
        return

    enc_path = folder / "index.enc.json"
    if not enc_path.exists():
        return

    key = _get_or_create_key()
    payload = json.loads(enc_path.read_text(encoding="utf-8"))
    blob = _decrypt_bytes(payload, key)
    _unpack_index(blob)

    st["last_pull_at"] = manifest.get("created_at")
    st["last_error"] = None
    _save_state(st)


def _pack_index() -> bytes:
    """
    Pack index directory into a single bytes blob (zip-like by shutil make_archive).
    We implement via a temp dir + zip archive produced in SYNC_DIR, then return bytes.
    """
    tmp = SYNC_DIR / "_tmp_pack"
    if tmp.exists():
        shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True, exist_ok=True)

    # Copy index dir to temp snapshot
    snap = tmp / "index"
    if snap.exists():
        shutil.rmtree(snap, ignore_errors=True)
    shutil.copytree(INDEX_DIR, snap, dirs_exist_ok=True)

    archive_base = tmp / "index_snapshot"
    archive_path = shutil.make_archive(str(archive_base), "zip", root_dir=str(tmp), base_dir="index")
    blob = Path(archive_path).read_bytes()
    return blob


def _unpack_index(blob: bytes) -> None:
    tmp = SYNC_DIR / "_tmp_unpack"
    if tmp.exists():
        shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True, exist_ok=True)

    zip_path = tmp / "index_snapshot.zip"
    zip_path.write_bytes(blob)
    shutil.unpack_archive(str(zip_path), str(tmp / "out"), "zip")

    out_index = tmp / "out"
    if INDEX_DIR.exists():
        shutil.rmtree(INDEX_DIR, ignore_errors=True)
    shutil.copytree(out_index, INDEX_DIR, dirs_exist_ok=True)


def sync_now() -> SyncStatus:
    st = _load_state()
    folder = Path(st["sync_folder"])
    folder.mkdir(parents=True, exist_ok=True)

    key = _get_or_create_key()
    try:
        # First, if remote is newer (e.g., other device), pull it locally.
        pull_if_newer()

        # Always write local -> cloud encrypted artifacts
        blob = _pack_index()
        payload = _encrypt_bytes(blob, key)
        (folder / "index.enc.json").write_text(json.dumps(payload), encoding="utf-8")

        manifest = {"created_at": _utc_now_iso(), "format": "cv-qa-index-zip-aesgcm", "version": 1}
        (folder / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")

        st["last_sync_at"] = manifest["created_at"]
        st["last_error"] = None
        _save_state(st)
    except Exception as e:
        st["last_error"] = str(e)
        _save_state(st)

    return get_status()


class _SyncEventHandler(FileSystemEventHandler):
    def on_modified(self, event):  # type: ignore[override]
        if event.is_directory:
            return
        name = Path(event.src_path).name.lower()
        if name in {"manifest.json", "index.enc.json"}:
            # Remote changed; pull if newer.
            with _LOCK:
                try:
                    pull_if_newer()
                except Exception:
                    pass


def start_watcher() -> None:
    global _OBSERVER
    st = _load_state()
    folder = Path(st["sync_folder"])
    try:
        folder.mkdir(parents=True, exist_ok=True)
    except Exception:
        return

    # restart watcher
    if _OBSERVER is not None:
        try:
            _OBSERVER.stop()
            _OBSERVER.join(timeout=2)
        except Exception:
            pass
        _OBSERVER = None

    handler = _SyncEventHandler()
    obs = Observer()
    obs.schedule(handler, str(folder), recursive=False)
    obs.daemon = True
    obs.start()
    _OBSERVER = obs

