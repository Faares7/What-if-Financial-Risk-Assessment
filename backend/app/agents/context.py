"""Context gathered BEFORE the calculation: contract terms (internal) and market facts (external)."""
from app.agents.grounding import allowed_numbers, unknown_numbers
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


MARKET_SYSTEM = (
    "You are an external market analyst for an Egyptian manufacturer that imports raw materials in US dollars. "
    "Write exactly 3 short bullet points for a CFO about how realistic this scenario is versus today's market, "
    "competitor pressure, and room to pass costs to customers. Use ONLY numbers given in the data. No other numbers."
)


def external_context(market: dict, company: Company, shock: Shock) -> dict:
    fx_live = market["fx"]["usd_egp"]
    budget = company.market.usd_egp
    b = market["benchmarks"]
    facts = {
        "company_budget_usd_egp": budget,
        "today_live_usd_egp": round(fx_live, 2),
        "today_vs_budget_pct": round((fx_live / budget - 1) * 100, 1),
        "company_gross_margin_pct": round((1 - (company.income.usd_materials_usd_m * budget + company.income.local_materials
                                                + company.income.factory_overheads) / company.income.revenue) * 100, 1),
        "egypt_inflation_pct": b["egypt_inflation_pct"]["value"],
        "competitors_average_imported_inputs_pct": b["sector_import_share_pct"]["value"],
        "competitors_average_gross_margin_pct": b["sector_gross_margin_pct"]["value"],
        "price_elasticity_estimate": b["price_elasticity"]["value"],
    }
    if shock.usd_egp_rate:
        facts["scenario_usd_egp"] = shock.usd_egp_rate
        facts["scenario_vs_today_pct"] = round((shock.usd_egp_rate / fx_live - 1) * 100, 1)
        facts["scenario_vs_budget_pct"] = round((shock.usd_egp_rate / budget - 1) * 100, 1)
    if shock.egp_rate_change_bps:
        facts["scenario_cbe_rate_pct"] = company.market.egp_policy_rate_pct + shock.egp_rate_change_bps / 100

    schema = {"type": "object", "properties": {"bullets": {"type": "array", "items": {"type": "string"}}},
              "required": ["bullets"]}
    try:
        out = chat(MARKET_SYSTEM, f"Data: {facts}", schema=schema)
        bullets = [b.strip().lstrip("-•* ").strip() for b in out.get("bullets", []) if b.strip()][:3]
    except Exception:
        bullets = []
    allowed = allowed_numbers(facts)
    kept = [b for b in bullets if not unknown_numbers(b, allowed)]
    return {"facts": facts, "fx": market["fx"], "notes": kept, "notes_dropped": len(bullets) - len(kept)}
