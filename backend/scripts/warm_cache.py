"""Pre-calculate the demo examples so they appear instantly on stage.

Results are saved per (question + CFO rules). With no rules in the dashboard, every example is saved twice:
without rules, and with the demo script's rule (examples.DEMO_RULE), so the steps after adding it stay instant.
Use --fresh to recompute even if a saved result exists (e.g. on the event morning, for today's exchange rate).

Run from backend/:  .venv\\Scripts\\python.exe -m scripts.warm_cache [--fresh] [--no-demo-rule]
"""
import argparse
import time

from app import db
from app.agents.graph import run
from app.examples import DEMO_RULE, EXAMPLES


def warm(rules: list[dict], fresh: bool):
    print(f"CFO rules in use: {[r['text'] for r in rules] or 'none'}")
    for e in EXAMPLES:
        key = db.result_key(e["question"], rules, {})
        if db.get_result(key) and not fresh:
            print(f"  already saved: {e['label']}")
            continue
        t = time.time()
        report = run(e["question"], rules, {})
        db.save_result(key, e["question"], report)
        broken = [c["name"] for c in report["covenants"] if not c["ok"]]
        print(f"  saved: {e['label']:<18} {time.time() - t:5.1f}s  broken promises: {broken or 'none'}")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--fresh", action="store_true")
    p.add_argument("--no-demo-rule", action="store_true", help="skip the second pass with the demo CFO rule")
    args = p.parse_args()

    rules = db.list_constraints()
    warm(rules, args.fresh)
    if not rules and not args.no_demo_rule:
        warm([DEMO_RULE], args.fresh)


if __name__ == "__main__":
    main()
