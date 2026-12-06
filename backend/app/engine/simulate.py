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

from app.engine.models import Company, ContractTerms, Shock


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

    def to_dict(self) -> dict:
        return {
            "values": self.values,
            "covenants": self.covenants,
            "step_up_triggered": self.step_up_triggered,
            "effective_fx": self.effective_fx,
            "trace": [line.__dict__ for line in self.trace],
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

    # --- Drivers ---
    fx = shock.usd_egp_rate or mkt.usd_egp
    vol = _pct(shock.volume_change_pct)
    price = _pct(shock.price_change_pct)
    inputs = _pct(shock.input_cost_change_pct)
    wage = _pct(shock.wage_change_pct)
    egp_base_rate = (mkt.egp_policy_rate_pct + (shock.egp_rate_change_bps or 0) / 100) / 100
    usd_base_rate = (mkt.usd_base_rate_pct + (shock.usd_rate_change_bps or 0) / 100) / 100

    if terms.supplier_fx_sharing:
        s = terms.supplier_fx_sharing
        fx_materials = effective_fx(fx, mkt.usd_egp, s.threshold_pct, s.supplier_share)
        fx_note = f"{fx} softened by supplier clause {s.source.clause}"
    else:
        fx_materials, fx_note = fx, "no FX-sharing clause"
    rec("fx_materials", "Effective USD/EGP paid to supplier", fx_materials, fx_note)

    # --- Profit and loss ---
    revenue = rec("revenue", "Sales", inc.revenue * vol * price,
                  f"{inc.revenue} x volume {vol:.3f} x price {price:.3f}")
    usd_materials = rec("usd_materials", "Imported materials",
                        inc.usd_materials_usd_m * vol * inputs * fx_materials,
                        f"${inc.usd_materials_usd_m}M x volume x input prices x {fx_materials:.2f}")
    local_materials = rec("local_materials", "Local materials", inc.local_materials * vol * inputs,
                          f"{inc.local_materials} x volume x input prices")
    overheads = rec("factory_overheads", "Factory overheads", inc.factory_overheads, "fixed")
    gross_profit = rec("gross_profit", "Gross profit", revenue - usd_materials - local_materials - overheads,
                       "sales - materials - factory overheads")
    rec("gross_margin_pct", "Gross margin %", gross_profit / revenue * 100, "gross profit / sales")
    wages = rec("wages", "Salaries", inc.wages * wage, f"{inc.wages} x {wage:.3f}")
    other_opex = rec("other_opex", "Other operating costs", inc.other_opex, "fixed")
    ebitda = rec("ebitda", "Operating profit (EBITDA)", gross_profit - wages - other_opex,
                 "gross profit - salaries - other operating costs")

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
    repayments = rec("repayments", "Loan repayments",
                     usd_loan.annual_repayment_usd_m * fx + egp_loan.annual_repayment,
                     f"${usd_loan.annual_repayment_usd_m}M x {fx} + {egp_loan.annual_repayment}")
    debt_service = rec("debt_service", "Total loan payments", interest + repayments, "interest + repayments")
    rec("dscr", "Loan payment coverage (DSCR)", ebitda / debt_service, "EBITDA / total loan payments")

    # --- Net income ---
    ebt = rec("ebt", "Profit before tax", ebitda - inc.depreciation - interest,
              f"EBITDA - depreciation {inc.depreciation} - interest")
    tax = rec("tax", "Tax", max(0.0, ebt) * inc.tax_rate_pct / 100, f"{inc.tax_rate_pct}% of profit before tax")
    rec("net_income", "Net profit", ebt - tax, "profit before tax - tax")

    # --- Cash ---
    wc_cash = rec("working_capital_cash", "Cash tied up by slower customer payments",
                  -revenue * (shock.dso_change_days or 0) / 365, "- sales x extra days / 365")
    fcf = rec("free_cash_flow", "Cash flow after loan payments",
              ebitda - tax - inc.capex - debt_service + wc_cash,
              f"EBITDA - tax - capex {inc.capex} - loan payments + working capital")
    cash_end = rec("cash_end", "Cash at year end", bal.cash + fcf, f"opening cash {bal.cash} + cash flow")
    credit_available = rec("credit_available", "Unused credit lines",
                           max(0.0, egp_loan.limit - egp_loan.drawn) + extra_credit_line,
                           "undrawn EGP facility (never below 0) + extra credit line")
    rec("liquidity", "Cash + unused credit", cash_end + credit_available, "year-end cash + unused credit")
    rec("runway_months", "Months until money runs out",
        (bal.cash + credit_available) / (-fcf / 12) if fcf < 0 else None,
        "(cash + unused credit) / monthly cash burn (n/a if not burning cash)")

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
                  effective_fx=fx_materials, trace=trace)


KEY_KPIS = ["revenue", "gross_margin_pct", "ebitda", "interest", "net_income", "dscr",
            "leverage", "free_cash_flow", "cash_end", "liquidity", "runway_months"]


def compare(baseline: Result, shocked: Result) -> list[dict]:
    """Baseline vs shocked for the headline KPIs."""
    rows = []
    for key in KEY_KPIS:
        b, s = baseline.values.get(key), shocked.values.get(key)
        label = next(l.label for l in baseline.trace if l.key == key)
        rows.append({"key": key, "label": label, "baseline": b, "shocked": s,
                     "change": None if b is None or s is None else round(s - b, 4)})
    return rows
