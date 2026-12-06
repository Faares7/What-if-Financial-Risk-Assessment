"""Run the full agent pipeline on a question and print the report.

Run from backend/:
    .venv\\Scripts\\python.exe -m scripts.run_pipeline "What if USD/EGP jumps from 50 to 70?"
    .venv\\Scripts\\python.exe -m scripts.run_pipeline "..." --max-price 10 --credit 20 --json out.json
"""
import argparse
import json

from app.agents.graph import run_stream


def main():
    p = argparse.ArgumentParser()
    p.add_argument("question")
    p.add_argument("--max-price", type=float, help="CFO constraint: max price increase %%")
    p.add_argument("--credit", type=float, help="CFO constraint: extra credit line, EGP millions")
    p.add_argument("--json", help="also save the full report to this file")
    a = p.parse_args()

    constraints = []
    if a.max_price is not None:
        constraints.append({"type": "max_price_increase_pct", "value": a.max_price,
                            "text": f"We cannot raise prices by more than {a.max_price:g}%"})
    if a.credit is not None:
        constraints.append({"type": "extra_credit_line_egp", "value": a.credit,
                            "text": f"Assume an extra EGP {a.credit:g}M credit line"})

    report = None
    for ev in run_stream(a.question, constraints):
        if ev["type"] == "step":
            print(f"  ✓ {ev['label']} ({ev['seconds']}s)")
        else:
            report = ev["report"]

    r = report
    print(f"\nQUESTION: {r['question']}")
    print(f"UNDERSTOOD: {r['understood']}  assumptions: {r['parser_assumptions']}")
    if r["ignored"]:
        print(f"IGNORED: {r['ignored']}")
    if r["unsupported"]:
        print(f"UNSUPPORTED: {r['unsupported']}")
    print("\nCONTRACT CONTEXT (before calculation):")
    for c in r["contract_context"]:
        if c["applies"]:
            print(f"  - {c['effect']}  [{c['source']['doc']} {c['source']['clause']}]")
    print("\nKEY NUMBERS:")
    for row in r["comparison"]:
        if row["key"] in ("ebitda", "dscr", "leverage", "cash_end", "net_income"):
            f = lambda x: "n/a" if x is None else f"{x:,.2f}"
            print(f"  {row['label']:<40} {f(row['baseline']):>10} -> {f(row['shocked']):>10}")
    for c in r["covenants"]:
        print(f"  [{'OK' if c['ok'] else 'BROKEN'}] {c['name']}")
    print("\nMARKET:")
    for n in r["market"]["notes"]:
        print(f"  - {n}")
    print(f"  (dropped {r['market']['notes_dropped']} note(s) with unverified numbers)")
    print("\nRED FLAGS:")
    for f in r["red_flags"]:
        print(f"  [{f['severity'].upper()}] {f['title']}  <- {f['doc']} {f['clause']} p{f['page']} ({f['source']})")
        print(f"      {f['explanation']}")
        print(f"      \"{f['quote'][:140]}\"{' (quote replaced with real clause text)' if f['quote_replaced'] else ''}")
    print(f"  checks: {r['risk_checks']}")
    print(f"\nHEADLINE: {r['headline']}\nBRIEF: {r['brief']}\nNUMBER CHECK: {r['number_check']}")
    print("\nOPTIONS (re-tested by the calculator):")
    for m in r["mitigations"]:
        res = m.get("result")
        tail = "non-numeric" if not res else (f"DSCR {res['dscr']:.2f}, leverage "
                                              f"{'n/a' if res['leverage'] is None else round(res['leverage'], 2)}, "
                                              f"{'FIXES ALL BREACHES' if res['fixes_all_breaches'] else 'still breaches'}")
        print(f"  - {m['title']}: {m['description']}\n      -> {tail}")
        for n in m.get("notes", []):
            print(f"      note: {n}")
    print(f"\nTIMINGS: {r['timings']}  TOTAL: {r['total_seconds']}s")
    if a.json:
        with open(a.json, "w", encoding="utf-8") as fh:
            json.dump(r, fh, indent=2, ensure_ascii=False)


if __name__ == "__main__":
    main()
