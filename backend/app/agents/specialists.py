"""The specialist team (after the calculation). A Python router picks who is needed; each specialist reads
ONLY its own data slice plus the calculator's results for its area, and writes 2-3 findings with a source.
Python checks every finding: numbers must come from the data it was given, sources must be from its list.
"""
import json
import re

from app.agents.grounding import allowed_numbers, unknown_numbers
from app.engine.models import Company, Shock
from app.engine.simulate import Result
from app.llm import chat

STAFF_WORDS = r"staff|employee|worker|headcount|lay ?off|fire|redundan|job|people|workforce|hire|union|salar|wage|payroll"
COMMERCIAL_WORDS = r"customer|client|distributor|supplier|vendor|sales|demand|price|\bproducts?\b|product line|order|market share|resin|material"

TEAM = {
    "workforce": "Workforce agent",
    "commercial": "Customers & suppliers agent",
    "treasury": "Treasury agent",
}


def route(shock: Shock, shocked: Result, question: str) -> dict:
    """Which specialists this question needs, and why. Pure rules: fast, predictable, explainable."""
    q, d = question.lower(), shocked.drivers
    why_w = ("staff change" if shock.staff_changes else "salary change" if shock.wage_change_pct
             else "union raise triggered by inflation" if d and d.chain.get("raise_new_pct")
             else "question is about staff" if re.search(STAFF_WORDS, q) else None)
    why_c = ("customer lost" if shock.lost_customers else "supplier fails" if shock.failed_suppliers
             else "sales or prices change" if (shock.volume_change_pct or shock.price_change_pct)
             else "material costs change" if (shock.input_cost_change_pct or shock.usd_egp_rate)
             else "payment days change" if shock.dso_change_days
             else "question is about customers, suppliers or sales" if re.search(COMMERCIAL_WORDS, q) else None)
    return {
        "workforce": {"selected": bool(why_w), "reason": why_w or "no staff or salary effect"},
        "commercial": {"selected": bool(why_c), "reason": why_c or "no customer, supplier or sales effect"},
        "treasury": {"selected": True, "reason": "cash and loans are checked for every question"},
    }


SCHEMA = {
    "type": "object",
    "properties": {"findings": {"type": "array", "items": {
        "type": "object",
        "properties": {"title": {"type": "string"}, "detail": {"type": "string"}, "source": {"type": "string"}},
        "required": ["title", "detail", "source"]}}},
    "required": ["findings"],
}


def _r(x, n=2):
    return None if x is None else round(x, n)


def _ask(role: str, focus: str, data: dict, sources: list[str], contradicts=None) -> dict:
    """contradicts(text) -> True drops a finding whose wording goes against a fact Python already knows."""
    system = (f"You are the {role} on the CFO's team at Delta Nile Manufacturing (a fictional company). "
              f"Software already calculated every number exactly: never recalculate. {focus} "
              "Write 2 or 3 findings in plain English that a non-finance person understands. Each finding has a short "
              "title, 1-2 sentences of detail, and a source copied exactly from the SOURCES list. "
              "Use only numbers that appear in the DATA.")
    user = "DATA:\n" + json.dumps(data, ensure_ascii=False) + "\n\nSOURCES:\n" + "\n".join(f"- {s}" for s in sources)
    allowed = allowed_numbers(data)
    raw = []
    for attempt in range(2):
        try:
            raw = chat(system, user, schema=SCHEMA).get("findings", [])
        except Exception:
            raw = []
        bad = [f for f in raw[:3] if unknown_numbers(f"{f.get('title', '')} {f.get('detail', '')}", allowed)]
        if len(raw[:3]) - len(bad) >= 2 or attempt == 1:
            break
        user += "\n\n(Some findings used numbers that are not in the DATA. Use only numbers from the DATA.)"
    kept, dropped = [], 0
    for f in raw[:3]:
        text = f"{f.get('title', '')} {f.get('detail', '')}"
        if not f.get("title") or unknown_numbers(text, allowed) or (contradicts and contradicts(text)):
            dropped += 1                          # a number not in its data, or a wrong direction: removed
            continue
        src = f.get("source", "").strip(" -")
        match = next((s for s in sources if s.lower() == src.lower()), None) or \
            next((s for s in sources if src and (src.lower() in s.lower() or s.lower() in src.lower())), None)
        kept.append({"title": f["title"].strip(), "detail": f.get("detail", "").strip(),
                     "source": match or "Calculator results", "source_checked": bool(match)})
    return {"ran": True, "findings": kept, "dropped": dropped}


def _kpis(baseline: Result, shocked: Result, keys: list[str]) -> dict:
    return {k: {"before": _r(baseline.values.get(k)), "after": _r(shocked.values.get(k))} for k in keys}


# ---------------- Workforce ----------------

def workforce_agent(company: Company, baseline: Result, shocked: Result) -> dict:
    w, d = company.workforce, shocked.drivers
    pol = w.policies
    data = {
        "departments": [{"name": x.name, "headcount": x.headcount, "salary_cost_egp_m": x.cost_egp_m,
                         "avg_years_of_service": x.avg_tenure_years, "spare_capacity_pct": x.spare_capacity_pct,
                         "overtime_pct": x.overtime_pct, "staff_turnover_pct": x.turnover_pct, "note": x.note}
                        for x in w.departments],
        "rules": {k: v.get("text") for k, v in pol.items()},
        "scenario_staff_changes": d.staff if d else [],
        "severance_total_egp_m": _r(shocked.values.get("one_off_costs")),
        "knock_on_inflation_and_raise": d.chain if d else {},
        "results_egp_m": _kpis(baseline, shocked, ["wages", "ebitda", "dscr"]),
    }
    sources = ["Workforce file: departments"] + [v["source"] for v in pol.values()] + \
              ["Company history (history.json)", "Calculator results"]
    focus = ("Explain what this scenario means for the people: salary cost, severance, union rules, notice periods, "
             "lost output if production is cut, and staff risks (turnover, minimum wage).")
    return _ask("Workforce (HR) specialist", focus, data, sources)


# ---------------- Customers & suppliers ----------------

def commercial_agent(company: Company, shock: Shock, baseline: Result, shocked: Result) -> dict:
    d = shocked.drivers
    real = [c for c in company.customers if not c.is_group]
    top3 = sum(c.share_pct for c in sorted(real, key=lambda c: -c.share_pct)[:3])
    data = {
        "top_customers": [{"name": c.name, "share_of_sales_pct": c.share_pct, "pays_in_days": c.pay_days,
                           "contract_end": c.contract_end, "overdue_pct": c.overdue_pct, "note": c.note}
                          for c in sorted(real, key=lambda c: -c.share_pct)[:6]],
        "top_3_customers_share_pct": top3,
        "single_source_suppliers": [{"name": s.name, "material": s.material, "share_pct": s.share_pct,
                                     "backup": s.backup.name, "backup_premium_pct": s.backup.price_premium_pct,
                                     "weeks_until_backup_can_deliver": s.backup.ramp_up_weeks}
                                    for s in company.suppliers.suppliers if s.single_source],
        "weeks_our_stock_lasts": company.suppliers.stock_cover_weeks,
        "product_lines": [{"name": p.name, "share_of_sales_pct": p.share_pct, "gross_margin_pct": p.gross_margin_pct,
                           "imported_content_pct": p.imported_content_pct, "capacity_used_pct": p.capacity_used_pct}
                          for p in company.products],
        "scenario_lost_customers": d.lost_customers if d else [],
        "scenario_failed_suppliers": d.failed_suppliers if d else [],
        "results_egp_m": _kpis(baseline, shocked, ["revenue", "gross_margin_pct", "usd_materials", "local_materials",
                                                    "shortfall_fee", "working_capital_cash"]),
    }
    if shock.usd_egp_rate:
        data["past_devaluations"] = [{"event": h["event"], "dollar_change_pct": h["dollar_change_pct"], **h["company"]}
                                     for h in company.history.get("devaluations", [])]
    sources = ["Customer book (customers.json)", "Supplier book (suppliers.json)", "Product lines (products.json)",
               "Company history (history.json)", "Raw Material Supply Agreement 8.2", "Distribution Agreement 6.1",
               "Calculator results"]
    focus = ("Explain what this scenario means for customers, suppliers and product lines: concentration risk, "
             "who pays slowly, supplier dependence, which product lines are most exposed, and lessons from the past.")
    return _ask("Customers & suppliers (commercial) specialist", focus, data, sources)


# ---------------- Treasury ----------------

def _breakeven_text(b: dict) -> str | None:
    unit = {"rate": "", "pct": "%", "bps": " basis points"}[b["unit"]]
    way = "rise" if b["limit"] is not None and b["limit"] > b["now"] else "fall"
    if b["kind"] == "breaks_at":
        return (f"{b['label']} is {b['now']:g}{unit} now; if it would {way} to {b['limit']:g}{unit}, "
                f"this promise breaks: {b['promise']}")
    if b["kind"] == "fix_at":
        return (f"{b['label']} is {b['now']:g}{unit} now; it would have to {way} to {b['limit']:g}{unit} "
                f"for all promises to be kept again")
    return None


def treasury_agent(company: Company, baseline: Result, shocked: Result, breakevens: list[dict]) -> dict:
    v = shocked.values
    low = min(shocked.monthly, key=lambda m: m["cash"]) if shocked.monthly else None
    floor = next((c["threshold"] for c in shocked.covenants if c["metric"] == "cash_low"), 50)
    gap = (low["cash"] - floor) if low else None
    data = {
        "lowest_cash_compared_to_minimum": (None if gap is None else
                                            f"ABOVE the minimum by {abs(gap):.1f} (promise kept)" if gap >= 0 else
                                            f"BELOW the minimum by {abs(gap):.1f} (promise broken)"),
        "cash_by_month_scenario_egp_m": {m["month"]: _r(m["cash"], 1) for m in shocked.monthly},
        "cash_by_month_baseline_egp_m": {m["month"]: _r(m["cash"], 1) for m in baseline.monthly},
        "lowest_month": low["month"] if low else None,
        "lowest_cash_egp_m": _r(low["cash"], 1) if low else None,
        "minimum_cash_required_egp_m": floor,
        "months_below_minimum": [m["month"] for m in shocked.monthly if m["cash"] < floor],
        "usd_loan_instalment_december_egp_m": _r(v.get("repayments", 0) - v.get("egp_repayments", 0)),
        "unused_credit_egp_m": _r(v.get("credit_available")),
        "loan_promises": [{"name": c["name"], "required": f"{c['op']} {c['threshold']:g}", "scenario": _r(c["value"]),
                           "kept": c["ok"]} for c in shocked.covenants],
        "break_even_points": [t for t in (_breakeven_text(b) for b in breakevens) if t],
        "results_egp_m": _kpis(baseline, shocked, ["free_cash_flow", "cash_end", "interest", "debt_service"]),
    }
    sources = ["Monthly plan (monthly_plan.json)", "USD Term Loan Agreement 4.2", "USD Term Loan Agreement 5.1",
               "USD Term Loan Agreement 7.1", "Break-even finder (calculator)", "Calculator results"]
    focus = ("Explain the cash and loan picture: which month is tightest and why, whether the minimum cash promise holds "
             "every month, how much room is left before a promise breaks (break-even points), and loan payments coming up.")
    broken = [c["name"] for c in shocked.covenants if not c["ok"]]
    data["promises_broken_in_scenario"] = broken or "none"
    return _ask("Treasury (cash and debt) specialist", focus, data, sources,
                contradicts=lambda t: cash_contradicts(t, gap) or promises_contradict(t, bool(broken)))


def promises_contradict(text: str, any_broken: bool) -> bool:
    """True if a sentence claims every promise is kept while some are broken."""
    if not any_broken:
        return False
    t = text.lower()
    return bool(re.search(r"\b(kept|keep|keeps|met|meet|meets|meeting|maintain\w*|satisf\w*)\s+all\b[^.]{0,40}\b(promises|covenants|obligations)", t)
                or re.search(r"\ball\b[^.]{0,40}\b(promises|covenants)\b[^.]{0,20}\b(are|were|remain\w*)\s+(kept|met|satisfied)", t))


def cash_contradicts(text: str, gap: float | None) -> bool:
    """True if a sentence says cash is below the minimum when it is above (or the reverse)."""
    if gap is None:
        return False
    way = r"(below|under|short of|less than)" if gap >= 0 else r"(above|over|exceed\w*|more than)"
    pattern = r"\bcash\W+(\w+\W+){0,14}?" + way + r"\W+(\w+\W+){0,3}?(minimum|required|floor)"
    return any(re.search(pattern, s) for s in re.split(r"(?<=[.;!?])\s+", text.lower()))
