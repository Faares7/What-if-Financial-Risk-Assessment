"""Pre-calculate the demo examples so they appear instantly on stage.

Results are saved per (question + current CFO rules), so run this again after changing the rules
you plan to demo with. Use --fresh to recompute even if a saved result exists.

Run from backend/:  .venv\\Scripts\\python.exe -m scripts.warm_cache [--fresh]
"""
import argparse
import time

from app import db
from app.agents.graph import run
from app.examples import EXAMPLES


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--fresh", action="store_true")
    args = p.parse_args()

    rules = db.list_constraints()
    print(f"CFO rules in use: {[r['text'] for r in rules] or 'none'}")
    for e in EXAMPLES:
        key = db.result_key(e["question"], rules, {})
        if db.get_result(key) and not args.fresh:
            print(f"  already saved: {e['label']}")
            continue
        t = time.time()
        report = run(e["question"], rules, {})
        db.save_result(key, e["question"], report)
        broken = [c["name"] for c in report["covenants"] if not c["ok"]]
        print(f"  saved: {e['label']:<18} {time.time() - t:5.1f}s  broken promises: {broken or 'none'}")


if __name__ == "__main__":
    main()
