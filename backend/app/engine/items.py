"""Every number in the company's books that a what-if question can change.

The main levers (exchange rate, interest rates, sales, prices, material prices, salaries, payment days)
live on Shock as named fields. Everything else - debt, cash, capex, overheads, tax ... - is an "item"
from this catalogue. A change is {item, mode, value}:
    mode "pct": change by value percent        ("debt rises 150%")
    mode "add": change by value (item's unit)  ("we borrow 200 million more")
    mode "set": new value (item's unit)        ("cash falls to 20 million")
Python converts every change into a percent of the item's current size and scales all the
underlying numbers by it. No AI involved here.
"""
from typing import Callable

from app.engine.models import Company

EGP = "EGP millions"


def _get(company: Company, path: str) -> float:
    obj = company
    for part in path.split("."):
        obj = getattr(obj, part)
    return obj


def _set(company: Company, path: str, value: float) -> None:
    *parents, last = path.split(".")
    obj = company
    for part in parents:
        obj = getattr(obj, part)
    setattr(obj, last, value)


USD_PRINCIPAL = "debt.usd_term_loan.principal_usd_m"
USD_REPAY = "debt.usd_term_loan.annual_repayment_usd_m"
EGP_DRAWN = "debt.egp_revolver.drawn"


def _total_debt(c: Company) -> float:
    return c.debt.usd_term_loan.principal_usd_m * c.market.usd_egp + c.debt.egp_revolver.drawn


# key: (label, unit, paths scaled together, size function, words that must appear in the question)
ITEMS: dict[str, dict] = {
    "total_debt": {"label": "Total debt (both loans)", "unit": EGP,
                   "paths": [USD_PRINCIPAL, USD_REPAY, EGP_DRAWN], "size": _total_debt,
                   "words": r"debt|borrow|loan|leverag|indebted|liabilit|financing"},
    "usd_loan": {"label": "USD loan", "unit": "USD millions", "paths": [USD_PRINCIPAL, USD_REPAY],
                 "words": r"usd loan|dollar loan|term loan|usd debt|dollar debt|usd borrow|dollar borrow"},
    "egp_loan": {"label": "EGP loan (amount used)", "unit": EGP, "paths": [EGP_DRAWN],
                 "words": r"egp loan|pound loan|local loan|revolv|overdraft|egp debt|local debt|drawn|draw down|drawdown"},
    "credit_limit": {"label": "EGP credit line size (limit)", "unit": EGP, "paths": ["debt.egp_revolver.limit"],
                     "words": r"limit|credit line|facility|revolv"},
    "cash": {"label": "Cash in the bank today", "unit": EGP, "paths": ["balance.cash"],
             "words": r"cash|liquidity|bank balance|deposit"},
    "capex": {"label": "Investment spending (capex)", "unit": EGP, "paths": ["income.capex"],
              "words": r"capex|capital expenditure|invest|expan|machine|equipment|plant|factory|production line|new line|build|spend"},
    "factory_overheads": {"label": "Factory overheads (energy, rent, maintenance)", "unit": EGP,
                          "paths": ["income.factory_overheads"],
                          "words": r"overhead|factory|energy|electric|utilit|rent|gas|fuel|power|maintenance"},
    "other_opex": {"label": "Other operating costs (admin, logistics, marketing)", "unit": EGP,
                   "paths": ["income.other_opex"],
                   "words": r"operating cost|opex|admin|marketing|expense|logistic|shipping|transport|freight|overhead"},
    "imported_materials": {"label": "Imported materials bill (USD)", "unit": "USD millions",
                           "paths": ["income.usd_materials_usd_m"],
                           "words": r"import|tariff|customs|duty|shipping|freight"},
    "local_materials": {"label": "Local materials bill", "unit": EGP, "paths": ["income.local_materials"],
                        "words": r"local|domestic"},
    "depreciation": {"label": "Depreciation", "unit": EGP, "paths": ["income.depreciation"],
                     "words": r"depreciat|amorti"},
    "tax_rate": {"label": "Corporate tax rate", "unit": "percent", "paths": ["income.tax_rate_pct"],
                 "words": r"tax"},
    "usd_loan_margin": {"label": "USD loan margin (bank's extra rate)", "unit": "percent",
                        "paths": ["debt.usd_term_loan.margin_pct"], "words": r"margin|spread"},
    "egp_loan_margin": {"label": "EGP loan margin (bank's extra rate)", "unit": "percent",
                        "paths": ["debt.egp_revolver.margin_pct"], "words": r"margin|spread"},
    "loan_repayments": {"label": "Yearly USD loan repayment", "unit": "USD millions", "paths": [USD_REPAY],
                        "words": r"repay|instal|amorti|principal"},
}


def size(company: Company, key: str) -> float:
    item = ITEMS[key]
    fn: Callable | None = item.get("size")
    return fn(company) if fn else _get(company, item["paths"][0])


def as_pct(company: Company, key: str, mode: str, value: float) -> float:
    """Any change expressed as percent of the item's current size."""
    if mode == "pct":
        return value
    now = size(company, key)
    if now == 0:
        raise ValueError(f"{ITEMS[key]['label']} is 0 today, so it cannot be changed by an amount")
    target = now + value if mode == "add" else value
    return (target / now - 1) * 100


def apply_changes(company: Company, changes) -> tuple[Company, list[dict]]:
    """Returns a changed copy of the company plus one line per change for the trace."""
    if not changes:
        return company, []
    c = company.model_copy(deep=True)
    lines = []
    for ch in changes:
        pct = as_pct(company, ch.item, ch.mode, ch.value)
        factor = max(0.0, 1 + pct / 100)
        before = size(company, ch.item)
        for path in ITEMS[ch.item]["paths"]:
            _set(c, path, _get(c, path) * factor)
        lines.append({"key": f"change_{ch.item}", "label": ITEMS[ch.item]["label"],
                      "before": before, "after": size(c, ch.item), "pct": pct})
    return c, lines


def describe(company: Company, changes) -> list[str]:
    out = []
    for ch in changes:
        item = ITEMS[ch.item]
        before = size(company, ch.item)
        pct = as_pct(company, ch.item, ch.mode, ch.value)
        after = max(0.0, before * (1 + pct / 100))
        out.append(f"{item['label']} {before:,.4g} -> {after:,.4g} {item['unit']} ({pct:+.4g}%)")
    return out
