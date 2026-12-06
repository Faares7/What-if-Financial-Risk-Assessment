"""Month-by-month cash for the plan year. Spreads the yearly numbers over the months using the plan:
sales seasonality, customers paying ~2 months later, suppliers paid ~1 month later, loan interest and
repayments on the contract dates, quarterly tax, capex timing. December's closing cash always equals the
yearly calculation (checked by the tests). No AI.
"""


def monthly_cash(plan, v: dict, opening_cash: float, one_off: float) -> list[dict]:
    months, season = plan.months, plan.sales_seasonality
    rev = [v["revenue"] * s / 12 for s in season]
    mat = [(v["usd_materials"] + v["local_materials"]) * s / 12 for s in season]
    fixed = (v["factory_overheads"] + v["wages"] + v["other_opex"] + v.get("shortfall_fee", 0)) / 12
    usd_repay_egp = v["repayments"] - v.get("egp_repayments", 0)

    rows, cash = [], opening_cash
    for i, name in enumerate(months):
        m = i + 1
        collections = rev[(i - plan.collection_lag_months) % 12]
        supplier_pay = mat[(i - plan.supplier_payment_lag_months) % 12]
        interest = v["egp_interest"] / 12 + (v["usd_interest"] / len(plan.usd_interest_months)
                                             if m in plan.usd_interest_months else 0)
        repay = v.get("egp_repayments", 0) / 12 + (usd_repay_egp / len(plan.usd_repayment_months)
                                                     if m in plan.usd_repayment_months else 0)
        tax = v["tax"] / len(plan.tax_payment_months) if m in plan.tax_payment_months else 0
        capex = v["capex"] * plan.capex_share_by_month[i]
        other = (v["working_capital_cash"] - one_off) if m == plan.one_off_month else 0
        flow = collections - supplier_pay - fixed - interest - repay - tax - capex + other
        cash += flow
        rows.append({"month": name, "sales": round(rev[i], 3), "cash_in": round(collections, 3),
                     "cash_out": round(collections - flow, 3), "cash": round(cash, 3)})
    return rows
