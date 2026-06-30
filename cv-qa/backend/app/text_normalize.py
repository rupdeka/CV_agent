from __future__ import annotations

import json
import re
from pathlib import Path


_DEFAULT_EXPANSIONS: dict[str, list[str]] = {
    # Common CV/HR abbreviations
    "dob": ["date of birth", "birth date"],
    "yoe": ["years of experience"],
    "exp": ["experience"],
    "edu": ["education"],
    "cgpa": ["cumulative grade point average", "grade point average"],
    "gpa": ["grade point average"],
    "cv": ["resume"],
    "ctc": ["cost to company", "salary"],
    "np": ["notice period"],
    "loc": ["location"],
    "ph": ["phone", "phone number"],
}


def _load_user_expansions() -> dict[str, list[str]]:
    """
    Optional user dictionary at backend/app/resources/expansions.json
    (kept in repo so you can customize).
    """
    p = Path(__file__).resolve().parent / "resources" / "expansions.json"
    if not p.exists():
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return {}
    out: dict[str, list[str]] = {}
    for k, v in (data or {}).items():
        key = str(k).strip().lower()
        if not key:
            continue
        if isinstance(v, list):
            vals = [str(x).strip() for x in v if str(x).strip()]
        else:
            vals = [str(v).strip()] if str(v).strip() else []
        if vals:
            out[key] = vals
    return out


def expansions() -> dict[str, list[str]]:
    user = _load_user_expansions()
    merged = dict(_DEFAULT_EXPANSIONS)
    merged.update(user)
    return merged


_DOTTED_ACRONYM_RE = re.compile(r"\b(?:[A-Za-z][.\- ]+){1,}[A-Za-z]\b")


def _canonicalize_acronyms(text: str) -> str:
    """
    Turns dotted/spaced acronyms into a single token:
      - "D.O.B" / "D-O-B" / "D O B" -> "DOB"
    This helps abbreviation expansion + retrieval.
    """
    def repl(m: re.Match) -> str:
        s = m.group(0)
        letters = re.findall(r"[A-Za-z]", s)
        return "".join(letters) if letters else s

    return _DOTTED_ACRONYM_RE.sub(repl, text)


def expand_abbreviations(text: str) -> str:
    """
    Expand abbreviations in a conservative way:
    - Match whole tokens (word boundaries)
    - Preserve original token and append expansions in parentheses
      e.g. "DoB" -> "DoB (date of birth, birth date)"
    """
    if not text:
        return text

    # Normalize acronym variants first (e.g., D.O.B -> DOB)
    text = _canonicalize_acronyms(text)

    exp = expansions()
    if not exp:
        return text

    def repl(m: re.Match) -> str:
        tok = m.group(0)
        key = tok.lower()
        vals = exp.get(key)
        if not vals:
            return tok
        # Avoid re-expanding already-expanded text
        if m.end() < len(text) and text[m.end() : m.end() + 2] == " (":
            return tok
        return f"{tok} ({', '.join(vals)})"

    # Build a regex that matches any key as a whole word
    keys = sorted(exp.keys(), key=len, reverse=True)
    pattern = r"\b(" + "|".join(re.escape(k) for k in keys) + r")\b"
    return re.sub(pattern, repl, text, flags=re.IGNORECASE)

