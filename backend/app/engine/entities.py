"""Find customers, suppliers and departments by name (or by 'biggest' / 'main'). Pure Python."""
import re

BIGGEST = re.compile(r"\b(biggest|largest|main|top|key|major|most important|primary|number one|#1)\b", re.I)
STOP = {"co", "co.", "ltd", "the", "company", "and", "of", "fze", "gmbh", "group", "our", "a", "an", "s.a.e."}


def _tokens(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", text.lower()) if len(w) >= 3 and w not in STOP}


def _match(name: str, items: list, pick_biggest) -> object | None:
    if not name:
        return None
    if BIGGEST.search(name):
        return pick_biggest()
    want = _tokens(name)
    best, score = None, 0
    for it in items:
        s = len(want & _tokens(it.name))
        if s > score:
            best, score = it, s
    return best


def find_customer(company, name: str):
    real = [c for c in company.customers if not c.is_group]
    return _match(name, real, lambda: max(real, key=lambda c: c.share_pct) if real else None)


def find_supplier(company, name: str):
    book = company.suppliers.suppliers if company.suppliers else []
    real = [s for s in book if not s.is_group]
    lowered = name.lower()
    group = "local" if re.search(r"local|domestic|egyptian", lowered) else "imported"

    def biggest():
        pool = [s for s in real if s.group == group] or real
        return max(pool, key=lambda s: s.share_pct) if pool else None

    # words for what they supply also count ("our resin supplier")
    hit = _match(name, real, biggest)
    if hit is None:
        want = _tokens(name)
        hit = next((s for s in real if want & _tokens(s.material)), None)
    return hit


def find_departments(company, dept: str) -> list:
    deps = company.workforce.departments if company.workforce else []
    d = (dept or "").lower().strip()
    if d in ("all", "", "everyone", "company", "total"):
        return list(deps)
    exact = [x for x in deps if x.id == d]
    if exact:
        return exact
    want = _tokens(d) | {d}
    return [x for x in deps if want & (_tokens(x.name) | {x.id})]
