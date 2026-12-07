"""The pipeline as a LangGraph graph: agents -> calculation -> team of specialist agents.

    parse --+--> internal_context --+--> simulate --> route --+--> workforce_agent  --+--> synthesis --> mitigation_check
            +--> external_context --+     (+ break-even)      +--> commercial_agent --+
                 (Market agent)                               +--> treasury_agent   --+
                                                              +--> risk_review      --+  (Contracts agent)
"""
import operator
import time
from typing import Annotated, Any, Iterator, TypedDict

from langgraph.graph import END, START, StateGraph

from app.agents.context import build_assumptions, external_context, internal_context
from app.agents.market import get_market
from app.agents.mitigation import apply_demand, check_mitigations
from app.agents.parser import parse_question
from app.agents.risk import review
from app.agents.specialists import TEAM, commercial_agent, route, treasury_agent, workforce_agent
from app.agents.synthesis import synthesize
from app.engine.breakeven import find_breakevens
from app.engine.models import Shock, load_company, load_terms
from app.engine.simulate import compare, simulate

STEP_LABELS = {
    "parse": "Understanding the question",
    "internal_context": "Reading contract terms",
    "external_context": "Market agent: checking the market",
    "simulate": "Calculating the impact (month by month)",
    "route": "Choosing the specialists",
    "workforce_agent": "Workforce agent",
    "commercial_agent": "Customers & suppliers agent",
    "treasury_agent": "Treasury agent",
    "risk_review": "Contracts agent: finding contract risks",
    "synthesis": "Writing the executive brief",
    "mitigation_check": "Re-testing each option",
}


class State(TypedDict, total=False):
    question: str
    constraints: list[dict]
    overrides: dict
    company: Any
    terms: Any
    market: dict
    parsed: dict
    internal: list[dict]
    external: dict
    assumptions: list[dict]
    shock_applied: Any
    demand_note: str | None
    baseline: Any
    shocked: Any
    comparison: list[dict]
    risk: dict
    breakevens: list[dict]
    routing: dict
    findings: Annotated[dict, operator.or_]     # specialists run in parallel; their results are merged
    synthesis: dict
    mitigations: list[dict]
    timings: Annotated[dict, operator.or_]       # parallel nodes both write here; dicts are merged


def _timed(name, fn):
    def node(state: State) -> dict:
        t = time.time()
        update = fn(state)
        update["timings"] = {name: round(time.time() - t, 2)}
        return update
    return node


def _elasticity(state: State) -> float:
    return next(a["value"] for a in state["assumptions"] if a["id"] == "price_elasticity")


def _credit(constraints: list[dict]) -> float:
    return sum(float(c.get("value") or 0) for c in constraints if c.get("type") == "extra_credit_line_egp")


def parse(state: State) -> dict:
    company, terms, market = load_company(), load_terms(), get_market()
    parsed = parse_question(state["question"], company, market["fx"]["usd_egp"])
    return {"company": company, "terms": terms, "market": market, "parsed": parsed,
            "assumptions": build_assumptions(market, company, state.get("overrides", {}))}


def internal(state: State) -> dict:
    return {"internal": internal_context(state["parsed"]["shock"], state["company"], state["terms"])}


def external(state: State) -> dict:
    return {"external": external_context(state["market"], state["company"], state["parsed"]["shock"],
                                         state["parsed"]["understood"])}


def calc(state: State) -> dict:
    company, terms = state["company"], state["terms"]
    shock, note = apply_demand(state["parsed"]["shock"], _elasticity(state))
    credit = _credit(state.get("constraints", []))
    base = simulate(company, terms, Shock(chain_effects=True), extra_credit_line=credit)
    shocked = simulate(company, terms, shock, extra_credit_line=credit)
    return {"shock_applied": shock, "demand_note": note, "baseline": base, "shocked": shocked,
            "comparison": compare(base, shocked),
            "breakevens": find_breakevens(company, terms, shock, credit)}


def router(state: State) -> dict:
    return {"routing": route(state["shock_applied"], state["shocked"], state["question"])}


def _specialist(name, fn):
    def node(state: State) -> dict:
        r = state["routing"][name]
        out = fn(state) if r["selected"] else {"ran": False, "findings": [], "dropped": 0}
        return {"findings": {name: {**out, "agent": TEAM[name], "reason": r["reason"]}}}
    return node


workforce = _specialist("workforce", lambda s: workforce_agent(s["company"], s["baseline"], s["shocked"]))
commercial = _specialist("commercial", lambda s: commercial_agent(s["company"], s["shock_applied"], s["baseline"], s["shocked"]))
treasury = _specialist("treasury", lambda s: treasury_agent(s["company"], s["baseline"], s["shocked"], s["breakevens"]))


def risk(state: State) -> dict:
    return {"risk": review(state["shock_applied"], state["parsed"]["understood"], state["baseline"],
                           state["shocked"], state["terms"], state["question"])}


def synth(state: State) -> dict:
    p = state["parsed"]
    assumptions = p["assumptions"] + ([state["demand_note"]] if state.get("demand_note") else [])
    if p.get("estimates"):
        assumptions = [f"AI ESTIMATE (the question gave no numbers for: {'; '.join(p['estimated_for'])}): {e}"
                       for e in p["estimates"]] + assumptions
    if p.get("unsupported"):
        assumptions.append(f"NOT CALCULATED: {'; '.join(p['unsupported'])}")
    assumptions += [f"Knock-on effect (calculated): {c}" for c in _chain_lines(state)]
    findings = [f"[{f['agent']}] {x['title']}: {x['detail']}" for f in state.get("findings", {}).values()
                for x in f.get("findings", [])]
    return {"synthesis": synthesize(state["parsed"]["understood"], assumptions, state["comparison"], state["shocked"],
                                    state["risk"]["red_flags"], state["external"]["notes"],
                                    state.get("constraints", []), state["terms"], findings)}


def mitig(state: State) -> dict:
    return {"mitigations": check_mitigations(
        state["synthesis"]["mitigations"], state["shock_applied"], state["company"], state["terms"],
        state.get("constraints", []), _elasticity(state), _credit(state.get("constraints", [])))}


def build_graph():
    g = StateGraph(State)
    team = ["workforce_agent", "commercial_agent", "treasury_agent", "risk_review"]
    for name, fn in [("parse", parse), ("internal_context", internal), ("external_context", external),
                     ("simulate", calc), ("route", router), ("workforce_agent", workforce),
                     ("commercial_agent", commercial), ("treasury_agent", treasury), ("risk_review", risk),
                     ("synthesis", synth), ("mitigation_check", mitig)]:
        g.add_node(name, _timed(name, fn))
    g.add_edge(START, "parse")
    g.add_edge("parse", "internal_context")
    g.add_edge("parse", "external_context")
    g.add_edge(["internal_context", "external_context"], "simulate")     # waits for both
    g.add_edge("simulate", "route")
    for name in team:
        g.add_edge("route", name)
    g.add_edge(team, "synthesis")                                        # waits for the whole team
    g.add_edge("synthesis", "mitigation_check")
    g.add_edge("mitigation_check", END)
    return g.compile()


GRAPH = build_graph()


def _chain_lines(s: State) -> list[str]:
    d = s["shocked"].drivers
    c = d.chain if d else {}
    if not c:
        return []
    out = [f"Dollar {c['dollar_move_pct']:+.1f}% -> inflation {c['inflation_before']:g}% -> {c['inflation_after']:g}% "
           f"(company history: +{c['pass_through']:g} points per 1% dollar rise)"]
    if "raise_new_pct" in c:
        out.append(f"Union raise {c['raise_planned_pct']:g}% planned -> {c['raise_new_pct']:g}% from month "
                   f"{c['raise_from_month']} (Collective Labour Agreement, article 4) -> salaries x {c['wage_factor']:g}")
    if "local_materials_factor" in c:
        out.append(f"Local material prices +{(c['local_materials_factor'] - 1) * 100:.2f}% (inflation passes into local prices)")
    return out


def _confidence(s: State) -> dict:
    p, sh = s["parsed"], s["shock_applied"]
    data_inputs = len(sh.lost_customers) + len(sh.failed_suppliers) + len(sh.staff_changes) + (1 if _chain_lines(s) else 0)
    estimates = len(p.get("estimates", []))
    if not p["understood"]:
        level = "low"
    elif estimates:
        level = "medium"
    else:
        level = "high"
    reasons = []
    if p["understood"]:
        reasons.append(f"{len(p['understood']) - estimates} change(s) from your question or the company's own data")
    if data_inputs:
        reasons.append(f"{data_inputs} input(s) taken from company records (customers, suppliers, staff, history)")
    if estimates:
        reasons.append(f"{estimates} AI estimate(s): the question gave no numbers for part of it")
    if p.get("unsupported"):
        reasons.append("part of the question could not be calculated")
    reasons.append("every number comes from the calculator; every finding was checked")
    return {"level": level, "reasons": reasons}


def to_report(s: State) -> dict:
    """JSON-friendly final report for the dashboard."""
    p = s["parsed"]
    return {
        "question": s["question"],
        "understood": p["understood"],
        "parser_assumptions": p["assumptions"] + ([s["demand_note"]] if s.get("demand_note") else []),
        "ignored": p["ignored"],
        "unsupported": p["unsupported"],
        "estimates": p.get("estimates", []),
        "estimated_for": p.get("estimated_for", []),
        "shock": s["shock_applied"].model_dump(exclude_none=True),
        "assumptions": s["assumptions"],
        "contract_context": s["internal"],
        "market": s["external"],
        "comparison": s["comparison"],
        "covenants": s["shocked"].covenants,
        "step_up_triggered": s["shocked"].step_up_triggered,
        "trace": s["shocked"].to_dict()["trace"],
        "chain": _chain_lines(s),
        "monthly": {"baseline": s["baseline"].monthly, "scenario": s["shocked"].monthly,
                    "minimum_cash": next((c["threshold"] for c in s["shocked"].covenants if c["metric"] == "cash_low"), None)},
        "breakevens": s.get("breakevens", []),
        "routing": s.get("routing", {}),
        "team": s.get("findings", {}),
        "confidence": _confidence(s),
        "red_flags": s["risk"]["red_flags"],
        "risk_checks": s["risk"]["checks"],
        "headline": s["synthesis"].get("headline", ""),
        "brief": s["synthesis"].get("brief", ""),
        "number_check": s["synthesis"].get("number_check"),
        "mitigations": s["mitigations"],
        "constraints": s.get("constraints", []),
        "timings": s.get("timings", {}),
    }


def run_stream(question: str, constraints: list[dict] | None = None, overrides: dict | None = None) -> Iterator[dict]:
    """Yields progress events per finished step, then {"type": "report", ...}."""
    state: State = {"question": question, "constraints": constraints or [], "overrides": overrides or {}, "timings": {}}
    t0 = time.time()
    for update in GRAPH.stream(state, stream_mode="updates"):
        for node, delta in update.items():
            for k, v in delta.items():
                state[k] = {**state.get(k, {}), **v} if k in ("timings", "findings") else v
            ran = [f.get("ran", True) for f in delta.get("findings", {}).values()]
            yield {"type": "step", "step": node, "label": STEP_LABELS.get(node, node),
                   "seconds": delta.get("timings", {}).get(node), "skipped": bool(ran) and not ran[0]}
    report = to_report(state)
    report["total_seconds"] = round(time.time() - t0, 1)
    yield {"type": "report", "report": report}


def run(question: str, constraints: list[dict] | None = None, overrides: dict | None = None) -> dict:
    report = None
    for event in run_stream(question, constraints, overrides):
        if event["type"] == "report":
            report = event["report"]
    return report
