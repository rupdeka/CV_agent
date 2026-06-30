from __future__ import annotations

import argparse
import os
import json
import math
import re
import sys
import urllib.error
import urllib.request
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Iterable

try:
    from docx import Document
except ImportError:  # pragma: no cover - depends on runtime
    Document = None

try:
    import pdfplumber
except ImportError:  # pragma: no cover - depends on runtime
    pdfplumber = None

try:
    from pypdf import PdfReader
except ImportError:  # pragma: no cover - depends on runtime
    PdfReader = None

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")


APP_DIR = Path(__file__).resolve().parent
DEFAULT_CV_DIR = APP_DIR / "cvs"
DEFAULT_INDEX_PATH = APP_DIR / ".cv_index.json"
DEFAULT_GENERATED_DIR = APP_DIR / "generated"
DEFAULT_ANSWER_PATH = DEFAULT_GENERATED_DIR / "answer.docx"
SUPPORTED_EXTENSIONS = {".txt", ".md", ".docx", ".pdf"}
INTENT_ALIASES = {
    "journals": {"journal", "journals", "publication", "publications", "article", "articles", "paper", "papers"},
    "institutions": {
        "affiliation",
        "affiliations",
        "college",
        "colleges",
        "employer",
        "employers",
        "employment",
        "institute",
        "institutes",
        "institution",
        "institutions",
        "organisation",
        "organisations",
        "organization",
        "organizations",
        "teaching",
        "university",
        "universities",
        "work",
        "working",
    },
}
QUERY_EXPANSIONS = {
    "journal": ["publication", "publications", "article", "articles", "paper", "papers", "elsevier", "wiley"],
    "journals": ["publication", "publications", "article", "articles", "paper", "papers", "elsevier", "wiley"],
    "institution": ["organization", "organisation", "university", "college", "institute", "employer", "employment", "teaching"],
    "institutions": ["organization", "organisation", "university", "college", "institute", "employer", "employment", "teaching"],
    "institutes": ["organization", "organisation", "university", "college", "institute", "employer", "employment", "teaching"],
    "working": ["organization", "organisation", "university", "college", "institute", "employer", "employment", "teaching"],
}
STOP_WORDS = {
    "a",
    "an",
    "and",
    "are",
    "as",
    "at",
    "be",
    "by",
    "for",
    "from",
    "has",
    "have",
    "i",
    "in",
    "is",
    "it",
    "my",
    "of",
    "on",
    "or",
    "that",
    "the",
    "this",
    "to",
    "was",
    "were",
    "what",
    "which",
    "with",
}


@dataclass(frozen=True)
class Chunk:
    id: str
    source: str
    chunk_no: int
    text: str
    tokens: list[str]


def tokenize(text: str) -> list[str]:
    words = re.findall(r"[a-zA-Z][a-zA-Z0-9+#.-]*", text.lower())
    return [word for word in words if word not in STOP_WORDS and len(word) > 1]


def read_text_file(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def read_docx_file(path: Path) -> str:
    if Document is None:
        raise RuntimeError(
            "Word parsing requires python-docx. Use the bundled Python runtime or install python-docx."
        )
    doc = Document(path)
    paragraphs = [p.text.strip() for p in doc.paragraphs if p.text.strip()]
    table_cells: list[str] = []
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                value = cell.text.strip()
                if value:
                    table_cells.append(value)
    return "\n".join(paragraphs + table_cells)


def read_pdf_file(path: Path) -> str:
    if pdfplumber is not None:
        with pdfplumber.open(path) as pdf:
            pages = [page.extract_text() or "" for page in pdf.pages]
        return "\n".join(page for page in pages if page.strip())

    if PdfReader is not None:
        reader = PdfReader(str(path))
        pages = [page.extract_text() or "" for page in reader.pages]
        return "\n".join(page for page in pages if page.strip())

    raise RuntimeError("PDF parsing requires pdfplumber or pypdf.")


def read_cv(path: Path) -> str:
    if path.suffix.lower() in {".txt", ".md"}:
        return read_text_file(path)
    if path.suffix.lower() == ".docx":
        return read_docx_file(path)
    if path.suffix.lower() == ".pdf":
        return read_pdf_file(path)
    raise ValueError(f"Unsupported file type: {path.suffix}")


def split_into_chunks(text: str, max_words: int = 140, overlap: int = 25) -> list[str]:
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n|\r\n\s*\r\n", text) if p.strip()]
    if not paragraphs:
        paragraphs = [text.strip()] if text.strip() else []

    chunks: list[str] = []
    current: list[str] = []

    for paragraph in paragraphs:
        words = paragraph.split()
        if len(current) + len(words) <= max_words:
            current.extend(words)
            continue

        if current:
            chunks.append(" ".join(current))
            current = current[-overlap:] if overlap else []

        while len(words) > max_words:
            chunks.append(" ".join(words[:max_words]))
            words = words[max_words - overlap :]
        current.extend(words)

    if current:
        chunks.append(" ".join(current))
    return chunks


def find_cv_files(cv_dir: Path) -> list[Path]:
    if not cv_dir.exists():
        return []
    return sorted(
        path
        for path in cv_dir.rglob("*")
        if path.is_file() and path.suffix.lower() in SUPPORTED_EXTENSIONS
    )


def build_index(cv_dir: Path, index_path: Path) -> list[Chunk]:
    chunks: list[Chunk] = []
    for path in find_cv_files(cv_dir):
        try:
            text = read_cv(path)
        except Exception as exc:
            print(f"Skipped {path.name}: {exc}", file=sys.stderr)
            continue
        relative_source = path.relative_to(cv_dir).as_posix()
        for chunk_no, chunk_text in enumerate(split_into_chunks(text), start=1):
            chunk_id = f"{relative_source}#{chunk_no}"
            chunks.append(
                Chunk(
                    id=chunk_id,
                    source=relative_source,
                    chunk_no=chunk_no,
                    text=chunk_text,
                    tokens=tokenize(chunk_text),
                )
            )

    index_path.write_text(
        json.dumps([asdict(chunk) for chunk in chunks], indent=2),
        encoding="utf-8",
    )
    return chunks


def load_index(index_path: Path) -> list[Chunk]:
    if not index_path.exists():
        raise FileNotFoundError(
            f"No index found at {index_path}. Run `python cv_agent.py index` first."
        )
    data = json.loads(index_path.read_text(encoding="utf-8"))
    return [Chunk(**item) for item in data]


def expand_query(query: str) -> str:
    tokens = tokenize(query)
    expanded = list(tokens)
    for token in tokens:
        expanded.extend(QUERY_EXPANSIONS.get(token, []))
    return " ".join(unique_preserve_order(expanded)) or query


def score_chunks(query: str, chunks: list[Chunk], limit: int) -> list[tuple[float, Chunk]]:
    query_tokens = tokenize(expand_query(query))
    if not query_tokens:
        return []

    doc_frequency: dict[str, int] = defaultdict(int)
    for chunk in chunks:
        for token in set(chunk.tokens):
            doc_frequency[token] += 1

    query_counts = Counter(query_tokens)
    total_chunks = max(len(chunks), 1)
    scored: list[tuple[float, Chunk]] = []

    for chunk in chunks:
        chunk_counts = Counter(chunk.tokens)
        score = 0.0
        for token, query_count in query_counts.items():
            if token not in chunk_counts:
                continue
            inverse_doc_freq = math.log((total_chunks + 1) / (doc_frequency[token] + 1)) + 1
            score += query_count * chunk_counts[token] * inverse_doc_freq
        if score > 0:
            scored.append((score, chunk))

    return sorted(scored, key=lambda item: item[0], reverse=True)[:limit]


def trim_snippet(text: str, max_chars: int = 420) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) <= max_chars:
        return text
    return text[: max_chars - 3].rsplit(" ", 1)[0] + "..."


def unique_preserve_order(values: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        cleaned = re.sub(r"\s+", " ", value).strip(" \t\r\n-•;,.")
        if not cleaned:
            continue
        key = cleaned.casefold()
        if key in seen:
            continue
        seen.add(key)
        result.append(cleaned)
    return result


def detect_intent(query: str) -> str | None:
    query_tokens = set(tokenize(query))
    for list_name, aliases in INTENT_ALIASES.items():
        if query_tokens & aliases:
            return list_name
    return None


def is_list_request(query: str) -> bool:
    query_lower = query.lower()
    return bool(re.search(r"\b(list|show|provide|give|extract)\b", query_lower))


def should_return_list(query: str, intent: str | None) -> bool:
    return bool(intent == "institutions" or (intent and is_list_request(query)))


def is_add_request(query: str) -> bool:
    return bool(re.search(r"\b(add|append|include|insert)\b", query.lower()))


def format_list(values: Iterable[str], list_name: str) -> str:
    items = unique_preserve_order(values)
    if not items:
        return f"No {list_name} found."
    return "\n".join(f"- {item}" for item in items)


def split_candidate_phrases(text: str) -> list[str]:
    text = re.sub(r"\s+", " ", text)
    parts = re.split(r"(?<=[.;])\s+|\s+\|\s+|(?:\s+-\s+)", text)
    return [part.strip() for part in parts if part.strip()]


def clean_journal_candidate(candidate: str) -> str:
    candidate = re.sub(r"^(selected\s+)?(journal articles|journals|publications|articles)\b\s*[:\-]?\s*", "", candidate, flags=re.I)
    candidate = re.sub(r"^(title|venue|published in)\s*[:\-]\s*", "", candidate, flags=re.I)
    candidate = re.sub(r",?\s*(?:Elsevier|Wiley|Springer|Nova Science)?\s*,?\s*(?:Vol\.?|pp\.?|p\.)\b.*$", "", candidate, flags=re.I)
    candidate = re.sub(r"\s*\(.*?\)\s*$", "", candidate)
    return candidate.strip(" ,.;:-")


def extract_journal_items(matches: list[tuple[float, Chunk]]) -> list[str]:
    journal_patterns = [
        r"\bADBU Journal of [A-Z][A-Za-z&,\- ]+?(?=,|\(|\[|\s+Vol\.?|\s+pp\.?|\s*$)",
        r"\bInternational Journal of [A-Z][A-Za-z&,\- ]+?(?=,|\(|\[|\s+Vol\.?|\s+pp\.?|\s*$)",
        r"(?<!International )(?<!ADBU )\bJournal of [A-Z][A-Za-z&,\- ]+?(?=,|\(|\[|\s+Vol\.?|\s+pp\.?|\s*$)",
        r"\bJ\. of [A-Z][A-Za-z&,\- ]+?(?=,|\(|\[|\s+Vol\.?|\s+pp\.?|\s*$)",
        r"\b(?:Computer Communications|Security and Communication Networks|Computers|AI)(?=,|\s+Vol\.?)",
    ]
    candidates: list[str] = []
    for _, chunk in matches:
        for pattern in journal_patterns:
            candidates.extend(clean_journal_candidate(match.group(0)) for match in re.finditer(pattern, chunk.text))
    return unique_journals(candidate.replace("J. of ", "Journal of ") for candidate in candidates)


def journal_key(candidate: str) -> str:
    value = candidate.casefold().replace("&", "and")
    value = re.sub(r"[^a-z0-9]+", " ", value)
    return value.strip()


def unique_journals(candidates: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for candidate in candidates:
        cleaned = re.sub(r"\s+", " ", candidate).strip(" ,.;:-")
        if not cleaned:
            continue
        key = journal_key(cleaned)
        if key in seen:
            continue
        seen.add(key)
        result.append(cleaned)
    return result


def extract_institution_items(matches: list[tuple[float, Chunk]]) -> list[str]:
    month = r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec|January|February|March|April|June|July|August|September|October|November|December)"
    patterns = [
        (rf"\bOrganization\s*:\s*([^:]+?)(?=\s+(?:\d{{1,2}}|{month}|Title|Funded|Students|Responsibilities|Organization|$))", False),
        (rf"\b((?:[A-Z][A-Za-z&.'-]+\s+){{0,5}}(?:University|Institute of Technology|Institute|College)(?:\s*\([A-Z]+\))?(?:,\s*[A-Z][A-Za-z .'-]+){{0,2}})\s+(?:{month}|\d{{1,2}}\s+{month}|20\d{{2}})", True),
    ]
    candidates: list[str] = []
    for _, chunk in matches:
        if not re.search(r"\b(organization|professional experience|teaching experience|research fellow|assistant professor|associate professor|internship)\b", chunk.text, flags=re.I):
            continue
        for pattern, needs_role_context in patterns:
            for match in re.finditer(pattern, chunk.text):
                following_text = chunk.text[match.end() : match.end() + 140]
                if needs_role_context and not re.search(
                    r"\b(assistant professor|associate professor|research fellow|teaching assistant|internship|students|responsibilities)\b",
                    following_text,
                    flags=re.I,
                ):
                    continue
                candidates.append(clean_institution_candidate(match.group(1)))
    return unique_institutions(candidates)


def clean_institution_candidate(candidate: str) -> str:
    candidate = re.sub(
        r"^(?:Administrative|TEACHING EXPERIENCE|PROFESSIONAL EXPERIENCE|RESEARCH EXPERIENCE|Ph\.\s*D\.|M\.Tech\.|B\.Tech\.|MCA|BCA|Big Data Analysis)\s+",
        "",
        candidate,
        flags=re.I,
    )
    candidate = re.sub(r"\s+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec|January|February|March|April|June|July|August|September|October|November|December)\b.*$", "", candidate)
    candidate = re.sub(r"\s+20\d{2}\b.*$", "", candidate)
    candidate = re.sub(r"\s+", " ", candidate).strip(" ,.;:-")
    generic = {"College", "University", "Institute", "Assam Private University"}
    if candidate in generic:
        return ""
    return candidate


def institution_key(candidate: str) -> str:
    value = re.sub(r"\([^)]*\)", "", candidate).casefold()
    value = value.replace("&", "and")
    value = value.split(",", 1)[0]
    value = re.sub(r"^the\s+", "", value)
    value = re.sub(r"[^a-z0-9]+", " ", value)
    return value.strip()


def unique_institutions(candidates: Iterable[str]) -> list[str]:
    by_key: dict[str, str] = {}
    for candidate in candidates:
        cleaned = re.sub(r"\s+", " ", candidate).strip(" ,.;:-")
        if not cleaned:
            continue
        key = institution_key(cleaned)
        if not key:
            continue
        current = by_key.get(key)
        if current is None or len(cleaned) > len(current):
            by_key[key] = cleaned
    return list(by_key.values())


def extract_items(intent: str, matches: list[tuple[float, Chunk]]) -> list[str]:
    if intent == "journals":
        return extract_journal_items(matches)
    if intent == "institutions":
        return extract_institution_items(matches)
    return []


def extract_added_item(query: str, intent: str) -> str | None:
    aliases = "|".join(sorted(INTENT_ALIASES.get(intent, {intent}), key=len, reverse=True))
    patterns = [
        rf"\b(?:add|append|include|insert)\b(?:\s+(?:a|an|new|another|the))*\s+(?:{aliases})\s*(?:named|called|:|-)?\s*(.+)$",
        rf"\b(?:add|append|include|insert)\b\s*(?:named|called|:|-)?\s*(.+?)\s+(?:to|in|into)\s+(?:my\s+)?(?:{aliases})\b",
    ]
    for pattern in patterns:
        match = re.search(pattern, query, flags=re.I)
        if match:
            item = match.group(1).strip(" .;:\"'")
            return item or None
    return None


def extract_response_text(response: dict) -> str:
    if isinstance(response.get("output_text"), str):
        return response["output_text"].strip()

    parts: list[str] = []
    for output in response.get("output", []):
        for content in output.get("content", []):
            text = content.get("text")
            if isinstance(text, str):
                parts.append(text)
    return "\n".join(parts).strip()


def call_openai(query: str, matches: list[tuple[float, Chunk]], model: str, use_web: bool) -> str:
    api_key = os.environ.get("OPENAI_API_KEY")
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY is not set.")

    context = "\n\n".join(
        f"Source: {chunk.source}, section {chunk.chunk_no}\n{chunk.text}"
        for _, chunk in matches
    )
    body = {
        "model": model,
        "instructions": (
            "You are a CV assistant. Answer only the user's requested result, with no evidence report. "
            "Use the local CV context as the source for personal facts. If web search is enabled, use it "
            "only to verify public context such as institution names, journal names, and wording."
        ),
        "input": f"User query:\n{query}\n\nLocal CV context:\n{context}",
    }
    if use_web:
        body["tools"] = [{"type": "web_search_preview"}]

    request = urllib.request.Request(
        "https://api.openai.com/v1/responses",
        data=json.dumps(body).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"OpenAI API error {exc.code}: {detail}") from exc

    text = extract_response_text(payload)
    if not text:
        raise RuntimeError("OpenAI response did not contain text.")
    return text


def make_answer(query: str, matches: list[tuple[float, Chunk]], use_llm: bool, use_web: bool, model: str) -> str:
    if not matches:
        return "No matching content found."

    if use_llm:
        return call_openai(query, matches, model, use_web)

    intent = detect_intent(query)
    if should_return_list(query, intent):
        return format_list(extract_items(intent, matches), intent)

    snippets = [trim_snippet(chunk.text, max_chars=260) for _, chunk in matches]
    return "\n".join(f"- {snippet}" for snippet in unique_preserve_order(snippets))


def resolve_output_path(out_value: str) -> Path:
    out_path = Path(out_value)
    if not out_path.is_absolute():
        out_path = DEFAULT_GENERATED_DIR / out_path
    out_path.parent.mkdir(parents=True, exist_ok=True)
    return out_path


def write_output(answer: str, out_path: Path) -> None:
    suffix = out_path.suffix.lower()
    try:
        if suffix in {"", ".txt", ".md"}:
            if suffix == "":
                out_path = out_path.with_suffix(".txt")
            out_path.write_text(answer, encoding="utf-8")
            return

        if suffix == ".docx":
            if Document is None:
                raise RuntimeError(
                    "Word export requires python-docx. Use the bundled Python runtime or install python-docx."
                )
            doc = Document()
            for line in answer.splitlines():
                if line.startswith("- "):
                    doc.add_paragraph(line[2:], style="List Bullet")
                elif line.strip():
                    doc.add_paragraph(line.strip())
                else:
                    doc.add_paragraph("")
            doc.save(out_path)
            return
    except PermissionError as exc:
        raise PermissionError(
            f"Could not write {out_path}. Close the file if it is open, or use --out with another file name."
        ) from exc

    raise ValueError("Output file must end with .txt, .md, or .docx")


def cmd_index(args: argparse.Namespace) -> int:
    cv_dir = Path(args.cv_dir).resolve()
    index_path = Path(args.index).resolve()
    chunks = build_index(cv_dir, index_path)
    print(f"Indexed {len(chunks)} sections from {len(find_cv_files(cv_dir))} CV file(s).")
    print(f"Index: {index_path}")
    return 0


def cmd_ask(args: argparse.Namespace) -> int:
    chunks = load_index(Path(args.index).resolve())
    intent = detect_intent(args.query)
    if intent and is_add_request(args.query):
        item = extract_added_item(args.query, intent)
        if not item:
            raise ValueError(f"Could not identify the item to add. Try: add {intent} \"Name\"")
        matches = score_chunks(" ".join(INTENT_ALIASES[intent]), chunks, args.limit)
        existing_items = extract_items(intent, matches)
        updated_items = unique_preserve_order([*existing_items, item])
        answer = format_list(updated_items, intent)
    else:
        limit = max(args.limit, 20) if should_return_list(args.query, intent) else args.limit
        matches = score_chunks(args.query, chunks, limit)
        answer = make_answer(args.query, matches, args.llm, args.web, args.model)
    print(answer)
    if args.out.lower() != "none":
        write_output(answer, resolve_output_path(args.out))
    return 0


def cmd_add(args: argparse.Namespace) -> int:
    intent = args.list_name.lower()
    if intent not in INTENT_ALIASES:
        raise ValueError(f"Unsupported list: {intent}")
    item = " ".join(args.item).strip()
    if not item:
        raise ValueError("Provide an item to add.")
    chunks = load_index(Path(args.index).resolve())
    matches = score_chunks(" ".join(INTENT_ALIASES[intent]), chunks, args.limit)
    updated_items = unique_preserve_order([*extract_items(intent, matches), item])
    answer = format_list(updated_items, intent)
    print(answer)
    write_output(answer, resolve_output_path(args.out))
    return 0


def cmd_list(args: argparse.Namespace) -> int:
    chunks = load_index(Path(args.index).resolve())
    by_source: dict[str, int] = defaultdict(int)
    for chunk in chunks:
        by_source[chunk.source] += 1
    if not by_source:
        print("No CV sections indexed yet.")
        return 0
    for source, count in sorted(by_source.items()):
        print(f"{source}: {count} section(s)")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Search and draft from multiple CV versions.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    index_parser = subparsers.add_parser("index", help="Index CV files.")
    index_parser.add_argument(
        "--index",
        default=str(DEFAULT_INDEX_PATH),
        help="Path to the JSON index file.",
    )
    index_parser.add_argument("--cv-dir", default=str(DEFAULT_CV_DIR), help="Folder containing CV files.")
    index_parser.set_defaults(func=cmd_index)

    ask_parser = subparsers.add_parser("ask", help="Ask a question about indexed CVs.")
    ask_parser.add_argument(
        "--index",
        default=str(DEFAULT_INDEX_PATH),
        help="Path to the JSON index file.",
    )
    ask_parser.add_argument("query", help="Question or drafting instruction.")
    ask_parser.add_argument("--limit", type=int, default=5, help="Number of evidence sections to return.")
    ask_parser.add_argument(
        "--out",
        default=str(DEFAULT_ANSWER_PATH),
        help='Output file name or path ending in .txt, .md, or .docx. Use "--out none" to skip file output.',
    )
    ask_parser.add_argument("--llm", action="store_true", help="Use OpenAI for semantic answer generation.")
    ask_parser.add_argument("--web", action="store_true", help="Allow OpenAI web search for public-context verification.")
    ask_parser.add_argument("--model", default="gpt-4.1-mini", help="OpenAI model to use with --llm.")
    ask_parser.set_defaults(func=cmd_ask)

    add_parser = subparsers.add_parser("add", help="Add an item to a saved result list.")
    add_parser.add_argument(
        "--index",
        default=str(DEFAULT_INDEX_PATH),
        help="Path to the JSON index file.",
    )
    add_parser.add_argument("list_name", choices=sorted(INTENT_ALIASES), help="List to update in the answer file.")
    add_parser.add_argument("item", nargs="+", help="Item text to add.")
    add_parser.add_argument("--limit", type=int, default=8, help="Number of evidence sections to use.")
    add_parser.add_argument(
        "--out",
        default=str(DEFAULT_ANSWER_PATH),
        help="Output file name or path ending in .txt, .md, or .docx.",
    )
    add_parser.set_defaults(func=cmd_add)

    list_parser = subparsers.add_parser("list", help="List indexed CV files.")
    list_parser.add_argument(
        "--index",
        default=str(DEFAULT_INDEX_PATH),
        help="Path to the JSON index file.",
    )
    list_parser.set_defaults(func=cmd_list)
    return parser


def main(argv: Iterable[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
