"""Parser agent: plain-English question -> Shock (the calculator's knobs).

The AI only fills a form with what the question says. Python then:
- converts relative FX moves into a rate (the AI does no arithmetic)
- drops any lever the question gives no evidence for
- validates the result against the Shock schema
"""
import re

from pydantic import ValidationError

from app.engine.models import Company, Shock
from app.llm import chat

LEVERS = {
    "usd_egp_rate": "new USD/EGP exchange rate (EGP per 1 USD) when the question gives the number, e.g. 70",
    "usd_egp_change_pct": "the dollar rises by X percent against the pound (X only, do not compute the rate)",
    "egp_devaluation_pct": "the Egyptian pound loses / is devalued by X percent (X only, do not compute the rate)",
    "egp_rate_change_bps": "change in Egypt's central bank interest rate in basis points (100 = 1 percentage point)",
    "usd_rate_change_bps": "change in the US dollar base rate (SOFR) in basis points",
    "volume_change_pct": "change in units sold / demand / sales volume, percent, e.g. -20",
    "price_change_pct": "change in OUR selling prices, percent",
    "input_cost_change_pct": "change in raw material prices in their own currency, percent",
    "wage_change_pct": "change in salaries, percent",
    "dso_change_days": "customers pay this many days later (positive) or earlier (negative)",
}

SCHEMA = {
    "type": "object",
    "properties": {
        **{k: {"type": ["number", "null"]} for k in LEVERS},
        "assumptions": {"type": "array", "items": {"type": "string"}},
        "unsupported": {"type": "array", "items": {"type": "string"}},
    },
    "required": [*LEVERS, "assumptions", "unsupported"],
}


def _system(company: Company, live_fx: float) -> str:
    m = company.market
    levers = "\n".join(f"- {k}: {d}" for k, d in LEVERS.items())
    return f"""You translate a CFO's what-if question into numbers for a financial calculator.
Fill ONLY the fields the question changes; use null for everything else.

Fields:
{levers}

Current values (baseline):
- Budget USD/EGP rate: {m.usd_egp}  (today's live market rate: {live_fx:.2f})
- Egypt central bank rate: {m.egp_policy_rate_pct}%   - USD base rate (SOFR): {m.usd_base_rate_pct}%

Rules:
- Never calculate. Copy the numbers from the question into the matching field.
- "The dollar rises 20%" -> usd_egp_change_pct = 20. "The pound loses 25%" -> egp_devaluation_pct = 25.
- "Interest rates rise 2%" with no currency named -> egp_rate_change_bps = 200, and add an assumption saying it was applied to Egyptian rates.
- "Sales/revenue/demand drop X%" -> volume_change_pct = -X.
- "Inflation of X%" -> input_cost_change_pct = X and wage_change_pct = X, and say so in assumptions.
- Write every interpretation choice you made in "assumptions" (short sentences).
- If part of the question cannot be expressed with these fields, describe that part in "unsupported" instead of inventing numbers.

Examples:
Q: What happens if USD/EGP jumps from 50 to 70?
A: {{"usd_egp_rate": 70, ...all others null, "assumptions": [], "unsupported": []}}
Q: What if rates go up 3% and sales fall 10%?
A: {{"egp_rate_change_bps": 300, "volume_change_pct": -10, ...others null, "assumptions": ["Rate rise applied to Egyptian (EGP) rates"], "unsupported": []}}
Q: What if the Egyptian pound loses 20% of its value?
A: {{"egp_devaluation_pct": 20, ...all others null, "assumptions": [], "unsupported": []}}
Q: What if our main supplier goes bankrupt?
A: {{...all null, "assumptions": [], "unsupported": ["Supplier bankruptcy cannot be modelled with the available levers"]}}"""


def describe_shock(shock: Shock, company: Company) -> list[str]:
    """Python-generated, human-readable list of what the calculator will change."""
    m, out = company.market, []
    if shock.usd_egp_rate:
        out.append(f"USD/EGP {m.usd_egp:g} -> {shock.usd_egp_rate:g} (dollar {(shock.usd_egp_rate / m.usd_egp - 1) * 100:+.1f}%)")
    if shock.egp_rate_change_bps:
        out.append(f"Egypt central bank rate {m.egp_policy_rate_pct:g}% -> {m.egp_policy_rate_pct + shock.egp_rate_change_bps / 100:g}%")
    if shock.usd_rate_change_bps:
        out.append(f"USD base rate {m.usd_base_rate_pct:g}% -> {m.usd_base_rate_pct + shock.usd_rate_change_bps / 100:g}%")
    labels = {"volume_change_pct": "Units sold", "price_change_pct": "Our selling prices",
              "input_cost_change_pct": "Raw material prices", "wage_change_pct": "Salaries"}
    for key, label in labels.items():
        v = getattr(shock, key)
        if v:
            out.append(f"{label} {v:+g}%")
    if shock.dso_change_days:
        out.append(f"Customers pay {shock.dso_change_days:+g} days {'later' if shock.dso_change_days > 0 else 'earlier'}")
    return out


# A lever is kept only if the question contains a word that could have produced it.
EVIDENCE = {
    "fx": r"usd|dollar|egp|pound|fx|exchange|devalu|currency|\$",
    "egp_rate_change_bps": r"interest|rate|cbe|central bank|bps|basis point|monetary|tighten",
    "usd_rate_change_bps": r"sofr|fed|us rate|usd rate|dollar rate|interest|basis point|bps",
    "volume_change_pct": r"sales|demand|volume|units|revenue|customer|market share|orders|sell",
    "price_change_pct": r"price|pricing|charge",
    "input_cost_change_pct": r"material|input|inflation|cost|commodit|resin|supplier|polymer",
    "wage_change_pct": r"wage|salar|pay rise|payroll|inflation|staff|labou?r",
    "dso_change_days": r"pay|days|late|collect|receivable|credit term",
}


def _evidence_filter(question: str, fields: dict) -> tuple[dict, list[str]]:
    q, notes = question.lower(), []
    for key in list(fields):
        if fields[key] is None:
            continue
        group = "fx" if key in ("usd_egp_rate", "usd_egp_change_pct", "egp_devaluation_pct") else key
        if not re.search(EVIDENCE[group], q):
            notes.append(f"Ignored '{key}' = {fields[key]}: the question does not mention it")
            fields[key] = None
    return fields, notes


POUND_WEAKENS = r"(pound|egp)\W+(\w+\W+){0,3}(lose|loses|losing|weaken|devalu|drop|fall|falls|depreciat|slump|crash)|devaluation"


def _to_shock_fields(fields: dict, company: Company, question: str) -> tuple[dict, list[str]]:
    """Python does the FX arithmetic the AI is not allowed to do."""
    base, notes = company.market.usd_egp, []
    change, deval = fields.pop("usd_egp_change_pct"), fields.pop("egp_devaluation_pct")
    # Direction check: if the question says the pound weakens, the dollar can only go up.
    if re.search(POUND_WEAKENS, question.lower()):
        if change is not None and change < 0:
            deval = abs(deval) if deval is not None else abs(change)
            change = None
            notes.append("Direction check: the pound weakening means USD/EGP rises")
        if deval is not None:
            deval = abs(deval)
    if fields["usd_egp_rate"] is None and deval is not None:
        fields["usd_egp_rate"] = round(base / (1 - deval / 100), 2)
        notes.append(f"Pound -{deval:g}% -> USD/EGP {base:g} / {1 - deval / 100:g} = {fields['usd_egp_rate']:g}")
    elif fields["usd_egp_rate"] is None and change is not None:
        fields["usd_egp_rate"] = round(base * (1 + change / 100), 2)
        notes.append(f"Dollar {change:+g}% -> USD/EGP {base:g} x {1 + change / 100:g} = {fields['usd_egp_rate']:g}")
    return fields, notes


def parse_question(question: str, company: Company, live_fx: float) -> dict:
    system = _system(company, live_fx)
    prompt = f"Q: {question}\nA:"
    error = None
    for _ in range(2):   # one retry, telling the model what was wrong
        raw = chat(system, prompt if not error else f"{prompt}\n(Your previous answer was invalid: {error}. Fix it.)",
                   schema=SCHEMA)
        fields, ignored = _evidence_filter(question, {k: raw.get(k) for k in LEVERS})
        try:
            if fields["usd_egp_rate"] is not None and fields["usd_egp_rate"] < 10:
                raise ValueError("usd_egp_rate must be the full exchange rate (EGP per USD), not a percentage")
            fields, conversions = _to_shock_fields(fields, company, question)
            shock = Shock(**fields)
        except (ValidationError, ValueError) as e:
            error = str(e).splitlines()[0]
            continue
        return {
            "shock": shock,
            "understood": describe_shock(shock, company),
            "assumptions": [a for a in raw.get("assumptions", []) if a] + conversions,
            "ignored": ignored,
            "unsupported": [u for u in raw.get("unsupported", []) if u],
        }
    raise ValueError(f"Could not understand the question: {error}")
