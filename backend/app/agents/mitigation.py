"""Mitigation check: the calculator re-runs every option the AI proposed, after enforcing caps and constraints."""
import re

from app.engine.models import Company, ContractTerms, ItemChange, Shock
from app.engine.simulate import simulate


def price_cap(terms: ContractTerms, constraints: list[dict]) -> tuple[float | None, str]:
    caps = []
    if terms.customer_price_cap:
        caps.append((terms.customer_price_cap.max_increase_pct, "Distribution Agreement 6.1"))
    for c in constraints:
        if c.get("type") == "max_price_increase_pct" and c.get("value") is not None:
            caps.append((float(c["value"]), "CFO constraint"))
    return min(caps) if caps else (None, "")


def demand_volume(shock: Shock, extra_price: float, elasticity: float) -> float | None:
    """Units sold after price changes. A volume the user stated is kept; price rises add the elasticity effect."""
    if shock.volume_change_pct is not None:
        base = shock.volume_change_pct
    elif shock.price_change_pct:
        base = elasticity * shock.price_change_pct
    else:
        base = 0.0
    total = base + elasticity * extra_price
    return total if total else None


def apply_demand(shock: Shock, elasticity: float) -> tuple[Shock, str | None]:
    """For the scenario itself: if the CFO changed prices but said nothing about volume, apply the elasticity estimate."""
    if shock.price_change_pct and shock.volume_change_pct is None:
        vol = round(elasticity * shock.price_change_pct, 2)
        return shock.model_copy(update={"volume_change_pct": vol}), \
            f"Price {shock.price_change_pct:+g}% -> units sold {vol:+g}% (elasticity {elasticity:g}, editable)"
    return shock, None


# Realistic limits for what one option can achieve (the AI sometimes copies a break-even number as a lever).
LIMITS = {"input_cost_change_pct": (-10.0, "material prices"), "wage_change_pct": (-10.0, "salaries"),
          "overheads_change_pct": (-20.0, "factory overheads"), "capex_change_pct": (-50.0, "investment spending")}


def check_mitigations(mitigations: list[dict], shock: Shock, company: Company, terms: ContractTerms,
                      constraints: list[dict], elasticity: float, base_credit: float) -> list[dict]:
    cap, cap_source = price_cap(terms, constraints)
    out = []
    for m in mitigations:
        lv = {k: v for k, v in (m.get("levers") or {}).items() if v not in (None, 0)}
        notes = []
        # A price CUT is not a rescue option; the AI usually meant material costs (its own text says so).
        if lv.get("price_change_pct", 0) < 0:
            p = lv.pop("price_change_pct")
            text = f"{m.get('title', '')} {m.get('description', '')}".lower()
            if "input_cost_change_pct" not in lv and re.search(r"material|supplier|input", text):
                lv["input_cost_change_pct"] = p
                notes.append(f"Read as material costs {p:g}% (as the option's text says), not a price cut")
            else:
                notes.append(f"Ignored a {p:g}% price cut: lowering prices does not help here")
        for key, (floor, what) in LIMITS.items():
            if lv.get(key) is not None and lv[key] < floor:
                notes.append(f"Cut in {what} limited from {lv[key]:g}% to {floor:g}% (a bigger cut is not realistic for one option)")
                lv[key] = floor
        price = lv.get("price_change_pct", 0.0)
        already = shock.price_change_pct or 0.0
        if cap is not None and price and already + price > cap:
            new_price = max(0.0, cap - already)
            notes.append(f"Price rise reduced from {price:g}% to {new_price:g}% ({cap_source} cap of {cap:g}%)")
            price = new_price
        if price and terms.board_price_approval and already + price > terms.board_price_approval.above_pct:
            notes.append(f"Needs Board approval: price rise above {terms.board_price_approval.above_pct:g}% (Board Treasury Policy 5.2)")
        credit = max(0.0, lv.get("extra_credit_line", 0.0))

        if not lv:
            out.append({**m, "numeric": False, "notes": notes, "result": None})
            continue

        # Levers change the company's own cost lines, ON TOP of the scenario. They must not replace the scenario's
        # fields: that would switch off knock-on effects (the union raise, local price rises) and flatter the option.
        extra = [ItemChange(item=item, mode="pct", value=max(-100.0, lv[key]))
                 for key, item in (("capex_change_pct", "capex"), ("overheads_change_pct", "factory_overheads"),
                                   ("input_cost_change_pct", "imported_materials"), ("input_cost_change_pct", "local_materials"))
                 if lv.get(key)]
        new = shock.model_copy(update={
            "changes": [*shock.changes, *extra],
            "price_change_pct": (already + price) or None,
            "volume_change_pct": demand_volume(shock, price, elasticity),
        })
        option_company = company
        if lv.get("wage_change_pct"):
            option_company = company.model_copy(deep=True)
            option_company.income.wages *= 1 + lv["wage_change_pct"] / 100
        if price:
            notes.append(f"Assumes units sold change {elasticity * price:+.1f}% because of the price rise (elasticity {elasticity:g})")
        r = simulate(option_company, terms, new, extra_credit_line=base_credit + credit)
        out.append({
            **m, "levers_applied": {"price_change_pct": price or None, "extra_credit_line": credit or None,
                                    "input_cost_change_pct": lv.get("input_cost_change_pct"),
                                    "wage_change_pct": lv.get("wage_change_pct"),
                                    "capex_change_pct": lv.get("capex_change_pct"),
                                    "overheads_change_pct": lv.get("overheads_change_pct")},
            "numeric": True, "notes": notes,
            "result": {
                "dscr": r.values["dscr"], "leverage": r.values["leverage"], "cash_end": r.values["cash_end"],
                "liquidity": r.values["liquidity"], "step_up_triggered": r.step_up_triggered,
                "covenants": [{"name": c["name"], "ok": c["ok"], "value": c["value"]} for c in r.covenants],
                "fixes_all_breaches": all(c["ok"] for c in r.covenants),
            },
        })
    return out
