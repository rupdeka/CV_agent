from __future__ import annotations

import httpx

from .config import OLLAMA_BASE_URL


def _hint(model: str) -> str:
    return (
        "Make sure Ollama is running and the model is pulled:\n"
        f"  ollama pull {model}\n"
        f"Ollama URL: {OLLAMA_BASE_URL}\n"
    )


def embed_texts_sync(texts: list[str], model: str = "nomic-embed-text") -> list[list[float]]:
    """
    Sync embedding helper for use in non-async code paths.
    """
    try:
        with httpx.Client(base_url=OLLAMA_BASE_URL, timeout=60) as client:
            out: list[list[float]] = []
            for t in texts:
                r = client.post("/api/embeddings", json={"model": model, "prompt": t})
                r.raise_for_status()
                data = r.json()
                out.append(data["embedding"])
            return out
    except Exception as e:
        raise RuntimeError(f"Ollama embeddings call failed.\n{_hint(model)}Original error: {e}") from e


async def embed_texts(texts: list[str], model: str = "nomic-embed-text") -> list[list[float]]:
    """
    Uses Ollama embeddings API.
    If embedding model isn't available locally, caller should fall back.
    """
    async with httpx.AsyncClient(base_url=OLLAMA_BASE_URL, timeout=60) as client:
        out: list[list[float]] = []
        for t in texts:
            r = await client.post("/api/embeddings", json={"model": model, "prompt": t})
            r.raise_for_status()
            data = r.json()
            out.append(data["embedding"])
        return out


def chat_sync(model: str, prompt: str) -> str:
    try:
        with httpx.Client(base_url=OLLAMA_BASE_URL, timeout=120) as client:
            r = client.post(
                "/api/generate",
                json={
                    "model": model,
                    "prompt": prompt,
                    "stream": False,
                    "options": {"temperature": 0.2},
                },
            )
            r.raise_for_status()
            return r.json().get("response", "")
    except Exception as e:
        raise RuntimeError(f"Ollama generate call failed.\n{_hint(model)}Original error: {e}") from e


async def chat(model: str, prompt: str) -> str:
    try:
        async with httpx.AsyncClient(base_url=OLLAMA_BASE_URL, timeout=120) as client:
            r = await client.post(
                "/api/generate",
                json={
                    "model": model,
                    "prompt": prompt,
                    "stream": False,
                    "options": {"temperature": 0.2},
                },
            )
            r.raise_for_status()
            return r.json().get("response", "")
    except Exception as e:
        raise RuntimeError(f"Ollama generate call failed.\n{_hint(model)}Original error: {e}") from e

