"""Context gathered BEFORE the calculation: contract terms (internal) and market facts (external)."""
import re

from app.agents.grounding import allowed_numbers, unknown_numbers
from app.engine import items as books
from app.engine.entities import find_customer, find_departments, find_supplier
from app.engine.models import Company, ContractTerms, Shock
from app.engine.simulate import effective_fx
from app.llm import chat

EDITABLE_DEFAULTS = {"price_elasticity"}


def internal_context(shock: Shock, company: Company, terms: ContractTerms) -> list[dict]:
    """Contract terms that change or check this scenario's numbers, each with its source."""
    base = company.market.usd_egp
    items = []
    if terms.supplier_fx_sharing and shock.usd_egp_rate:
        s = terms.supplier_fx_sharing
        eff = effective_fx(shock.usd_egp_rate, base, s.threshold_pct, s.supplier_share)
        move = (shock.usd_egp_rate / base - 1) * 100
        applies = abs(move) > s.threshold_pct
        items.append({
            "id": "supplier_fx_sharing", "applies": applies,
            "effect": (f"Dollar move of {move:+.1f}% exceeds {s.threshold_pct:g}%: supplier absorbs {s.supplier_share:.0%} "
                       f"of the excess, so materials are paid at {eff:.2f} instead of {shock.usd_egp_rate:g}")
            if applies else f"Dollar move of {move:+.1f}% is within the {s.threshold_pct:g}% band: no sharing",
            "source": s.source.model_dump(),
        })
    if terms.egp_margin_step_up:
        s = terms.egp_margin_step_up
        items.append({"id": "egp_margin_step_up", "applies": None,
                      "effect": f"EGP loan margin +{s.add_rate_pct:g}% if Net debt / EBITDA exceeds {s.leverage_above:g} (checked by the calculator)",
                      "source": s.source.model_dump()})
    if terms.customer_price_cap:
        s = terms.customer_price_cap
        items.append({"id": "customer_price_cap", "applies": None,
                      "effect": f"Price increases capped at {s.max_increase_pct:g}% per year with {s.notice_days} days' notice (used to check mitigations)",
                      "source": s.source.model_dump()})
    for c in terms.covenants:
        items.append({"id": c.id, "applies": None, "effect": f"Loan promise: {c.name} {c.op} {c.threshold:g}",
                      "source": c.source.model_dump()})
    return items


def build_assumptions(market: dict, company: Company, overrides: dict) -> list[dict]:
    """Assumptions shown in the 'Assumptions used' panel. Estimates are editable; facts are not."""
    b = market["benchmarks"]
    items = [
        {"id": "budget_fx", "label": "Baseline (budget) USD/EGP", "value": company.market.usd_egp,
         "source": "Company budget (company.json)", "editable": False},
        {"id": "live_fx", "label": "Today's USD/EGP", "value": round(market["fx"]["usd_egp"], 2),
         "source": market["fx"]["source"], "editable": False},
        {"id": "price_elasticity", "label": "Customer reaction to price rises (elasticity)",
         "value": b["price_elasticity"]["value"], "source": b["price_elasticity"]["source"], "editable": True},
    ]
    for a in items:
        if a["id"] in overrides and a["editable"]:
            a["value"], a["source"] = float(overrides[a["id"]]), "Edited by CFO"
    return items


# ---------- External Market agent ----------
# The agent looks only at the topics the question touches (customers, suppliers, interest rates, the dollar ...).
# Python picks the topics and gathers the facts; the AI writes 3 notes from them; the checks remove notes that use
# unknown numbers or talk about the dollar when the question does not change it.

MARKET_SYSTEM = (
    "You are an external market analyst for an Egyptian packaging manufacturer. You get one what-if scenario and "
    "facts about the topics it touches. Write exactly 3 short bullet points for a CFO: how this scenario compares "
    "with today's market, how exposed the company is compared with competitors or alternatives, and what room the "
    "market leaves to respond. Talk ONLY about the listed topics. Do not discuss the exchange rate or the dollar "
    "unless 'Dollar and imports' is one of the topics. Use ONLY numbers given in the data. No other numbers."
)

DEBT_ITEMS = {"total_debt", "usd_loan", "egp_loan", "credit_limit", "usd_loan_margin", "egp_loan_margin",
              "loan_repayments"}
MATERIAL_ITEMS = {"imported_materials", "local_materials"}
_DOLLAR_TALK = re.compile(r"\b(dollar|usd|exchange rate|currency|devalu\w*|fx)\b", re.I)


def market_topics(company: Company, shock: Shock, market: dict) -> dict[str, dict]:
    """Facts for each topic this scenario touches. Python only, no AI."""
    m, inc, b = company.market, company.income, market["benchmarks"]
    fx_live, items = market["fx"]["usd_egp"], {c.item for c in shock.changes}
    imported = inc.usd_materials_usd_m * m.usd_egp
    margin = round((1 - (imported + inc.local_materials + inc.factory_overheads) / inc.revenue) * 100, 1)
    import_share = round(imported / (imported + inc.local_materials) * 100, 1)
    topics: dict[str, dict] = {}

    if shock.usd_egp_rate:
        topics["Dollar and imports"] = {
            "company_budget_usd_egp": m.usd_egp, "today_live_usd_egp": round(fx_live, 2),
            "today_vs_budget_pct": round((fx_live / m.usd_egp - 1) * 100, 1),
            "scenario_usd_egp": shock.usd_egp_rate,
            "scenario_vs_today_pct": round((shock.usd_egp_rate / fx_live - 1) * 100, 1),
            "scenario_vs_budget_pct": round((shock.usd_egp_rate / m.usd_egp - 1) * 100, 1),
            "company_imported_share_of_materials_pct": import_share,
            "competitors_average_imported_inputs_pct": b["sector_import_share_pct"]["value"],
        }
    if shock.egp_rate_change_bps or shock.usd_rate_change_bps or items & DEBT_ITEMS:
        usd_debt = company.debt.usd_term_loan.principal_usd_m * m.usd_egp
        egp_debt = company.debt.egp_revolver.drawn
        t = {"cbe_rate_today_pct": m.egp_policy_rate_pct, "usd_base_rate_today_pct": m.usd_base_rate_pct,
             "egypt_inflation_pct": b["egypt_inflation_pct"]["value"],
             "share_of_debt_in_egp_pct": round(egp_debt / (usd_debt + egp_debt) * 100, 1)}
        if shock.egp_rate_change_bps:
            t["scenario_cbe_rate_pct"] = m.egp_policy_rate_pct + shock.egp_rate_change_bps / 100
        if shock.usd_rate_change_bps:
            t["scenario_usd_base_rate_pct"] = m.usd_base_rate_pct + shock.usd_rate_change_bps / 100
        topics["Interest rates and borrowing"] = t
    if shock.volume_change_pct or shock.price_change_pct or shock.lost_customers:
        t = {"price_elasticity_estimate": b["price_elasticity"]["value"], "company_gross_margin_pct": margin,
             "competitors_average_gross_margin_pct": b["sector_gross_margin_pct"]["value"],
             "egypt_inflation_pct": b["egypt_inflation_pct"]["value"]}
        if shock.volume_change_pct:
            t["scenario_units_sold_change_pct"] = shock.volume_change_pct
        if shock.price_change_pct:
            t["scenario_price_change_pct"] = shock.price_change_pct
        topics["Demand and pricing"] = t
    if shock.lost_customers:
        named = sorted((c for c in company.customers if not c.is_group), key=lambda c: -c.share_pct)
        lost = [find_customer(company, n) for n in shock.lost_customers]
        rest = [c for c in named if c not in lost]
        topics["Customers"] = {
            "lost_customers": [{"name": c.name, "share_of_sales_pct": c.share_pct, "risk_grade": c.risk,
                                "contract_end": c.contract_end} for c in lost],
            "top_3_customers_share_before_pct": round(sum(c.share_pct for c in named[:3]), 1),
            "biggest_remaining_customer": {"name": rest[0].name, "share_of_sales_pct": rest[0].share_pct} if rest else None,
            "named_customers": len(named),
        }
    if shock.failed_suppliers or shock.input_cost_change_pct or items & MATERIAL_ITEMS:
        t = {"company_imported_share_of_materials_pct": import_share,
             "competitors_average_imported_inputs_pct": b["sector_import_share_pct"]["value"],
             "egypt_inflation_pct": b["egypt_inflation_pct"]["value"]}
        if shock.input_cost_change_pct:
            t["scenario_material_price_change_pct"] = shock.input_cost_change_pct
        if shock.failed_suppliers and company.suppliers:
            fail = [find_supplier(company, n) for n in shock.failed_suppliers]
            t["failed_suppliers"] = [{
                "name": s.name, "material": s.material, "share_of_its_group_pct": s.share_pct, "group": s.group,
                "single_source": s.single_source, "backup": s.backup.name,
                "backup_price_premium_pct": s.backup.price_premium_pct, "backup_ready_in_weeks": s.backup.ramp_up_weeks,
                "stock_cover_weeks": company.suppliers.stock_cover_weeks.get(s.group)} for s in fail]
        topics["Suppliers and materials"] = t
    if shock.wage_change_pct or shock.staff_changes:
        t = {"egypt_inflation_pct": b["egypt_inflation_pct"]["value"]}
        if shock.wage_change_pct:
            t["scenario_salary_change_pct"] = shock.wage_change_pct
        deps = [d for ch in shock.staff_changes for d in find_departments(company, ch.department)]
        if deps:
            t["departments"] = [{"name": d.name, "headcount": d.headcount, "staff_turnover_pct": d.turnover_pct,
                                 "spare_capacity_pct": d.spare_capacity_pct} for d in deps]
        topics["Salaries and labour market"] = t
    if shock.dso_change_days:
        topics["Customer payments"] = {"days_customers_take_to_pay_today": company.balance.dso_days,
                                       "scenario_change_days": shock.dso_change_days,
                                       "egypt_inflation_pct": b["egypt_inflation_pct"]["value"]}
    other = [c for c in shock.changes if c.item not in DEBT_ITEMS | MATERIAL_ITEMS]
    if other or not topics:
        topics["Company costs and margins"] = {
            "changes": books.describe(company, other),
            "company_gross_margin_pct": margin,
            "competitors_average_gross_margin_pct": b["sector_gross_margin_pct"]["value"],
            "egypt_inflation_pct": b["egypt_inflation_pct"]["value"],
        }
    return topics


def fallback_note(topics: dict[str, dict]) -> str:
    """A plain, Python-written note used when none of the AI's notes pass the checks."""
    if c := topics.get("Customers"):
        lost = c["lost_customers"][0]
        return (f"{lost['name']} is {lost['share_of_sales_pct']:g}% of sales; before this, the top 3 customers made up "
                f"{c['top_3_customers_share_before_pct']:g}% of sales.")
    if (s := topics.get("Suppliers and materials")) and s.get("failed_suppliers"):
        f = s["failed_suppliers"][0]
        return (f"The backup for {f['material'].lower()} ({f['backup']}) costs {f['backup_price_premium_pct']:g}% more "
                f"and needs {f['backup_ready_in_weeks']:g} weeks; stock covers {f['stock_cover_weeks']:g} weeks.")
    if r := topics.get("Interest rates and borrowing"):
        if "scenario_cbe_rate_pct" in r:
            return (f"The central bank rate would move from {r['cbe_rate_today_pct']:g}% to {r['scenario_cbe_rate_pct']:g}%, "
                    f"with inflation at {r['egypt_inflation_pct']:g}%.")
    if d := topics.get("Dollar and imports"):
        return (f"Today's rate is {d['today_live_usd_egp']:g}; the scenario rate {d['scenario_usd_egp']:g} is "
                f"{d['scenario_vs_today_pct']:+g}% from today.")
    if p := topics.get("Demand and pricing"):
        return f"Estimated customer reaction: a 1% price rise loses about {abs(p['price_elasticity_estimate']):g}% of units sold."
    t = next(iter(topics.values()))
    return f"Inflation in Egypt is {t.get('egypt_inflation_pct', 13):g}%."


def external_context(market: dict, company: Company, shock: Shock, scenario: list[str] | tuple = ()) -> dict:
    topics = market_topics(company, shock, market)
    data = {"scenario": list(scenario), "topics": topics}
    schema = {"type": "object", "properties": {"bullets": {"type": "array", "items": {"type": "string"}}},
              "required": ["bullets"]}
    try:
        out = chat(MARKET_SYSTEM, f"Scenario: {'; '.join(scenario) or 'see topics'}\nTopics: {list(topics)}\n"
                                  f"Data: {topics}", schema=schema)
        bullets = [b.strip().lstrip("-•* ").strip() for b in out.get("bullets", []) if b.strip()][:3]
    except Exception:
        bullets = []
    allowed = allowed_numbers(data)
    dollar_ok = "Dollar and imports" in topics
    kept, removed = [], []
    for b in bullets:
        if unknown_numbers(b, allowed):
            removed.append({"text": b, "why": "used numbers not found in the data"})
        elif not dollar_ok and _DOLLAR_TALK.search(b):
            removed.append({"text": b, "why": "talked about the dollar, which this question does not change"})
        else:
            kept.append(b)
    auto = not kept
    if auto:
        kept = [fallback_note(topics)]
    return {"topics": list(topics), "facts": topics, "fx": market["fx"], "notes": kept, "auto": auto,
            "notes_dropped": len(removed), "removed": removed}
