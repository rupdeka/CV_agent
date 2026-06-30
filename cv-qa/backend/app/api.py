from __future__ import annotations

from fastapi import APIRouter, File, Form, HTTPException, UploadFile

from . import ingest, index as index_mod, qa, sync as sync_mod
from .models import AskRequest, AskResponse, IngestResponse, SyncStatus

router = APIRouter()


@router.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/documents")
def list_documents() -> list[dict]:
    return [d.model_dump() for d in ingest.list_documents()]


@router.post("/ingest", response_model=IngestResponse)
async def ingest_files(files: list[UploadFile] = File(...)) -> IngestResponse:
    if not files:
        raise HTTPException(status_code=400, detail="No files uploaded")
    try:
        ingested = await ingest.ingest_uploads(files)
        # Update vector index for newly ingested documents
        for d in ingested:
            index_mod.upsert_document(d.doc_id)
        return IngestResponse(ingested=ingested)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except RuntimeError as e:
        # Typically embedding/runtime issues (e.g., Ollama not running)
        raise HTTPException(status_code=400, detail=str(e)) from e
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Unexpected ingest error: {e}") from e


@router.post("/ask", response_model=AskResponse)
async def ask(req: AskRequest) -> AskResponse:
    if not index_mod.has_index():
        raise HTTPException(status_code=400, detail="No index yet. Ingest documents first.")
    try:
        return await qa.answer_question(req)
    except RuntimeError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Unexpected ask error: {e}") from e


@router.get("/sync/status", response_model=SyncStatus)
def sync_status() -> SyncStatus:
    return sync_mod.get_status()


@router.post("/sync/configure", response_model=SyncStatus)
def sync_configure(sync_folder: str = Form(...)) -> SyncStatus:
    return sync_mod.configure_sync_folder(sync_folder)


@router.post("/sync/now", response_model=SyncStatus)
def sync_now() -> SyncStatus:
    return sync_mod.sync_now()

