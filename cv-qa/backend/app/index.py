from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import chromadb
from chromadb.config import Settings

from .config import CHROMA_COLLECTION, INDEX_DIR
from . import ingest
from .ollama import embed_texts_sync


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _client() -> chromadb.PersistentClient:
    INDEX_DIR.mkdir(parents=True, exist_ok=True)
    return chromadb.PersistentClient(path=str(INDEX_DIR), settings=Settings(anonymized_telemetry=False))


def _collection():
    c = _client()
    return c.get_or_create_collection(name=CHROMA_COLLECTION, metadata={"created_at": _utc_now_iso()})


def has_index() -> bool:
    try:
        col = _collection()
        # Chroma doesn't expose a cheap "exists" check; count is okay for now.
        return (col.count() or 0) > 0
    except Exception:
        return False


def reset_index() -> None:
    c = _client()
    try:
        c.delete_collection(CHROMA_COLLECTION)
    except Exception:
        pass
    _collection()


def upsert_document(doc_id: str) -> int:
    """
    Builds chunks for doc_id and upserts them into Chroma.
    Returns number of chunks stored.
    """
    col = _collection()
    chunks = ingest.build_chunks_for_doc(doc_id)
    if not chunks:
        return 0

    ids = [ch["chunk_id"] for ch in chunks]
    docs = [ch["text"] for ch in chunks]
    metadatas = [
        {
            "doc_id": doc_id,
            "page": ch["page"],
            "start_char": ch["start_char"],
            "end_char": ch["end_char"],
        }
        for ch in chunks
    ]

    # Use explicit embeddings (local Ollama) so storage+query use the same model.
    try:
        embeddings = embed_texts_sync(docs)
    except Exception as e:
        raise RuntimeError(
            "Embeddings failed. Make sure Ollama is running and you pulled the embedding model:\n"
            "  ollama pull nomic-embed-text\n"
            f"Original error: {e}"
        ) from e
    col.upsert(ids=ids, documents=docs, metadatas=metadatas, embeddings=embeddings)
    ingest.update_num_chunks(doc_id, len(chunks))
    return len(chunks)


def upsert_all_documents() -> dict[str, int]:
    out: dict[str, int] = {}
    for d in ingest.list_documents():
        out[d.doc_id] = upsert_document(d.doc_id)
    return out


def query_similar(query: str, top_k: int = 6) -> list[dict]:
    col = _collection()
    try:
        q_emb = embed_texts_sync([query])[0]
    except Exception as e:
        raise RuntimeError(
            "Query embedding failed. Make sure Ollama is running and you pulled the embedding model:\n"
            "  ollama pull nomic-embed-text\n"
            f"Original error: {e}"
        ) from e
    # Note: some Chroma versions don't accept "ids" in include; ids are returned by default.
    res = col.query(query_embeddings=[q_emb], n_results=top_k, include=["documents", "metadatas", "distances"])
    docs = res.get("documents", [[]])[0]
    metas = res.get("metadatas", [[]])[0]
    dists = res.get("distances", [[]])[0]
    ids = res.get("ids", [[]])[0]

    out: list[dict] = []
    for i in range(len(ids)):
        out.append(
            {
                "chunk_id": ids[i],
                "text": docs[i],
                "metadata": metas[i] or {},
                "distance": dists[i] if dists else None,
            }
        )
    return out


def export_index_snapshot(snapshot_dir: Path) -> None:
    """
    Export a simple snapshot of the index for encryption/sync.
    For now, copy the entire chroma persistence directory.
    """
    snapshot_dir.mkdir(parents=True, exist_ok=True)
    manifest = {
        "format": "chroma_persist_dir",
        "collection": CHROMA_COLLECTION,
        "created_at": _utc_now_iso(),
    }
    (snapshot_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")

