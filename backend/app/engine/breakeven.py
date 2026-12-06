"""Break-even finder: how far can each main lever move before a loan promise breaks (or, if one is already
broken, how far it must come back to fix everything)? Exact search by bisection over the calculator. No AI."""
from app.engine.models import Company, ContractTerms, Shock
from app.engine.simulate import simulate

# field, label, unit, neutral value, worst value, best value
LEVERS = [
    ("usd_egp_rate", "Dollar rate (USD/EGP)", "rate", None, 250.0, 25.0),
    ("volume_change_pct", "Units sold", "pct", 0.0, -95.0, 60.0),
    ("egp_rate_change_bps", "Egypt interest rate", "bps", 0.0, 3000.0, -1900.0),
    ("input_cost_change_pct", "Raw material prices", "pct", 0.0, 300.0, -60.0),
]


def _broken(company, terms, shock, credit) -> list[str]:
    r = simulate(company, terms, shock, extra_credit_line=credit)
    return [c["name"] for c in r.covenants if not c["ok"]]


def find_breakevens(company: Company, terms: ContractTerms, shock: Shock, credit: float = 0.0) -> list[dict]:
    out = []
    for field, label, unit, neutral, worst, best in LEVERS:
        now = getattr(shock, field)
        if now is None:
            now = company.market.usd_egp if field == "usd_egp_rate" else neutral

        def broken_at(x):
            return _broken(company, terms, shock.model_copy(update={field: x}), credit)

        start_broken = broken_at(now)
        target = best if start_broken else worst
        end_broken = broken_at(target)
        if bool(start_broken) == bool(end_broken):          # never crosses inside the range
            out.append({"lever": field, "label": label, "unit": unit, "now": now, "limit": None,
                        "kind": "cannot_fix" if start_broken else "safe", "promise": None})
            continue
        good, bad = (target, now) if start_broken else (now, target)
        for _ in range(50):
            mid = (good + bad) / 2
            if broken_at(mid):
                bad = mid
            else:
                good = mid
        out.append({"lever": field, "label": label, "unit": unit, "now": round(now, 4),
                    "limit": round(good, 2 if unit != "bps" else 0),
                    "kind": "fix_at" if start_broken else "breaks_at",
                    "promise": ", ".join(broken_at(bad)) if not start_broken else ", ".join(start_broken)})
    return out
