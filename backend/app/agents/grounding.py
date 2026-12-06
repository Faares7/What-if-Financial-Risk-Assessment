"""Number check: any number an AI writes must come from the data it was given."""
import re

_NUM = re.compile(r"(?<![\w.])-?\d[\d,]*(?:\.\d+)?")


def allowed_numbers(*sources) -> set[float]:
    """Collect every number found in the given values (dicts, lists, strings, numbers)."""
    out: set[float] = set()

    def walk(x):
        if isinstance(x, bool) or x is None:
            return
        if isinstance(x, (int, float)):
            out.update({float(x), abs(float(x)), round(float(x) * 100, 4)})   # 0.88 also allowed as 88(%)
        elif isinstance(x, str):
            for m in _NUM.findall(x):
                walk(float(m.replace(",", "")))
        elif isinstance(x, dict):
            for v in x.values():
                walk(v)
        elif isinstance(x, (list, tuple, set)):
            for v in x:
                walk(v)

    for s in sources:
        walk(s)
    return out


def unknown_numbers(text: str, allowed: set[float]) -> list[str]:
    """Numbers in `text` that do not match (after rounding) any allowed number. Small counts (0-12) are fine."""
    bad = []
    for raw in _NUM.findall(text):
        n = abs(float(raw.replace(",", "")))
        if n <= 12 and n == int(n):
            continue
        tol = max(0.051, abs(n) * 0.005)          # accepts 0.877 written as 0.88, 224.68 as 225
        if not any(abs(n - a) <= tol for a in allowed):
            bad.append(raw)
    return bad


# ---------- Contradiction checks: wording that goes against what the calculator found ----------

_HYPOTHETICAL = re.compile(r"\b(no|not|none|never|without|avoid\w*|would|could|if|unless|might|may)\b")


def sentences(text: str) -> list[str]:
    return [s for s in re.split(r"(?<=[.!?])\s+", (text or "").strip()) if s]


def cash_contradicts(text: str, gap: float | None) -> bool:
    """True if a sentence says cash is below the minimum when it is above (or the reverse). gap = lowest cash - minimum."""
    if gap is None:
        return False
    way = r"(below|under|short of|less than)" if gap >= 0 else r"(above|over|exceed\w*|more than)"
    pattern = r"\bcash\W+(\w+\W+){0,14}?" + way + r"\W+(\w+\W+){0,3}?(minimum|required|floor)"
    return any(re.search(pattern, s) for s in sentences(text.lower()))


def promises_contradict(text: str, n_broken: int, n_total: int | None = None) -> bool:
    """True if a sentence says every promise is kept while some are broken, says all are broken while some are kept,
    or talks about a breach or default when nothing is broken (unless it is clearly hypothetical)."""
    t = text.lower()
    if n_broken:
        if re.search(r"\b(kept|keep|keeps|met|meet|meets|meeting|maintain\w*|satisf\w*)\s+all\b[^.]{0,40}\b(promises|covenants|obligations)", t) \
                or re.search(r"\ball\b[^.]{0,40}\b(promises|covenants)\b[^.]{0,20}\b(are|were|remain\w*)\s+(kept|met|satisfied)", t):
            return True
        if n_total and n_broken < n_total and (
                re.search(r"\ball\b[^.]{0,40}\b(promises|covenants)\b[^.]{0,25}\b(broken|breached|violated|failed)", t)
                or re.search(r"\b(broke|breach\w*|break\w*|violat\w*|fail\w*)\s+all\b[^.]{0,30}\b(promises|covenants)", t)):
            return True
        return False
    alarm = r"\b(breach\w*|default\w*|falls? short|shortfall|violat\w*|broken|breaks|breaking|threat\w*|jeopardi\w*|" \
            r"urgent\w*|immediate action|critical\w*|crisis)\b"
    return any(re.search(alarm, s) and not _HYPOTHETICAL.search(s) for s in sentences(t))


def clean_sentences(text: str, allowed: set[float], contradicts=None) -> tuple[str, list[str]]:
    """Drop every sentence that uses a number not in the data or contradicts the calculator. Returns (text, removed)."""
    keep, removed = [], []
    for s in sentences(text):
        (removed if unknown_numbers(s, allowed) or (contradicts and contradicts(s)) else keep).append(s)
    return " ".join(keep), removed
