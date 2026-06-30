## CV Q&A (local-first)

Local-first app to ingest PDFs/DOCX CVs, build a searchable knowledge base, and answer questions with grounded citations using an LLM (recommended: Llama 3 via Ollama).

### What you get
- Import one or multiple CV files (PDF, DOCX)
- Ask any question in a chat UI
- Answers are **grounded** in retrieved CV passages (with citations), or the app refuses when evidence is missing
- Automatic sync of **encrypted** index artifacts to a cloud-synced folder (CV files stay local)

### Repo structure
- `backend/`: FastAPI API server (ingestion, indexing, Q&A, sync)
- `frontend/`: local static web UI (served by backend)

### Requirements (recommended)
- Windows 10/11
- Python 3.11+
- Ollama (optional but recommended) with a Llama 3 model pulled

### Run (once dependencies are installed)
Backend:
- `python -m venv .venv`
- `.venv\\Scripts\\activate`
- `pip install -r backend\\requirements.txt`
- `uvicorn backend.app.main:app --reload`

Then open:
- `http://127.0.0.1:8000/`

