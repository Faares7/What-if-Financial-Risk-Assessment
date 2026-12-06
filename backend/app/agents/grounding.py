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
