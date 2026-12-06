"""The pipeline as a LangGraph graph: agents -> calculation -> agents.

    parse --+--> internal_context --+--> simulate --> risk_review --> synthesis --> mitigation_check
            +--> external_context --+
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
from app.agents.synthesis import synthesize
from app.engine.models import load_company, load_terms
from app.engine.simulate import compare, simulate

STEP_LABELS = {
    "parse": "Understanding the question",
    "internal_context": "Reading contract terms",
    "external_context": "Checking the market",
    "simulate": "Calculating the impact",
    "risk_review": "Finding contract risks",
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
    return {"external": external_context(state["market"], state["company"], state["parsed"]["shock"])}


def calc(state: State) -> dict:
    company, terms = state["company"], state["terms"]
    shock, note = apply_demand(state["parsed"]["shock"], _elasticity(state))
    credit = _credit(state.get("constraints", []))
    base = simulate(company, terms, extra_credit_line=credit)
    shocked = simulate(company, terms, shock, extra_credit_line=credit)
    return {"shock_applied": shock, "demand_note": note, "baseline": base, "shocked": shocked,
            "comparison": compare(base, shocked)}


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
    return {"synthesis": synthesize(state["parsed"]["understood"], assumptions, state["comparison"], state["shocked"],
                                    state["risk"]["red_flags"], state["external"]["notes"],
                                    state.get("constraints", []), state["terms"])}


def mitig(state: State) -> dict:
    return {"mitigations": check_mitigations(
        state["synthesis"]["mitigations"], state["shock_applied"], state["company"], state["terms"],
        state.get("constraints", []), _elasticity(state), _credit(state.get("constraints", [])))}


def build_graph():
    g = StateGraph(State)
    for name, fn in [("parse", parse), ("internal_context", internal), ("external_context", external),
                     ("simulate", calc), ("risk_review", risk), ("synthesis", synth), ("mitigation_check", mitig)]:
        g.add_node(name, _timed(name, fn))
    g.add_edge(START, "parse")
    g.add_edge("parse", "internal_context")
    g.add_edge("parse", "external_context")
    g.add_edge(["internal_context", "external_context"], "simulate")     # waits for both
    g.add_edge("simulate", "risk_review")
    g.add_edge("risk_review", "synthesis")
    g.add_edge("synthesis", "mitigation_check")
    g.add_edge("mitigation_check", END)
    return g.compile()


GRAPH = build_graph()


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
                state[k] = {**state.get(k, {}), **v} if k == "timings" else v
            yield {"type": "step", "step": node, "label": STEP_LABELS.get(node, node),
                   "seconds": delta.get("timings", {}).get(node)}
    report = to_report(state)
    report["total_seconds"] = round(time.time() - t0, 1)
    yield {"type": "report", "report": report}


def run(question: str, constraints: list[dict] | None = None, overrides: dict | None = None) -> dict:
    report = None
    for event in run_stream(question, constraints, overrides):
        if event["type"] == "report":
            report = event["report"]
    return report
