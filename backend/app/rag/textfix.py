"""Repair spaces that OCR dropped, and compare text in a spacing/punctuation-tolerant way."""
import re
from difflib import SequenceMatcher

from app.llm import chat

_RULES = [
    (re.compile(r"^(\d+(?:\.\d+)*\.?)(?=[A-Za-z(\"“'])"), r"\1 "),  # "3.1The" -> "3.1 The", '1.1"EBITDA' -> '1.1 "EBITDA'
    (re.compile(r"(?<=[a-z])(?=[A-Z])"), " "),                    # "theBuyer" -> "the Buyer"
    (re.compile(r"(?<=\))(?=[A-Za-z])"), " "),                    # "(50%)of" -> "(50%) of"
    (re.compile(r"(?<=[A-Za-z])(?=\()"), " "),                    # "percent(50%)" -> "percent (50%)"
    (re.compile(r"(?<=[,;:])(?=[A-Za-z\"“])"), " "),              # "Rate,the" -> "Rate, the"
    (re.compile(r"(?<=\d)(?=[a-z]{2,})"), " "),                   # "50.00published" -> "50.00 published"
]


def rule_spaces(line: str) -> str:
    for pattern, repl in _RULES:
        line = pattern.sub(repl, line)
    return line


def _no_space(s: str) -> str:
    return re.sub(r"\s+", "", s)


_FIX_PROMPT = (
    "You repair OCR output in which spaces between words are missing. "
    "Insert spaces where words are joined together. Do not change, add, remove or reorder any other "
    "character: keep every letter, digit and punctuation mark exactly as given. Return only the repaired text."
)


def _ai_try(text: str) -> tuple[str, bool]:
    try:
        fixed = str(chat(_FIX_PROMPT, text)).strip()
    except Exception:
        return text, False
    if _no_space(fixed) == _no_space(text):
        return re.sub(r"\s+", " ", fixed), True
    return text, False


def ai_spaces(text: str, lines: list[str] | None = None) -> tuple[str, bool]:
    """Ask the local model to insert missing spaces. Accepted only if nothing but whitespace changed.

    If the whole paragraph is rejected, retry line by line (shorter inputs are repaired more reliably)
    and keep each line's repair only if it passes the same check.
    """
    fixed, ok = _ai_try(text)
    if ok or not lines or len(lines) < 2:
        return fixed, ok
    parts = [_ai_try(line) for line in lines]
    return " ".join(p for p, _ in parts), all(ok for _, ok in parts)


def normalize(s: str) -> str:
    """Lower-case letters and digits only: ignores spacing, quotes and punctuation differences."""
    return re.sub(r"[^a-z0-9]", "", s.lower())


def quote_score(quote: str, text: str) -> float:
    """1.0 if the quote appears (ignoring spacing/punctuation) in the text; otherwise the best fuzzy match."""
    q, t = normalize(quote), normalize(text)
    if not q:
        return 0.0
    if q in t:
        return 1.0
    best, step = 0.0, max(1, len(q) // 10)
    for start in range(0, max(1, len(t) - len(q) + 1), step):
        best = max(best, SequenceMatcher(None, q, t[start:start + len(q)]).ratio())
    return best
