"""Internal Risk Review agent (after the calculation): explains the damage with exact contract citations.

1. Python decides WHAT to look for, from the calculator's results (breaches, penalties, which knobs moved).
2. The contract library returns the matching clauses.
3. The AI writes red flags, each pointing at one of those clauses with a quote.
4. Python checks every citation: the clause must be one we gave it, and the quote must really be in it.
   A wrong quote is replaced by the clause's real text; a made-up clause is dropped.
5. Backstop: every broken loan promise gets a red flag even if the AI forgot it.
"""
import re

from app.engine.models import Shock
from app.engine.simulate import Result
from app.llm import chat
from app.rag.retrieve import all_chunks, search
from app.rag.textfix import quote_score


def _clause(doc: str, clause: str) -> dict | None:
    for c in all_chunks():
        if c["doc"] == doc and c["clause"] == clause:
            return {**{k: c[k] for k in ("doc", "file", "page", "section", "clause")}, "text": c["text"]}
    return None


ITEM_QUERIES = {
    "total_debt": ["restriction on additional borrowing and financial indebtedness", "negative pledge and security over assets"],
    "usd_loan": ["restriction on additional borrowing and financial indebtedness", "payments in US dollars and exchange rate risk"],
    "egp_loan": ["restriction on additional borrowing and financial indebtedness", "availability and drawdown of the revolving facility"],
    "credit_limit": ["availability and drawdown of the revolving facility", "bank may cancel undrawn commitments"],
    "cash": ["minimum liquidity cash and undrawn facilities policy", "minimum cash balance covenant"],
    "capex": ["capital expenditure limits and approvals", "restriction on disposals and investments"],
    "factory_overheads": ["operating costs and energy"],
    "imported_materials": ["payments in US dollars and exchange rate risk", "price adjustment for raw materials"],
    "local_materials": ["price adjustment for raw materials"],
    "tax_rate": ["taxes and gross-up of payments"],
    "usd_loan_margin": ["interest rate margin"], "egp_loan_margin": ["interest rate margin and step-up"],
    "loan_repayments": ["repayment schedule and instalments", "prepayment"],
}


def gather_clauses(shock: Shock, shocked: Result, terms, question: str = "") -> list[dict]:
    breaches = [c for c in shocked.covenants if not c["ok"]]
    picked: list[dict] = []

    def add(item):
        if item and not any(p["doc"] == item["doc"] and p["clause"] == item["clause"] for p in picked):
            picked.append(item)

    for c in breaches:                                          # the promise itself
        add(_clause(c["source"]["doc"], c["source"]["clause"]))
    if shocked.step_up_triggered and terms.egp_margin_step_up:
        add(_clause(terms.egp_margin_step_up.source.doc, terms.egp_margin_step_up.source.clause))

    queries = []
    if breaches:
        queries += ["event of default when a financial covenant is not satisfied",
                    "cross default under any other financing agreement",
                    "bank may cancel undrawn commitments after an event of default",
                    "deadline to request a waiver of a covenant breach",
                    "report a projected covenant breach to the board"]
    if shock.usd_egp_rate:
        queries += ["payments in US dollars and exchange rate risk", "hedging of US dollar payments"]
    if (shock.volume_change_pct or 0) < 0:
        queries += ["minimum purchase volume commitment and shortfall fee"]
    if shock.price_change_pct:
        queries += ["limit on price increases and notice period", "board approval for price increases"]
    if shock.dso_change_days:
        queries += ["customer payment terms and extension of payment"]
    if shock.egp_rate_change_bps or shock.usd_rate_change_bps:
        queries += ["floating interest rate and margin"]
    if (shocked.values.get("free_cash_flow") or 0) < 0:
        queries += ["minimum liquidity cash and undrawn facilities policy"]
    if (shock.input_cost_change_pct or 0) > 0:
        queries += ["price adjustment for raw materials"]
    for ch in shock.changes:
        queries += ITEM_QUERIES.get(ch.item, [])
    if question:                      # always: the question's own words, so even events without numbers find clauses
        queries.insert(0, question)

    for q in queries:
        for hit in search(q, k=2):
            add({k: hit[k] for k in ("doc", "file", "page", "section", "clause", "text")})
    return picked[:14]


SYSTEM = """You are the Internal Risk agent for a CFO. You receive the results of a financial stress test
(calculated exactly by software - do not recalculate) and a list of contract clauses with IDs like C1, C2.
Write up to 6 red flags: the most serious risks this scenario creates under these contracts, such as broken loan promises,
knock-on effects (cross-default, cancelled credit lines, penalties), deadlines and obligations.
Each red flag must cite exactly one clause ID from the list and include a quote copied word for word from that clause.
Write plain, simple English a non-finance person understands. Use only numbers that appear in the input."""

SCHEMA = {
    "type": "object",
    "properties": {"red_flags": {"type": "array", "items": {
        "type": "object",
        "properties": {
            "title": {"type": "string"},
            "severity": {"type": "string", "enum": ["high", "medium", "low"]},
            "explanation": {"type": "string"},
            "clause_id": {"type": "string"},
            "quote": {"type": "string"},
        },
        "required": ["title", "severity", "explanation", "clause_id", "quote"],
    }}},
    "required": ["red_flags"],
}


def _results_summary(baseline: Result, shocked: Result) -> str:
    v0, v1 = baseline.values, shocked.values
    lines = []
    for key, label in [("ebitda", "Operating profit (EGP m)"), ("dscr", "Loan payment coverage DSCR"),
                       ("leverage", "Net debt / EBITDA"), ("cash_end", "Year-end cash (EGP m)"),
                       ("free_cash_flow", "Cash flow after loan payments (EGP m)")]:
        a, b = v0.get(key), v1.get(key)
        lines.append(f"- {label}: {a if a is None else round(a, 2)} -> {b if b is None else round(b, 2)}")
    for c in shocked.covenants:
        val = None if c["value"] is None else round(c["value"], 2)
        lines.append(f"- Promise '{c['name']}' ({c['op']} {c['threshold']}): {val} -> {'OK' if c['ok'] else 'BROKEN'}")
    lines.append(f"- EGP loan interest penalty (step-up) triggered: {'yes' if shocked.step_up_triggered else 'no'}")
    return "\n".join(lines)


def review(shock: Shock, understood: list[str], baseline: Result, shocked: Result, terms, question: str = "") -> dict:
    clauses = gather_clauses(shock, shocked, terms, question)
    ids = {f"C{i + 1}": c for i, c in enumerate(clauses)}
    clause_list = "\n".join(f"[{cid}] {c['doc']}, clause {c['clause']}: {c['text']}" for cid, c in ids.items())
    user = f"Question: {question}\nScenario: {'; '.join(understood) or 'no numeric change'}\n\nResults:\n{_results_summary(baseline, shocked)}\n\nClauses:\n{clause_list}"

    try:
        raw = chat(SYSTEM, user, schema=SCHEMA).get("red_flags", [])
    except Exception:
        raw = []

    ok_covenants = [c for c in shocked.covenants if c["ok"]]
    flags, dropped, quotes_fixed, contradictions, duplicates = [], 0, 0, 0, 0
    for f in raw[:6]:
        clause = ids.get(f.get("clause_id", "").strip("[] "))
        if not clause:
            dropped += 1                                         # cited a clause we never gave it
            continue
        if any(x["doc"] == clause["doc"] and x["clause"] == clause["clause"] for x in flags):
            duplicates += 1                                      # one warning per clause
            continue
        if _contradicts(f, ok_covenants):
            contradictions += 1                                  # says a promise is broken; calculator says OK
            continue
        quote = f.get("quote", "")
        if quote_score(quote, clause["text"]) < 0.9:
            quote, fixed = clause["text"], True                  # replace with the real clause text
            quotes_fixed += 1
        else:
            fixed = False
        explanation = _real_refs(f["explanation"], ids)
        flags.append({"title": _real_refs(f["title"], ids), "severity": f["severity"], "explanation": explanation,
                      "doc": clause["doc"], "clause": clause["clause"], "page": clause["page"],
                      "quote": quote, "quote_replaced": fixed, "source": "ai"})

    for c in shocked.covenants:                                  # backstop: every broken promise is flagged
        if c["ok"]:
            continue
        cited = any(f["doc"] == c["source"]["doc"] and f["clause"] == c["source"]["clause"] for f in flags)
        if not cited:
            clause = _clause(c["source"]["doc"], c["source"]["clause"])
            val = "n/a" if c["value"] is None else f"{c['value']:.2f}"
            flags.insert(0, {"title": f"{c['name']} broken", "severity": "high",
                             "explanation": f"The scenario gives {val}, but the loan requires {c['op']} {c['threshold']:g}.",
                             "doc": c["source"]["doc"], "clause": c["source"]["clause"],
                             "page": clause["page"] if clause else None, "quote": c["source"]["quote"],
                             "quote_replaced": False, "source": "calculator"})

    order = {"high": 0, "medium": 1, "low": 2}
    flags.sort(key=lambda f: order.get(f["severity"], 3))
    return {"red_flags": flags, "clauses_considered": len(clauses),
            "checks": {"dropped_invalid_clause": dropped, "quotes_replaced": quotes_fixed,
                       "dropped_contradicting_calculator": contradictions, "dropped_duplicates": duplicates}}


def _real_refs(text: str, ids: dict) -> str:
    """Replace the internal clause labels (C1, [C2]) the AI sometimes writes with real clause numbers."""
    def sub(m):
        c = ids.get(f"C{m.group(1)}")
        return f"{c['doc']} clause {c['clause']}" if c else m.group(0)
    return re.sub(r"(?i)(?:\bclause\s+)?\[?\bC(\d+)\b\]?", sub, text)


METRIC_WORDS = {
    "dscr": ["coverage", "dscr"],
    "leverage": ["debt-to-profit", "debt to profit", "net debt", "leverage"],
    "cash_end": ["minimum cash", "cash balance"],
}
BREACH_WORDS = ["broken", "breach", "violat", "below the required", "exceeds the allowed", "fails"]


def _contradicts(flag: dict, ok_covenants: list[dict]) -> bool:
    """True if the flag claims a promise is broken that the calculator says is kept."""
    text = f"{flag.get('title', '')} {flag.get('explanation', '')}".lower()
    if not any(w in text for w in BREACH_WORDS):
        return False
    return any(any(w in text for w in METRIC_WORDS.get(c["metric"], [])) for c in ok_covenants)
