from __future__ import annotations

import hashlib
import io
import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

from fastapi import UploadFile
from pypdf import PdfReader
from docx import Document as DocxDocument

from .config import DOCS_DIR
from .models import DocumentInfo
from .text_normalize import expand_abbreviations


_WS_RE = re.compile(r"\s+")


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _safe_filename(name: str) -> str:
    name = name.replace("\\", "_").replace("/", "_")
    name = re.sub(r"[^A-Za-z0-9._ -]+", "_", name)
    return name.strip() or "document"


def _normalize_text(text: str) -> str:
    text = text.replace("\u00ad", "")  # soft hyphen
    text = text.replace("\x00", "")
    text = _WS_RE.sub(" ", text).strip()
    text = expand_abbreviations(text)
    return text


def _chunk_text(text: str, chunk_size: int = 900, overlap: int = 140) -> list[tuple[int, int, str]]:
    """
    Returns list of (start_char, end_char, chunk_text).
    Chunk boundaries are approximate; overlap ensures better recall.
    """
    if not text:
        return []
    chunks: list[tuple[int, int, str]] = []
    i = 0
    n = len(text)
    while i < n:
        end = min(n, i + chunk_size)
        chunk = text[i:end]
        chunks.append((i, end, chunk))
        if end == n:
            break
        i = max(0, end - overlap)
    return chunks


def _extract_pdf(file_bytes: bytes) -> list[dict]:
    reader = PdfReader(io.BytesIO(file_bytes))
    pages = []
    for idx, page in enumerate(reader.pages, start=1):
        raw = page.extract_text() or ""
        text = _normalize_text(raw)
        if text:
            pages.append({"page": idx, "text": text})
    return pages


def _extract_docx(file_bytes: bytes) -> list[dict]:
    doc = DocxDocument(io.BytesIO(file_bytes))
    paras = []
    for p in doc.paragraphs:
        t = _normalize_text(p.text or "")
        if t:
            paras.append(t)
    text = _normalize_text("\n".join(paras))
    return [{"page": None, "text": text}] if text else []


def _save_doc(doc_id: str, filename: str, sha256: str, raw_bytes: bytes, extracted: list[dict]) -> None:
    doc_dir = DOCS_DIR / doc_id
    doc_dir.mkdir(parents=True, exist_ok=True)
    (doc_dir / "original.bin").write_bytes(raw_bytes)
    meta = {
        "doc_id": doc_id,
        "filename": filename,
        "sha256": sha256,
        "created_at": _utc_now_iso(),
        "extracted": extracted,
    }
    (doc_dir / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")


def _load_doc_meta(doc_dir: Path) -> dict | None:
    p = doc_dir / "meta.json"
    if not p.exists():
        return None
    return json.loads(p.read_text(encoding="utf-8"))


def list_documents() -> list[DocumentInfo]:
    docs: list[DocumentInfo] = []
    if not DOCS_DIR.exists():
        return []
    for d in sorted(DOCS_DIR.iterdir(), key=lambda p: p.name):
        if not d.is_dir():
            continue
        meta = _load_doc_meta(d)
        if not meta:
            continue
        docs.append(
            DocumentInfo(
                doc_id=meta["doc_id"],
                filename=meta["filename"],
                sha256=meta["sha256"],
                num_chunks=int(meta.get("num_chunks", 0)),
                created_at=meta["created_at"],
            )
        )
    return docs


async def ingest_uploads(files: list[UploadFile]) -> list[DocumentInfo]:
    ingested: list[DocumentInfo] = []
    for f in files:
        raw = await f.read()
        if not raw:
            continue
        filename = _safe_filename(f.filename or "document")
        sha256 = _sha256_bytes(raw)
        doc_id = sha256[:16]

        ext = (Path(filename).suffix or "").lower()
        if ext == ".pdf":
            extracted = _extract_pdf(raw)
        elif ext == ".docx":
            extracted = _extract_docx(raw)
        else:
            raise ValueError(f"Unsupported file type: {ext}")

        _save_doc(doc_id, filename, sha256, raw, extracted)
        ingested.append(
            DocumentInfo(
                doc_id=doc_id,
                filename=filename,
                sha256=sha256,
                num_chunks=0,
                created_at=_utc_now_iso(),
            )
        )

    return ingested


def iter_extracted_pages(doc_id: str) -> Iterable[dict]:
    meta = _load_doc_meta(DOCS_DIR / doc_id)
    if not meta:
        return []
    return meta.get("extracted", [])


def update_num_chunks(doc_id: str, num_chunks: int) -> None:
    doc_dir = DOCS_DIR / doc_id
    meta = _load_doc_meta(doc_dir)
    if not meta:
        return
    meta["num_chunks"] = int(num_chunks)
    (doc_dir / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")


def build_chunks_for_doc(doc_id: str) -> list[dict]:
    """
    Builds chunk records with page mapping when available.
    Each record has: chunk_id, text, page, start_char, end_char.
    """
    out: list[dict] = []
    chunk_idx = 0
    for page_rec in iter_extracted_pages(doc_id):
        page = page_rec.get("page", None)
        text = page_rec.get("text", "")
        for start, end, chunk_text in _chunk_text(text):
            out.append(
                {
                    "chunk_id": f"{doc_id}:{chunk_idx}",
                    "text": chunk_text,
                    "page": page,
                    "start_char": start,
                    "end_char": end,
                }
            )
            chunk_idx += 1
    return out

