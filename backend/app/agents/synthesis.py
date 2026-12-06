"""Synthesis agent: executive brief + 2-3 mitigation options expressed as counter-shocks (re-checked by the calculator)."""
from app.agents.grounding import allowed_numbers, unknown_numbers
from app.engine.simulate import Result
from app.llm import chat

SYSTEM = """You are the Synthesis agent writing for a CFO. All numbers were calculated exactly by software: never recalculate.
Write:
1. "headline": one sentence, the single most important finding.
2. "brief": 3-4 short sentences in plain English a non-finance person understands. Use only numbers from the input.
   Bring together the most important point from each specialist (workforce, customers & suppliers, treasury),
   for example the tightest cash month, the staff impact, or the customer/supplier exposure.
3. "mitigations": 2 or 3 concrete options. Each option has a title, a one-sentence description, and "levers":
   the numeric changes the option makes, so software can re-test it:
   - price_change_pct: raise our selling prices by this percent
   - extra_credit_line: arrange a new credit line of this many EGP millions
   - input_cost_change_pct: negotiate raw material prices down (negative percent)
   - wage_change_pct: change salaries (negative = cut)
   - capex_change_pct: change investment spending (negative = postpone / cut investments)
   - overheads_change_pct: change factory overheads (negative = cost savings)
   Use null for levers an option does not use. An option may combine several levers.
   A purely non-numeric option (e.g. negotiate a waiver with the bank) has all levers null.
Respect every CFO constraint and contract rule. Prefer options that fix the broken loan promises.
If loan promises are broken, one option must be requesting a waiver from the lender (USD Term Loan Agreement 12.1).
If some moves are marked AI ESTIMATE, say in the brief that they are estimates because the question gave no numbers.
If the scenario has no numeric change, say plainly in the headline that the question could not be turned into numbers,
so the figures are unchanged, and use the brief to explain what the contracts say about it."""

LEVER_KEYS = ["price_change_pct", "extra_credit_line", "input_cost_change_pct", "wage_change_pct",
              "capex_change_pct", "overheads_change_pct"]

SCHEMA = {
    "type": "object",
    "properties": {
        "headline": {"type": "string"},
        "brief": {"type": "string"},
        "mitigations": {"type": "array", "items": {
            "type": "object",
            "properties": {
                "title": {"type": "string"},
                "description": {"type": "string"},
                "levers": {"type": "object",
                           "properties": {k: {"type": ["number", "null"]} for k in LEVER_KEYS},
                           "required": LEVER_KEYS},
            },
            "required": ["title", "description", "levers"],
        }},
    },
    "required": ["headline", "brief", "mitigations"],
}


def _kpi_lines(comparison: list[dict]) -> list[str]:
    out = []
    for r in comparison:
        b = "n/a" if r["baseline"] is None else round(r["baseline"], 2)
        s = "n/a" if r["shocked"] is None else round(r["shocked"], 2)
        out.append(f"- {r['label']}: {b} -> {s}")
    return out


def synthesize(understood, assumptions, comparison, shocked: Result, red_flags, market_notes,
               constraints, terms, findings=None) -> dict:
    breaches = [f"- BROKEN: {c['name']} must be {c['op']} {c['threshold']}, scenario gives "
                f"{'n/a' if c['value'] is None else round(c['value'], 2)} ({c['source']['doc']} {c['source']['clause']})"
                for c in shocked.covenants if not c["ok"]]
    rules = []
    if terms.customer_price_cap:
        rules.append(f"- Distribution Agreement 6.1: price increases capped at {terms.customer_price_cap.max_increase_pct:g}% per year")
    if terms.board_price_approval:
        rules.append(f"- Board Treasury Policy 5.2: price increase above {terms.board_price_approval.above_pct:g}% needs Board approval")
    cfo = [f"- {c['text']}" for c in constraints] or ["- none"]
    flags = [f"- [{f['severity']}] {f['title']} ({f['doc']} {f['clause']})" for f in red_flags]

    user = "\n".join([
        f"Scenario: {'; '.join(understood) or 'no numeric change'}",
        "How the question was read:", *([f"- {a}" for a in assumptions] or ["- as stated"]),
        "Results (baseline -> scenario, EGP millions unless a ratio):", *_kpi_lines(comparison),
        "Broken loan promises:", *(breaches or ["- none"]),
        f"Interest penalty triggered: {'yes' if shocked.step_up_triggered else 'no'}",
        "Red flags from contracts:", *(flags or ["- none"]),
        "Findings from the specialist team (already checked):", *([f"- {f}" for f in findings or []] or ["- none"]),
        "Market notes:", *([f"- {n}" for n in market_notes] or ["- none"]),
        "Contract rules for options:", *(rules or ["- none"]),
        "CFO constraints (must respect):", *cfo,
    ])

    allowed = allowed_numbers(user)
    out = {}
    for attempt in range(2):
        out = chat(SYSTEM, user, schema=SCHEMA)
        bad = unknown_numbers(out.get("headline", "") + " " + out.get("brief", ""), allowed)
        if not bad:
            break
        user += f"\n\n(Your previous brief used numbers not in the input: {bad}. Use only input numbers.)"
    out["number_check"] = {"ok": not bad, "unknown_numbers": bad}
    out["mitigations"] = out.get("mitigations", [])[:3]
    return out
