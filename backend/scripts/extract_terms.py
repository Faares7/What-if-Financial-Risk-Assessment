"""Setup-time step: the local AI reads the OCR'd contracts and extracts the terms that change the math.

Every extracted term is checked by Python:
  1. its quote must really appear (ignoring spacing/punctuation) in the cited clause of the OCR text
  2. its values must match the reviewed data/contract_terms.json used by the calculator

Results go to data/contract_terms.extracted.json. The calculator keeps using the reviewed file;
this script proves the reviewed file matches what is actually in the scanned contracts.

Run from backend/:  .venv\\Scripts\\python.exe -m scripts.extract_terms
"""
import json
import re

from app import config
from app.llm import chat
from app.rag.retrieve import all_chunks, search
from app.rag.textfix import quote_score

TASKS = [
    {
        "id": "supplier_fx_sharing", "doc": "Raw Material Supply Agreement",
        "query": "supplier absorbs part of exchange rate movement above a threshold",
        "fields": {"threshold_pct": "the movement threshold in percent, e.g. 10",
                   "supplier_share": "the share the supplier absorbs, as a fraction between 0 and 1"},
        "reviewed": lambda t: {"threshold_pct": t["supplier_fx_sharing"]["threshold_pct"],
                               "supplier_share": t["supplier_fx_sharing"]["supplier_share"]},
    },
    {
        "id": "egp_margin_step_up", "doc": "EGP Revolving Credit Facility",
        "query": "margin increases if net debt to EBITDA exceeds a level",
        "fields": {"leverage_above": "the Net Debt to EBITDA level that triggers the increase, e.g. 2.5",
                   "add_rate_pct": "the margin increase in percent per annum"},
        "reviewed": lambda t: {"leverage_above": t["egp_margin_step_up"]["leverage_above"],
                               "add_rate_pct": t["egp_margin_step_up"]["add_rate_pct"]},
    },
    {
        "id": "customer_price_cap", "doc": "Distribution Agreement",
        "query": "maximum price increase and notice period",
        "fields": {"max_increase_pct": "maximum price increase in percent per twelve months",
                   "notice_days": "required notice in days"},
        "reviewed": lambda t: {"max_increase_pct": t["customer_price_cap"]["max_increase_pct"],
                               "notice_days": t["customer_price_cap"]["notice_days"]},
    },
    {
        "id": "dscr_min", "doc": "USD Term Loan Agreement",
        "query": "minimum Debt Service Coverage Ratio covenant",
        "fields": {"threshold": "the minimum ratio as a number, e.g. 1.25"},
        "reviewed": lambda t: {"threshold": _cov(t, "dscr_min")},
    },
    {
        "id": "leverage_max", "doc": "USD Term Loan Agreement",
        "query": "maximum ratio of Net Debt to EBITDA covenant",
        "fields": {"threshold": "the maximum ratio as a number, e.g. 3.0"},
        "reviewed": lambda t: {"threshold": _cov(t, "leverage_max")},
    },
    {
        "id": "min_cash", "doc": "USD Term Loan Agreement",
        "query": "minimum cash balance to maintain at all times",
        "fields": {"threshold": "the minimum cash in EGP millions, e.g. 50 for EGP 50,000,000"},
        "reviewed": lambda t: {"threshold": _cov(t, "min_cash")},
    },
]


def _cov(terms, cid):
    return next(c["threshold"] for c in terms["covenants"] if c["id"] == cid)


SYSTEM = (
    "You extract contract terms. Use only the clauses provided. "
    "Return the numeric values asked for, the clause number they come from, and a quote copied word for word "
    "from that clause (the single sentence that states the term)."
)


def extract(task: dict) -> dict:
    hits = search(task["query"], k=4, doc=task["doc"])
    context = "\n".join(f"[Clause {h['clause']}, page {h['page']}] {h['text']}" for h in hits)
    schema = {
        "type": "object",
        "properties": {**{k: {"type": "number", "description": d} for k, d in task["fields"].items()},
                       "clause": {"type": "string"}, "quote": {"type": "string"}},
        "required": [*task["fields"], "clause", "quote"],
    }
    fields = "\n".join(f"- {k}: {d}" for k, d in task["fields"].items())
    out = chat(SYSTEM, f"Document: {task['doc']}\nExtract:\n{fields}\n\nClauses:\n{context}", schema=schema)
    if "supplier_share" in out and out["supplier_share"] > 1:      # "50" -> 0.5
        out["supplier_share"] = out["supplier_share"] / 100
    m = re.search(r"\d+\.\d+(?:\([a-z]\))?", out["clause"])          # "[Clause 5.3, page 1]" -> "5.3"
    out["clause"] = m.group(0) if m else out["clause"]
    page = next((h["page"] for h in hits if h["clause"] == out["clause"]), None)
    return {**out, "doc": task["doc"], "page": page}


def verify(task: dict, out: dict, terms: dict) -> dict:
    clause_text = " ".join(c["text"] for c in all_chunks() if c["doc"] == task["doc"] and c["clause"] == out["clause"])
    q_score = quote_score(out["quote"], clause_text) if clause_text else 0.0
    reviewed = task["reviewed"](terms)
    mismatches = {k: {"extracted": out.get(k), "reviewed": v} for k, v in reviewed.items()
                  if out.get(k) is None or abs(out[k] - v) > 1e-6}
    return {"quote_found": q_score >= 0.95, "quote_score": round(q_score, 3),
            "values_match_reviewed": not mismatches, "mismatches": mismatches}


def main():
    terms = json.loads((config.DATA_DIR / "contract_terms.json").read_text(encoding="utf-8"))
    results = {}
    for task in TASKS:
        out = extract(task)
        check = verify(task, out, terms)
        results[task["id"]] = {**out, "check": check}
        ok = check["quote_found"] and check["values_match_reviewed"]
        values = {k: out.get(k) for k in task["fields"]}
        print(f"[{'VERIFIED' if ok else 'REVIEW  '}] {task['id']:<20} {values}  <- {task['doc']} {out['clause']} "
              f"(quote match {check['quote_score']:.2f})")
        if check["mismatches"]:
            print(f"           mismatches: {check['mismatches']}")

    path = config.DATA_DIR / "contract_terms.extracted.json"
    path.write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
    verified = sum(r["check"]["quote_found"] and r["check"]["values_match_reviewed"] for r in results.values())
    print(f"\n{verified}/{len(results)} terms verified. Written to {path.name}")


if __name__ == "__main__":
    main()
