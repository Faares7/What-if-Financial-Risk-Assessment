"""The calculator: a driver-based, one-year financial model.

All money is EGP millions per year. The same formulas run for the baseline and for
any shock; only the inputs (drivers) change. No AI is involved here.

Simplifications (deliberate, for the MVP):
- one year, no month-by-month timing
- materials scale with volume; overheads, wages and other opex are fixed
- DSCR = EBITDA / (interest + principal repayments)
- leverage uses opening cash and debt
"""
from dataclasses import dataclass, field
from typing import Optional

from app.engine.drivers import Drivers, expand
from app.engine.models import Company, ContractTerms, Shock
from app.engine.monthly import monthly_cash


@dataclass
class Line:
    key: str
    label: str
    value: Optional[float]
    formula: str


@dataclass
class Result:
    values: dict[str, Optional[float]]
    covenants: list[dict]
    step_up_triggered: bool
    effective_fx: float
    trace: list[Line] = field(default_factory=list)
    monthly: list[dict] = field(default_factory=list)
    drivers: Drivers | None = None

    def to_dict(self) -> dict:
        return {
            "values": self.values,
            "covenants": self.covenants,
            "step_up_triggered": self.step_up_triggered,
            "effective_fx": self.effective_fx,
            "trace": [line.__dict__ for line in self.trace],
            "monthly": self.monthly,
        }


def effective_fx(new_rate: float, base_rate: float, threshold_pct: float, supplier_share: float) -> float:
    """Exchange rate we effectively pay the supplier after the FX-sharing clause.

    The first `threshold_pct` of any move is ours in full; beyond that the
    supplier absorbs `supplier_share` of the excess. Works for moves up or down.
    """
    move = new_rate / base_rate - 1
    t = threshold_pct / 100
    if abs(move) <= t:
        return new_rate
    sign = 1 if move > 0 else -1
    excess = abs(move) - t
    effective_move = sign * (t + excess * (1 - supplier_share))
    return base_rate * (1 + effective_move)


def _pct(x: Optional[float]) -> float:
    return 1 + (x or 0) / 100


def simulate(company: Company, terms: ContractTerms, shock: Shock = Shock(),
             extra_credit_line: float = 0.0) -> Result:
    trace: list[Line] = []

    def rec(key: str, label: str, value: Optional[float], formula: str) -> Optional[float]:
        trace.append(Line(key, label, None if value is None else round(value, 4), formula))
        return value

    # Any other number in the books the scenario changes (debt, cash, capex, overheads ...)
    from app.engine.items import apply_changes
    company, changed = apply_changes(company, shock.changes)
    for ch in changed:
        rec(ch["key"], f"{ch['label']} (changed)", ch["after"], f"{ch['before']:.4g} {ch['pct']:+.4g}%")

    inc, bal, mkt = company.income, company.balance, company.market
    usd_loan, egp_loan = company.debt.usd_term_loan, company.debt.egp_revolver

    # --- Drivers (customers, suppliers, staff and knock-on effects are expanded here) ---
    d = expand(company, shock)
    for key, label, value, formula in d.lines:
        rec(key, label, value, formula)
    fx = shock.usd_egp_rate or mkt.usd_egp
    vol, price, wage_cost = d.vol, d.price, d.wages
    egp_base_rate = (mkt.egp_policy_rate_pct + (shock.egp_rate_change_bps or 0) / 100) / 100
    usd_base_rate = (mkt.usd_base_rate_pct + (shock.usd_rate_change_bps or 0) / 100) / 100

    if terms.supplier_fx_sharing:
        s = terms.supplier_fx_sharing
        shared = effective_fx(fx, mkt.usd_egp, s.threshold_pct, s.supplier_share)
        fx_materials = d.fx_clause_cover * shared + (1 - d.fx_clause_cover) * fx
        fx_note = f"{fx} softened by supplier clause {s.source.clause}"
        if d.fx_clause_cover < 1:
            fx_note += f" on {d.fx_clause_cover:.0%} of imports (clause supplier lost)"
    else:
        fx_materials, fx_note = fx, "no FX-sharing clause"
    rec("fx_materials", "Effective USD/EGP paid to supplier", fx_materials, fx_note)

    # --- Profit and loss ---
    revenue = rec("revenue", "Sales", inc.revenue * vol * price,
                  f"{inc.revenue} x volume {vol:.3f} x price {price:.3f}")
    usd_materials = rec("usd_materials", "Imported materials",
                        inc.usd_materials_usd_m * vol * d.inputs_usd * fx_materials,
                        f"${inc.usd_materials_usd_m}M x volume x input prices x {fx_materials:.2f}")
    local_materials = rec("local_materials", "Local materials", inc.local_materials * vol * d.inputs_local,
                          f"{inc.local_materials} x volume x input prices")
    overheads = rec("factory_overheads", "Factory overheads", inc.factory_overheads, "fixed")
    gross_profit = rec("gross_profit", "Gross profit", revenue - usd_materials - local_materials - overheads,
                       "sales - materials - factory overheads")
    rec("gross_margin_pct", "Gross margin %", gross_profit / revenue * 100, "gross profit / sales")
    wages = rec("wages", "Salaries", wage_cost, f"{inc.wages} x {wage_cost / inc.wages:.3f}")
    other_opex = rec("other_opex", "Other operating costs", inc.other_opex, "fixed")
    fee = 0.0
    mv = terms.supplier_min_volume
    if mv and vol < mv.min_pct_of_forecast / 100 - 1e-9 and not any(
            f["name"] == mv.supplier for f in d.failed_suppliers):
        share = next((x.share_pct for x in (company.suppliers.suppliers if company.suppliers else [])
                      if x.name == mv.supplier), 100) / 100
        bought = inc.usd_materials_usd_m * share * d.inputs_usd * fx_materials
        fee = (mv.min_pct_of_forecast / 100 - vol) * bought * mv.fee_pct / 100
    fee = rec("shortfall_fee", "Supplier shortfall fee", fee,
              f"buying below {mv.min_pct_of_forecast:g}% of forecast -> {mv.fee_pct:g}% of the shortfall "
              f"(clause {mv.source.clause})" if mv else "no minimum-volume clause")
    ebitda = rec("ebitda", "Operating profit (EBITDA)", gross_profit - wages - other_opex - fee,
                 "gross profit - salaries - other operating costs - shortfall fee")

    # --- Debt ---
    usd_debt_egp = rec("usd_debt_egp", "USD loan in pounds", usd_loan.principal_usd_m * fx,
                       f"${usd_loan.principal_usd_m}M x {fx}")
    net_debt = rec("net_debt", "Net debt", usd_debt_egp + egp_loan.drawn - bal.cash,
                   f"USD loan + EGP loan {egp_loan.drawn} - cash {bal.cash}")
    leverage = rec("leverage", "Debt-to-profit (Net debt / EBITDA)",
                   net_debt / ebitda if ebitda > 0 else None, "net debt / EBITDA (n/a if EBITDA <= 0)")

    step_up = bool(terms.egp_margin_step_up and (leverage is None or leverage > terms.egp_margin_step_up.leverage_above))
    step_add = terms.egp_margin_step_up.add_rate_pct / 100 if step_up else 0.0
    egp_rate = rec("egp_rate", "EGP loan interest rate",
                   egp_base_rate + egp_loan.margin_pct / 100 + step_add,
                   "central bank rate + margin" + (" + step-up penalty" if step_up else ""))
    usd_rate = rec("usd_rate", "USD loan interest rate", usd_base_rate + usd_loan.margin_pct / 100,
                   "USD base rate + margin")

    usd_interest = rec("usd_interest", "USD loan interest", usd_loan.principal_usd_m * usd_rate * fx,
                       f"${usd_loan.principal_usd_m}M x {usd_rate:.4f} x {fx}")
    egp_interest = rec("egp_interest", "EGP loan interest", egp_loan.drawn * egp_rate,
                       f"{egp_loan.drawn} x {egp_rate:.4f}")
    interest = rec("interest", "Total interest", usd_interest + egp_interest, "USD + EGP interest")
    rec("egp_repayments", "EGP loan repayments", egp_loan.annual_repayment, "per loan schedule")
    repayments = rec("repayments", "Loan repayments",
                     usd_loan.annual_repayment_usd_m * fx + egp_loan.annual_repayment,
                     f"${usd_loan.annual_repayment_usd_m}M x {fx} + {egp_loan.annual_repayment}")
    debt_service = rec("debt_service", "Total loan payments", interest + repayments, "interest + repayments")
    rec("dscr", "Loan payment coverage (DSCR)", ebitda / debt_service, "EBITDA / total loan payments")

    # --- Net income ---
    one_off = rec("one_off_costs", "One-off costs (severance)", d.one_off_costs, "from staff changes")
    ebt = rec("ebt", "Profit before tax", ebitda - inc.depreciation - interest - one_off,
              f"EBITDA - depreciation {inc.depreciation} - interest - one-off costs")
    tax = rec("tax", "Tax", max(0.0, ebt) * inc.tax_rate_pct / 100, f"{inc.tax_rate_pct}% of profit before tax")
    rec("net_income", "Net profit", ebt - tax, "profit before tax - tax")

    # --- Cash ---
    wc_cash = rec("working_capital_cash", "Cash tied up by slower customer payments",
                  -revenue * d.dso_change_days / 365, "- sales x extra days / 365")
    fcf = rec("free_cash_flow", "Cash flow after loan payments",
              ebitda - tax - inc.capex - debt_service + wc_cash - one_off,
              f"EBITDA - tax - capex {inc.capex} - loan payments + working capital - one-off costs")
    rec("capex", "Investment spending", inc.capex, "per plan")
    cash_end = rec("cash_end", "Cash at year end", bal.cash + fcf, f"opening cash {bal.cash} + cash flow")
    credit_available = rec("credit_available", "Unused credit lines",
                           max(0.0, egp_loan.limit - egp_loan.drawn) + extra_credit_line,
                           "undrawn EGP facility (never below 0) + extra credit line")
    rec("liquidity", "Cash + unused credit", cash_end + credit_available, "year-end cash + unused credit")
    rec("runway_months", "Months until money runs out",
        (bal.cash + credit_available) / (-fcf / 12) if fcf < 0 else None,
        "(cash + unused credit) / monthly cash burn (n/a if not burning cash)")

    values = {line.key: line.value for line in trace}

    # --- Month by month: the lowest cash point during the year ---
    months = []
    if company.plan:
        months = monthly_cash(company.plan, values, bal.cash, one_off)
        low = min(months, key=lambda m: m["cash"])
        low_value, low_note = low["cash"], f"lowest month: {low['month']}"
    else:
        low_value, low_note = min(bal.cash, cash_end), "no monthly plan: lower of opening and year-end cash"
    rec("cash_low", "Lowest cash during the year", low_value, low_note)
    values = {line.key: line.value for line in trace}

    covenants = []
    for c in terms.covenants:
        v = values.get(c.metric)
        ok = v is not None and (v >= c.threshold if c.op == ">=" else v <= c.threshold)
        covenants.append({
            "id": c.id, "name": c.name, "metric": c.metric, "op": c.op, "threshold": c.threshold,
            "value": v, "ok": ok,
            "headroom": None if v is None else round(v - c.threshold if c.op == ">=" else c.threshold - v, 4),
            "source": c.source.model_dump(),
        })

    return Result(values=values, covenants=covenants, step_up_triggered=step_up,
                  effective_fx=fx_materials, trace=trace, monthly=months, drivers=d)


KEY_KPIS = ["revenue", "gross_margin_pct", "ebitda", "interest", "net_income", "dscr",
            "leverage", "free_cash_flow", "cash_end", "cash_low", "liquidity", "runway_months"]


def compare(baseline: Result, shocked: Result) -> list[dict]:
    """Baseline vs shocked for the headline KPIs."""
    rows = []
    for key in KEY_KPIS:
        b, s = baseline.values.get(key), shocked.values.get(key)
        label = next(l.label for l in baseline.trace if l.key == key)
        rows.append({"key": key, "label": label, "baseline": b, "shocked": s,
                     "change": None if b is None or s is None else round(s - b, 4)})
    return rows
