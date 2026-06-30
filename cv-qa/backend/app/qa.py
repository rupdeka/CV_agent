from __future__ import annotations

import re

from . import index as index_mod, ingest
from .models import AskRequest, AskResponse, Citation
from .ollama import chat
from .text_normalize import expand_abbreviations


def _distance_to_score(distance: float | None) -> float | None:
    # Chroma distance depends on metric; we map smaller distance => higher score.
    if distance is None:
        return None
    return float(1.0 / (1.0 + max(distance, 0.0)))


def _build_context(chunks: list[dict]) -> tuple[str, list[Citation]]:
    citations: list[Citation] = []
    blocks: list[str] = []

    # Load filename lookup once
    doc_lookup = {d.doc_id: d.filename for d in ingest.list_documents()}

    for idx, ch in enumerate(chunks, start=1):
        meta = ch.get("metadata", {}) or {}
        doc_id = meta.get("doc_id") or (ch.get("chunk_id", "").split(":")[0] if ch.get("chunk_id") else "")
        filename = doc_lookup.get(doc_id, doc_id)
        page = meta.get("page", None)
        start_char = meta.get("start_char", None)
        end_char = meta.get("end_char", None)
        snippet = (ch.get("text") or "").strip()
        distance = ch.get("distance", None)
        score = _distance_to_score(distance)

        citations.append(
            Citation(
                doc_id=str(doc_id),
                filename=str(filename),
                chunk_id=str(ch.get("chunk_id")),
                page=page if isinstance(page, int) else None,
                start_char=int(start_char) if isinstance(start_char, int) else None,
                end_char=int(end_char) if isinstance(end_char, int) else None,
                snippet=snippet[:800],
                score=score,
            )
        )

        blocks.append(
            "\n".join(
                [
                    f"[{idx}] source: {filename}",
                    f"[{idx}] page: {page}" if page else f"[{idx}] page: n/a",
                    f"[{idx}] text: {snippet}",
                ]
            )
        )

    return "\n\n".join(blocks), citations


def _grounded_prompt(query: str, context: str, include_global: bool) -> str:
    mode = "grounded_plus_general" if include_global else "grounded"
    guard = (
        "You are an assistant answering questions about the user's CV(s).\n"
        "You MUST follow these rules:\n"
        "1) Use ONLY the provided CONTEXT to answer CV facts. Do not invent details.\n"
        "2) If the CONTEXT does not contain enough evidence, reply exactly with:\n"
        "   NOT_FOUND_IN_CVS\n"
        "3) Keep answers concise and factual.\n"
        "4) When you state a CV fact, cite it using bracket ids like [1] [2].\n"
    )
    if include_global:
        guard += (
            "5) You MAY add clearly labeled general guidance, but keep CV facts grounded in CONTEXT.\n"
            "   Separate sections:\n"
            "   - CV-grounded answer:\n"
            "   - General guidance (optional):\n"
        )

    return (
        f"{guard}\n"
        f"MODE: {mode}\n\n"
        "CONTEXT:\n"
        f"{context}\n\n"
        "QUESTION:\n"
        f"{query}\n\n"
        "ANSWER:\n"
    )


_DOB_PATTERNS = [
    re.compile(r"\bDOB\b[:\- ]+(?P<val>[0-9]{1,2}[\/\-.][0-9]{1,2}[\/\-.][0-9]{2,4})", re.IGNORECASE),
    re.compile(r"\bdate of birth\b[:\- ]+(?P<val>[0-9]{1,2}[\/\-.][0-9]{1,2}[\/\-.][0-9]{2,4})", re.IGNORECASE),
]


def _try_field_lookup(query: str) -> AskResponse | None:
    """
    Lightweight deterministic fallback for common personal fields that may be written
    as abbreviations/labels and can be missed by embeddings.
    """
    q = expand_abbreviations(query).lower()
    wants_dob = ("date of birth" in q) or ("dob" in q)
    if not wants_dob:
        return None

    doc_lookup = {d.doc_id: d.filename for d in ingest.list_documents()}
    for d in ingest.list_documents():
        for page_rec in ingest.iter_extracted_pages(d.doc_id):
            page = page_rec.get("page", None)
            text = page_rec.get("text", "") or ""
            t = expand_abbreviations(text)
            for pat in _DOB_PATTERNS:
                m = pat.search(t)
                if not m:
                    continue
                val = m.group("val").strip()
                start = max(0, m.start() - 80)
                end = min(len(t), m.end() + 80)
                snippet = t[start:end].strip()
                cit = Citation(
                    doc_id=d.doc_id,
                    filename=doc_lookup.get(d.doc_id, d.doc_id),
                    chunk_id=f"{d.doc_id}:field:DOB",
                    page=page if isinstance(page, int) else None,
                    start_char=start,
                    end_char=end,
                    snippet=snippet[:800],
                    score=None,
                )
                return AskResponse(
                    answer=f"Your date of birth is {val}. [1]",
                    mode="grounded",
                    citations=[cit],
                    refusal=False,
                )
    return None


async def answer_question(req: AskRequest) -> AskResponse:
    field = _try_field_lookup(req.query)
    if field is not None:
        # Respect include_global_knowledge flag by just returning grounded for factual fields.
        return field

    expanded_query = expand_abbreviations(req.query)
    chunks = index_mod.query_similar(expanded_query, top_k=req.top_k)
    context, citations = _build_context(chunks)

    # If we retrieved almost nothing, refuse early.
    if not context.strip():
        return AskResponse(
            answer="I can’t find that in the ingested CVs yet. Upload/ingest the relevant CV(s) and try again.",
            mode="grounded_plus_general" if req.include_global_knowledge else "grounded",
            citations=[],
            refusal=True,
        )

    prompt = _grounded_prompt(req.query, context, req.include_global_knowledge)
    raw = (await chat(req.model, prompt)).strip()

    if raw == "NOT_FOUND_IN_CVS":
        return AskResponse(
            answer="I can’t find that in the ingested CVs (no supporting evidence in retrieved passages).",
            mode="grounded_plus_general" if req.include_global_knowledge else "grounded",
            citations=citations,
            refusal=True,
        )

    return AskResponse(
        answer=raw,
        mode="grounded_plus_general" if req.include_global_knowledge else "grounded",
        citations=citations,
        refusal=False,
    )

