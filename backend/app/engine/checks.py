"""Consistency check: the detail files must agree with the company totals before anything is calculated."""


def check_data(c) -> list[str]:
    problems = []

    def near(a, b, tol):
        return abs(a - b) <= tol

    if c.workforce:
        total = sum(d.cost_egp_m for d in c.workforce.departments)
        if not near(total, c.income.wages, 0.05):
            problems.append(f"department salaries add up to {total:g}, company wages are {c.income.wages:g}")
    if c.customers:
        share = sum(x.share_pct for x in c.customers)
        if not near(share, 100, 0.05):
            problems.append(f"customer shares add up to {share:g}%, not 100%")
        days = sum(x.share_pct * x.pay_days for x in c.customers) / 100
        if not near(days, c.balance.dso_days, 1):
            problems.append(f"customers pay in {days:.1f} days on average, company says {c.balance.dso_days:g}")
    if c.suppliers:
        for group in ("imported", "local"):
            share = sum(s.share_pct for s in c.suppliers.suppliers if s.group == group)
            if not near(share, 100, 0.05):
                problems.append(f"{group} supplier shares add up to {share:g}%, not 100%")
    if c.products:
        share = sum(p.share_pct for p in c.products)
        if not near(share, 100, 0.05):
            problems.append(f"product shares add up to {share:g}%, not 100%")
        i = c.income
        materials = i.usd_materials_usd_m * c.market.usd_egp + i.local_materials
        margin = (i.revenue - materials - i.factory_overheads) / i.revenue * 100
        avg = sum(p.share_pct * p.gross_margin_pct for p in c.products) / 100
        if not near(avg, margin, 1.5):
            problems.append(f"product margins average {avg:.1f}%, company gross margin is {margin:.1f}%")
    if c.plan:
        p = c.plan
        if len(p.sales_seasonality) != 12 or not near(sum(p.sales_seasonality), 12, 0.01):
            problems.append("sales seasonality must have 12 months averaging 1.0")
        if not near(sum(p.capex_share_by_month), 1, 0.001):
            problems.append("capex shares by month must add up to 1")
    return problems
