"""Rehearse the panel demo script against the running server and check what the audience will see.

Run from backend/ while start.ps1 is running:
    .venv\\Scripts\\python.exe -m scripts.rehearse            (one rehearsal)
    .venv\\Scripts\\python.exe -m scripts.rehearse --runs 2   (two in a row)
Leaves no CFO rules behind.
"""
import argparse
import json
import time

import httpx

API = "http://localhost:8000/api"
RULE = "We cannot raise prices by more than 10%"
FREE_FORM = [  # step 4: typed live; a different one each rehearsal, like a real audience question
    "What if the dollar hits 60 and sales fall 5%?",
    "What if our main supplier fails and the dollar rises to 62?",
    "What if interest rates rise 3% and we lose Nile Foods?",
]


def run(question: str) -> tuple[dict | None, list[str], float]:
    t0, report, errors = time.perf_counter(), None, []
    with httpx.stream("POST", f"{API}/scenario/stream", json={"question": question, "use_saved": True}, timeout=300) as r:
        for line in r.iter_lines():
            if not line.startswith("data:"):
                continue
            ev = json.loads(line[5:])
            if ev["type"] == "report":
                report = ev["report"]
            elif ev["type"] == "error":
                errors.append(ev["message"])
    return report, errors, time.perf_counter() - t0


def clear_rules():
    for c in httpx.get(f"{API}/constraints").json():
        httpx.delete(f"{API}/constraints/{c['id']}")


def common_checks(rep: dict) -> list[str]:
    bad = []
    if not rep.get("headline"):
        bad.append("empty headline")
    if not (rep.get("number_check") or {}).get("ok"):
        bad.append(f"unverified numbers {rep['number_check'].get('unknown_numbers')}")
    if len(rep.get("covenants", [])) != 3:
        bad.append("covenants missing")
    for k, a in (rep.get("team") or {}).items():
        if a.get("ran") and not a.get("findings"):
            bad.append(f"{k} agent ran but shows no findings")
    if not rep.get("mitigations"):
        bad.append("no options")
    return bad


def rehearse(n: int) -> bool:
    clear_rules()
    broken = lambda rep: [c["name"] for c in rep["covenants"] if not c["ok"]]
    ran = lambda rep, k: (rep.get("team") or {}).get(k, {}).get("ran")
    steps = [
        ("2. Dollar to 70", "What happens if USD/EGP jumps from 50 to 70?", lambda rep: [
            *([] if any("5.3" in str(c.get("source")) and c.get("applies") for c in rep["contract_context"]) else ["FX clause 5.3 not shown"]),
            *([] if any("DSCR" in b for b in broken(rep)) else ["DSCR breach not shown"])]),
        ("3. Add rule, re-run", "What happens if USD/EGP jumps from 50 to 70?", lambda rep: [
            *([] if rep.get("constraints") else ["CFO rule not applied"]),
            *[f"option raises prices {m['levers_applied']['price_change_pct']}% (> 10%)" for m in rep["mitigations"]
              if (m.get("levers_applied") or {}).get("price_change_pct") and m["levers_applied"]["price_change_pct"] > 10]]),
        ("4. Free-form (live)", FREE_FORM[(n - 1) % len(FREE_FORM)], lambda rep: [
            *([] if rep.get("understood") else ["question not turned into numbers"])]),
        ("5. Lose biggest customer", "What if we lose our biggest customer?", lambda rep: [
            *(["Workforce agent should be skipped"] if ran(rep, "workforce") else []),
            *([] if rep["monthly"]["minimum_cash"] > min(m["cash"] for m in rep["monthly"]["scenario"]) else ["cash not below minimum"])]),
        ("6. Cut production staff", "What if we lay off 10% of production staff?", lambda rep: [
            *(["Customers agent should be skipped"] if ran(rep, "commercial") else []),
            *([] if ran(rep, "workforce") else ["Workforce agent missing"]),
            *(["promises should all be kept"] if broken(rep) else [])]),
    ]
    print(f"\n=== Rehearsal {n} ===")
    ok = True
    for label, q, specific in steps:
        if label.startswith("3."):
            httpx.post(f"{API}/constraints", json={"text": RULE}).raise_for_status()
        rep, errors, secs = run(q)
        problems = errors + ([] if rep is None else common_checks(rep) + specific(rep)) + (["no report"] if rep is None else [])
        how = "saved" if rep and rep.get("from_saved") else "live "
        removed = (rep or {}).get("number_check", {}).get("sentences_removed", 0)
        print(f"  {'PASS' if not problems else 'FAIL'}  {label:<26} {secs:5.1f}s {how}"
              f"{f'  ({removed} AI sentence(s) removed)' if removed else ''}"
              + "".join(f"\n        - {p}" for p in problems))
        ok &= not problems
    clear_rules()
    return ok


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=1)
    ap.add_argument("--start", type=int, default=1, help="number of the first rehearsal (picks the free-form question)")
    a = ap.parse_args()
    results = [rehearse(i) for i in range(a.start, a.start + a.runs)]
    print("\nALL PASSED" if all(results) else "\nSOME CHECKS FAILED")
