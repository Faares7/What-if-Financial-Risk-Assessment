"""Turns a shock into the calculator's drivers, using the detail files.

Lost customers, failed suppliers, staff changes and knock-on effects (dollar -> inflation -> union raise)
are all converted here into plain multipliers and one-off amounts. Every step is written to the trace.
No AI is involved.
"""
from dataclasses import dataclass, field

from app.engine.entities import find_customer, find_departments, find_supplier
from app.engine.models import Company, Shock

NOTICE_MONTHS = 1          # staff changes take effect after one month (30 days' notice)


def _pct(x) -> float:
    return 1 + (x or 0) / 100


@dataclass
class Drivers:
    vol: float = 1.0
    price: float = 1.0
    inputs_usd: float = 1.0
    inputs_local: float = 1.0
    wages: float = 0.0
    dso_change_days: float = 0.0
    fx_clause_cover: float = 1.0          # share of imported materials still covered by the supplier FX clause
    one_off_costs: float = 0.0            # severance etc. (cash and profit, not operating profit)
    lost_customers: list = field(default_factory=list)
    failed_suppliers: list = field(default_factory=list)
    staff: list = field(default_factory=list)
    chain: dict = field(default_factory=dict)
    lines: list = field(default_factory=list)          # trace lines: (key, label, value, formula)

    def note(self, key, label, value, formula):
        self.lines.append((key, label, value, formula))


def expand(company: Company, shock: Shock) -> Drivers:
    d = Drivers(vol=_pct(shock.volume_change_pct), price=_pct(shock.price_change_pct),
                inputs_usd=_pct(shock.input_cost_change_pct), inputs_local=_pct(shock.input_cost_change_pct),
                dso_change_days=shock.dso_change_days or 0.0)
    inc = company.income

    # --- Lost customers: their sales disappear; the remaining customers' payment days apply ---
    lost = []
    for name in shock.lost_customers:
        c = find_customer(company, name)
        if c and c not in lost:
            lost.append(c)
    if lost:
        share = sum(c.share_pct for c in lost)
        d.vol *= 1 - share / 100
        rest = [c for c in company.customers if c not in lost]
        old_days = sum(c.share_pct * c.pay_days for c in company.customers) / 100
        new_days = sum(c.share_pct * c.pay_days for c in rest) / sum(c.share_pct for c in rest)
        d.dso_change_days += new_days - old_days
        d.lost_customers = [{"name": c.name, "share_pct": c.share_pct, "pay_days": c.pay_days,
                             "contract_end": c.contract_end, "note": c.note} for c in lost]
        d.note("lost_sales_pct", "Sales lost with the customer(s)", -share,
               " + ".join(f"{c.name} {c.share_pct:g}%" for c in lost))
        d.note("lost_customers_days", "Average payment days of remaining customers", new_days,
               f"was {old_days:.1f} days")

    # --- Failed suppliers: switch to the backup (price premium), production gap until the backup is ready ---
    failed = []
    for name in shock.failed_suppliers:
        s = find_supplier(company, name)
        if s and s not in failed:
            failed.append(s)
    for s in failed:
        premium = s.share_pct / 100 * s.backup.price_premium_pct / 100
        if s.group == "imported":
            d.inputs_usd *= 1 + premium
        else:
            d.inputs_local *= 1 + premium
        cover = company.suppliers.stock_cover_weeks.get(s.group, 0)
        gap_weeks = max(0.0, s.backup.ramp_up_weeks - cover)
        d.vol *= 1 - gap_weeks / 52
        if s.has_fx_clause:
            d.fx_clause_cover -= s.share_pct / 100
        d.failed_suppliers.append({"name": s.name, "material": s.material, "share_pct": s.share_pct, "group": s.group,
                                   "backup": s.backup.name, "premium_pct": s.backup.price_premium_pct,
                                   "ramp_up_weeks": s.backup.ramp_up_weeks, "stock_cover_weeks": cover,
                                   "weeks_without_supply": gap_weeks, "loses_fx_clause": s.has_fx_clause})
        d.note(f"supplier_{s.group}_premium", f"Backup supplier for {s.name}: extra cost",
               premium * 100, f"{s.share_pct:g}% of {s.group} materials x {s.backup.price_premium_pct:g}% premium ({s.backup.name})")
        d.note(f"supplier_gap_weeks", f"Weeks without {s.material.lower()}", gap_weeks,
               f"backup needs {s.backup.ramp_up_weeks:g} weeks - stock covers {cover:g} weeks -> units sold x {1 - gap_weeks / 52:.3f}")

    # --- Staff changes by department: salary saving after notice, severance, lost output beyond spare capacity ---
    wages = inc.wages
    effective = (12 - NOTICE_MONTHS) / 12
    sev_rule = (company.workforce.policies.get("severance", {}) if company.workforce else {})
    sev_months = sev_rule.get("months_per_year_of_service", 2)
    for ch in shock.staff_changes:
        for dep in find_departments(company, ch.department):
            people = round(dep.headcount * abs(ch.pct) / 100)
            delta = dep.cost_egp_m * ch.pct / 100 * effective
            wages += delta
            severance = 0.0
            output_loss = 0.0
            if ch.pct < 0:
                monthly_pay = dep.cost_egp_m / dep.headcount / 12
                severance = people * monthly_pay * sev_months * dep.avg_tenure_years
                d.one_off_costs += severance
                if dep.id == "production" and abs(ch.pct) > dep.spare_capacity_pct:
                    output_loss = (abs(ch.pct) - dep.spare_capacity_pct) * effective
                    d.vol *= 1 - output_loss / 100
            d.staff.append({"department": dep.name, "pct": ch.pct, "people": people * (1 if ch.pct > 0 else -1),
                            "salary_change": round(delta, 3), "severance": round(severance, 3),
                            "output_loss_pct": round(output_loss, 2)})
            d.note(f"staff_{dep.id}", f"{dep.name} salaries after {ch.pct:+g}% staff", dep.cost_egp_m + delta,
                   f"{dep.cost_egp_m:g} {ch.pct:+g}% x {effective:.3f} of the year (after {NOTICE_MONTHS} month notice)")
            if severance:
                d.note(f"severance_{dep.id}", f"Severance: {people} {dep.name.lower()} staff", severance,
                       f"{people} people x monthly pay {monthly_pay:.4f} x {sev_months:g} months x {dep.avg_tenure_years:g} years")
            if output_loss:
                d.note("production_output_loss", "Output lost (cut beyond spare capacity)", -output_loss,
                       f"cut {abs(ch.pct):g}% - spare {dep.spare_capacity_pct:g}%, from month {NOTICE_MONTHS + 1}")

    # --- Knock-on effects: a dearer dollar lifts inflation, which lifts the union raise and local prices ---
    fx = shock.usd_egp_rate or company.market.usd_egp
    move = (fx / company.market.usd_egp - 1) * 100
    pass_through = company.history.get("fx_to_inflation_pass_through", {}).get("value", 0)
    union = (company.workforce.policies.get("union_raise") if company.workforce else None)
    if shock.chain_effects and move > 0 and pass_through:
        base_infl = company.market.inflation_pct
        extra = pass_through * move
        d.chain = {"dollar_move_pct": round(move, 2), "pass_through": pass_through,
                   "inflation_before": base_infl, "inflation_after": round(base_infl + extra, 2)}
        d.note("chain_inflation", "Inflation after the dollar move (knock-on)", base_infl + extra,
               f"{base_infl:g}% + {pass_through:g} x dollar {move:+.1f}% (company history)")
        if union and shock.wage_change_pct is None:
            share, floor, month = union["share_of_inflation"], union["minimum_pct"], union["effective_month"]
            planned = max(floor, share * base_infl)
            new = max(floor, share * (base_infl + extra))
            months = (12 - month + 1) / 12
            factor = 1 + (new - planned) / 100 * months
            wages *= factor
            d.chain.update({"raise_planned_pct": round(planned, 2), "raise_new_pct": round(new, 2),
                            "raise_from_month": month, "wage_factor": round(factor, 4)})
            d.note("chain_union_raise", "Union raise (knock-on)", new,
                   f"{share:g} x inflation, min {floor:g}%; plan was {planned:.2f}%; extra applies from month {month} -> salaries x {factor:.4f}")
        if shock.input_cost_change_pct is None:
            local = 1 + extra / 100 * 0.5
            d.inputs_local *= local
            d.chain["local_materials_factor"] = round(local, 4)
            d.note("chain_local_prices", "Local material prices (knock-on)", (local - 1) * 100,
                   f"half of the extra inflation {extra:.2f}% (prices rise gradually over the year)")

    d.wages = wages * _pct(shock.wage_change_pct)
    return d
