from __future__ import annotations

from pathlib import Path


def app_data_dir() -> Path:
    base = Path.home() / ".cv-qa"
    base.mkdir(parents=True, exist_ok=True)
    return base


DATA_DIR = app_data_dir()
DOCS_DIR = DATA_DIR / "docs"
INDEX_DIR = DATA_DIR / "index"
SYNC_DIR = DATA_DIR / "sync"

for _d in (DOCS_DIR, INDEX_DIR, SYNC_DIR):
    _d.mkdir(parents=True, exist_ok=True)

# Default Ollama URL (local-first)
OLLAMA_BASE_URL = "http://localhost:11434"

# Default collection name for Chroma
CHROMA_COLLECTION = "cv_chunks"

