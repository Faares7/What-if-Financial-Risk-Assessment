"""Print baseline vs shocked numbers for a scenario, straight from the calculator.

Run from backend/:
    .venv\\Scripts\\python.exe -m scripts.run_scenario --usd-egp 70
    .venv\\Scripts\\python.exe -m scripts.run_scenario --usd-egp 70 --price 10 --trace
"""
import argparse

from app.engine.models import Shock, load_company, load_terms
from app.engine.simulate import compare, simulate


def fmt(x, key=""):
    if x is None:
        return "n/a"
    if key in ("dscr", "leverage"):
        return f"{x:.2f}x"
    if key.endswith("_pct"):
        return f"{x:.1f}%"
    if key == "runway_months":
        return f"{x:.1f}"
    return f"{x:,.1f}"


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--usd-egp", type=float, dest="usd_egp_rate")
    p.add_argument("--egp-bps", type=float, dest="egp_rate_change_bps")
    p.add_argument("--usd-bps", type=float, dest="usd_rate_change_bps")
    p.add_argument("--volume", type=float, dest="volume_change_pct")
    p.add_argument("--price", type=float, dest="price_change_pct")
    p.add_argument("--inputs", type=float, dest="input_cost_change_pct")
    p.add_argument("--wages", type=float, dest="wage_change_pct")
    p.add_argument("--dso", type=float, dest="dso_change_days")
    p.add_argument("--credit", type=float, default=0.0, help="extra credit line, EGP millions")
    p.add_argument("--trace", action="store_true", help="show every formula line")
    args = vars(p.parse_args())
    credit, show_trace = args.pop("credit"), args.pop("trace")

    company, terms = load_company(), load_terms()
    shock = Shock(**args)
    base = simulate(company, terms)
    shocked = simulate(company, terms, shock, extra_credit_line=credit)

    print(f"\n{company.name}  |  shock: {shock.model_dump(exclude_none=True)}  (EGP millions)\n")
    print(f"{'KPI':<42}{'Baseline':>12}{'Shocked':>12}")
    print("-" * 66)
    for row in compare(base, shocked):
        print(f"{row['label']:<42}{fmt(row['baseline'], row['key']):>12}{fmt(row['shocked'], row['key']):>12}")

    print("\nLoan promises (covenants):")
    for c in shocked.covenants:
        mark = "OK    " if c["ok"] else "BREACH"
        print(f"  [{mark}] {c['name']}: {fmt(c['value'], c['metric'])} (must be {c['op']} {c['threshold']})"
              f"  <- {c['source']['doc']} {c['source']['clause']}")
    if shocked.step_up_triggered:
        print("  [PENALTY] EGP loan interest step-up triggered (EGP Revolving Credit Facility 4.3)")

    if show_trace:
        print("\nCalculation trace (shocked):")
        for line in shocked.trace:
            print(f"  {line.label:<42}{fmt(line.value, line.key):>12}   = {line.formula}")


if __name__ == "__main__":
    main()
