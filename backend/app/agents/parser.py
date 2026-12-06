"""Parser agent: plain-English question -> Shock (the calculator's knobs).

The AI only fills a form with what the question says. Python then:
- converts relative FX moves into a rate (the AI does no arithmetic)
- drops any lever the question gives no evidence for
- validates the result against the Shock schema
"""
import re

from pydantic import ValidationError

from app.engine import items as books
from app.engine.entities import find_customer, find_departments, find_supplier
from app.engine.models import Company, ItemChange, Shock, StaffChange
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

ITEM_KEYS = list(books.ITEMS)
ESTIMATE_KNOBS = ["usd_egp_change_pct", "egp_rate_change_bps", "volume_change_pct", "price_change_pct",
                  "input_cost_change_pct", "wage_change_pct", "dso_change_days", *ITEM_KEYS]
# Largest move an AI estimate may make (the question gave no number, so stay moderate).
ESTIMATE_CAP = {"egp_rate_change_bps": 500, "dso_change_days": 60}
ESTIMATE_CAP_PCT = 50

SCHEMA = {
    "type": "object",
    "properties": {
        **{k: {"type": ["number", "null"]} for k in LEVERS},
        "changes": {"type": "array", "items": {
            "type": "object",
            "properties": {"item": {"type": "string", "enum": ITEM_KEYS},
                           "mode": {"type": "string", "enum": ["pct", "add", "set"]},
                           "value": {"type": "number"}},
            "required": ["item", "mode", "value"]}},
        "lost_customers": {"type": "array", "items": {"type": "string"}},
        "failed_suppliers": {"type": "array", "items": {"type": "string"}},
        "staff_changes": {"type": "array", "items": {
            "type": "object",
            "properties": {"department": {"type": "string"},
                           "mode": {"type": "string", "enum": ["pct", "people"]},
                           "value": {"type": "number"}},
            "required": ["department", "mode", "value"]}},
        "assumptions": {"type": "array", "items": {"type": "string"}},
        "unsupported": {"type": "array", "items": {"type": "string"}},
    },
    "required": [*LEVERS, "changes", "lost_customers", "failed_suppliers", "staff_changes", "assumptions", "unsupported"],
}

ESTIMATE_SCHEMA = {
    "type": "object",
    "properties": {"estimates": {"type": "array", "items": {
        "type": "object",
        "properties": {"knob": {"type": "string", "enum": ESTIMATE_KNOBS},
                       "value": {"type": "number"},
                       "reason": {"type": "string"}},
        "required": ["knob", "value", "reason"]}}},
    "required": ["estimates"],
}


def _system(company: Company, live_fx: float) -> str:
    m = company.market
    levers = "\n".join(f"- {k}: {d}" for k, d in LEVERS.items())
    item_list = "\n".join(f"- {k}: {it['label']} (today {books.size(company, k):,.4g} {it['unit']})"
                          for k, it in books.ITEMS.items())
    customers = ", ".join(f"{c.name} ({c.share_pct:g}% of sales)" for c in company.customers[:8] if not c.is_group)
    suppliers = ", ".join(f"{x.name} ({x.material})" for x in (company.suppliers.suppliers if company.suppliers else [])
                          if not x.is_group)
    departments = ", ".join(f"{d.id} ({d.name}, {d.headcount} people)"
                            for d in (company.workforce.departments if company.workforce else []))
    return f"""You translate a CFO's what-if question into numbers for a financial calculator.
Fill ONLY the fields the question changes; use null for everything else.

Main fields:
{levers}

"changes": any OTHER number in the company's books, as a list of {{item, mode, value}}.
mode "pct" = change by value percent, "add" = change by value (in the item's unit), "set" = new value.
Items:
{item_list}

Company entities (use these for events about specific customers, suppliers or staff):
- "lost_customers": names of customers the company loses. Top customers: {customers}. "biggest customer" -> ["biggest"].
- "failed_suppliers": names of suppliers that fail or stop delivering. Suppliers: {suppliers}. "main supplier" -> ["main"].
- "staff_changes": list of {{department, mode, value}}. Departments: {departments}, or "all".
  mode "pct" = change headcount by value percent (negative = cut), "people" = change by value people (negative = cut).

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
- "Debt / borrowing increases X%" -> changes [{{"item": "total_debt", "mode": "pct", "value": X}}].
- "We borrow 200 million more" -> changes [{{"item": "total_debt", "mode": "add", "value": 200}}]. Amounts are in millions.
- "Doubles" = pct 100, "halves" = pct -50, "triples" = pct 200, "goes to zero" = set 0.
- Never invent numbers. If part of the question gives no number (an event like "our supplier goes bankrupt"), describe that part in "unsupported".

Examples:
Q: What happens if USD/EGP jumps from 50 to 70?
A: {{"usd_egp_rate": 70, ...all others null, "changes": [], "assumptions": [], "unsupported": []}}
Q: What if rates go up 3% and sales fall 10%?
A: {{"egp_rate_change_bps": 300, "volume_change_pct": -10, ...others null, "changes": [], "assumptions": ["Rate rise applied to Egyptian (EGP) rates"], "unsupported": []}}
Q: What if the Egyptian pound loses 20% of its value?
A: {{"egp_devaluation_pct": 20, ...all others null, "changes": [], "assumptions": [], "unsupported": []}}
Q: What if the company's debt increased by 150% and cash fell to 40 million?
A: {{...all main fields null, "changes": [{{"item": "total_debt", "mode": "pct", "value": 150}}, {{"item": "cash", "mode": "set", "value": 40}}], "assumptions": [], "unsupported": []}}
Q: What if electricity prices double?
A: {{...all main fields null, "changes": [{{"item": "factory_overheads", "mode": "pct", "value": 100}}], "assumptions": ["Electricity treated as part of factory overheads; the whole overhead line was doubled"], "unsupported": []}}
Q: What if the corporate tax rate goes up to 30% and the bank adds 1% to our loan margin?
A: {{...all main fields null, "changes": [{{"item": "tax_rate", "mode": "set", "value": 30}}, {{"item": "egp_loan_margin", "mode": "add", "value": 1}}], "assumptions": ["Margin increase applied to the EGP loan"], "unsupported": []}}
Q: What if capex rises by 50 million and the credit line limit is cut by 20%?
A: {{...all main fields null, "changes": [{{"item": "capex", "mode": "add", "value": 50}}, {{"item": "credit_limit", "mode": "pct", "value": -20}}], "assumptions": [], "unsupported": []}}
Q: What if our main supplier goes bankrupt?
A: {{...all main fields null, "changes": [], "failed_suppliers": ["main"], "assumptions": [], "unsupported": []}}
Q: What if we lose our biggest customer and the dollar rises 10%?
A: {{"usd_egp_change_pct": 10, ...others null, "changes": [], "lost_customers": ["biggest"], "assumptions": [], "unsupported": []}}
Q: What if we lay off 10% of production staff and 8 people in admin?
A: {{...all main fields null, "changes": [], "staff_changes": [{{"department": "production", "mode": "pct", "value": -10}}, {{"department": "admin", "mode": "people", "value": -8}}], "assumptions": [], "unsupported": []}}
Q: What if a cyberattack shuts down our IT systems?
A: {{...all main fields null, "changes": [], "lost_customers": [], "failed_suppliers": [], "staff_changes": [], "assumptions": [], "unsupported": ["Cyberattack on IT systems (no numbers given)"]}}"""


PCT_LABELS = {"volume_change_pct": "Units sold", "price_change_pct": "Our selling prices",
              "input_cost_change_pct": "Raw material prices", "wage_change_pct": "Salaries"}
KNOB_LABELS = {**PCT_LABELS, "usd_egp_change_pct": "Dollar vs pound", "egp_rate_change_bps": "Egypt interest rate",
               "dso_change_days": "Days customers take to pay"}


def describe_shock(shock: Shock, company: Company) -> list[str]:
    """Python-generated, human-readable list of what the calculator will change."""
    m, out = company.market, []
    if shock.usd_egp_rate:
        out.append(f"USD/EGP {m.usd_egp:g} -> {shock.usd_egp_rate:g} (dollar {(shock.usd_egp_rate / m.usd_egp - 1) * 100:+.1f}%)")
    if shock.egp_rate_change_bps:
        out.append(f"Egypt central bank rate {m.egp_policy_rate_pct:g}% -> {m.egp_policy_rate_pct + shock.egp_rate_change_bps / 100:g}%")
    if shock.usd_rate_change_bps:
        out.append(f"USD base rate {m.usd_base_rate_pct:g}% -> {m.usd_base_rate_pct + shock.usd_rate_change_bps / 100:g}%")
    for key, label in PCT_LABELS.items():
        v = getattr(shock, key)
        if v:
            out.append(f"{label} {v:+g}%")
    if shock.dso_change_days:
        out.append(f"Customers pay {shock.dso_change_days:+g} days {'later' if shock.dso_change_days > 0 else 'earlier'}")
    for name in shock.lost_customers:
        c = find_customer(company, name)
        out.append(f"Customer lost: {c.name} ({c.share_pct:g}% of sales, pays in {c.pay_days:g} days)")
    for name in shock.failed_suppliers:
        x = find_supplier(company, name)
        out.append(f"Supplier fails: {x.name} ({x.material}, {x.share_pct:g}% of {x.group} materials) "
                   f"-> backup {x.backup.name}, {x.backup.price_premium_pct:g}% dearer, ready in {x.backup.ramp_up_weeks:g} weeks")
    for ch in shock.staff_changes:
        deps = find_departments(company, ch.department)
        heads = sum(d.headcount for d in deps)
        name = deps[0].name if len(deps) == 1 else "All departments"
        out.append(f"Staff: {name} {ch.pct:+.3g}% ({round(heads * ch.pct / 100):+d} people)")
    return out + books.describe(company, shock.changes)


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


def _number_filter(question: str, fields: dict, company: Company) -> tuple[dict, list[str]]:
    """A main lever is kept only if its number is in the question (or is a basis-point / word form of it)."""
    notes, m = [], company.market
    base = {"egp_rate_change_bps": m.egp_policy_rate_pct, "usd_rate_change_bps": m.usd_base_rate_pct}
    for key in list(fields):
        v = fields[key]
        if v is None:
            continue
        if key in ("usd_egp_change_pct", "egp_devaluation_pct") and fields.get("usd_egp_rate") is not None:
            fields[key] = None                      # the rate itself was given; helper fields are not needed
            continue
        ok = (_number_ok("pct", v, question) or _number_ok("pct", v / 100, question)      # 2% -> 200 bps
              or (key in base and _number_ok("pct", base[key] + v / 100, question))     # "rates rise to 25%"
              or (key in ("usd_egp_change_pct", "egp_devaluation_pct") and _number_ok("pct", -v, question)))
        if not ok:
            notes.append(f"Ignored '{KNOB_LABELS.get(key, key)}' = {v:g}: that number is not in the question")
            fields[key] = None
    return fields, notes


# ---------- Generic changes: Python checks every one ----------

WORD_VALUES = [  # words that stand for a number
    (r"\bdoubl", ("pct", 100)), (r"\btripl", ("pct", 200)), (r"\bhalf|\bhalve", ("pct", -50)),
    (r"zero|wiped out|disappear|lose all|loses all|nothing left|run out", ("set", 0)),
    (r"zero|wiped out|disappear|lose all|loses all|nothing left|run out", ("pct", -100)),
]


def _question_numbers(question: str) -> set[float]:
    q, out = question.lower(), set()
    for m in re.finditer(r"\d[\d,]*\.?\d*", q):
        n = float(m.group().replace(",", "").rstrip("."))
        out.add(n)
        after = q[m.end():m.end() + 9]
        if re.match(r"\s*(bn|billion|b\b)", after):
            out.add(n * 1000)                    # amounts are in millions
        if n >= 100_000:
            out.add(n / 1_000_000)               # "20,000,000" -> 20 (millions)
    return out


def _number_ok(mode: str, value: float, question: str) -> bool:
    if any(abs(abs(value) - n) <= max(0.01, 0.005 * n) for n in _question_numbers(question)):
        return True
    q = question.lower()
    return any(re.search(rx, q) and m == mode and v == value for rx, (m, v) in WORD_VALUES)


def _check_changes(raw: list, question: str, company: Company) -> tuple[list[ItemChange], list[str]]:
    q, kept, notes = question.lower(), [], []
    for ch in raw or []:
        key, mode, value = ch.get("item"), ch.get("mode"), ch.get("value")
        if key not in books.ITEMS or mode not in ("pct", "add", "set") or value is None:
            continue
        label = books.ITEMS[key]["label"]
        if not re.search(books.ITEMS[key]["words"], q):
            notes.append(f"Ignored '{label}' {mode} {value:g}: the question does not mention it")
            continue
        if not _number_ok(mode, value, question):
            notes.append(f"Ignored '{label}' {mode} {value:g}: that number is not in the question")
            continue
        if any(k.item == key for k in kept):
            continue
        pct = books.as_pct(company, key, mode, value)
        if pct < -100:
            notes.append(f"'{label}' cannot go below zero; set to 0")
            mode, value = "set", 0.0
        kept.append(ItemChange(item=key, mode=mode, value=value))
    return kept, notes


ESTIMATE_SYSTEM = """A CFO asked a what-if question about an event, but gave no numbers for (part of) it.
Translate the event into 1 to 3 moderate, realistic changes to the calculator knobs below, each with a
one-sentence reason a non-finance person understands. Typical moves are 5 to 30 percent.
Units: percent for every knob, except egp_rate_change_bps (basis points, 100 = 1%) and dso_change_days (days).
Knobs:
{knobs}
Do not use knobs that are already changed: {already}.
Signs: positive = goes up (more expensive, more days, higher rate), negative = goes down.
If the event has nothing to do with this business (e.g. "it rains tomorrow"), return an empty list."""


def _estimate(question: str, parts: list[str], company: Company, already: list[str]) -> list[dict]:
    knobs = "\n".join([f"- {k}: {LEVERS.get(k, '')}" for k in ESTIMATE_KNOBS if k in LEVERS] +
                      [f"- {k}: {it['label']} (today {books.size(company, k):,.4g} {it['unit']}), percent change"
                       for k, it in books.ITEMS.items()])
    system = ESTIMATE_SYSTEM.format(knobs=knobs, already=", ".join(already) or "none")
    try:
        return chat(system, f"Question: {question}\nEvent(s) without numbers: {'; '.join(parts)}",
                    schema=ESTIMATE_SCHEMA).get("estimates", [])
    except Exception:
        return []


CUSTOMER_WORDS = r"customer|client|distributor|buyer|account|retailer|stops? buying|stops? ordering|leaves us"
SUPPLIER_WORDS = r"supplier|vendor|source|deliver|resin|polymer|carton|additive|raw material"
STAFF_WORDS = r"staff|employee|worker|headcount|lay ?off|fire|firing|redundan|job|people|workforce|hire|hiring|recruit|team|department"
CUT_WORDS = r"cut|lay ?off|fire|firing|reduc|redundan|let go|dismiss|lose|shed"


def _named(entity_name: str, q: str) -> bool:
    """True if a distinctive word of the entity's name appears in the question."""
    words = {w for w in re.findall(r"[a-z]+", entity_name.lower()) if len(w) >= 4} - {"trading", "company", "group"}
    return any(re.search(rf"\b{w}\b", q) for w in words)


def _covered(part: str, entities: dict) -> bool:
    """An 'unsupported' part that the company's own data already answers needs no AI estimate."""
    p = part.lower()
    return bool((entities["failed_suppliers"] and (re.search(SUPPLIER_WORDS, p) or
                                                   any(_named(n, p) for n in entities["failed_suppliers"])))
                or (entities["lost_customers"] and (re.search(CUSTOMER_WORDS, p) or
                                                    any(_named(n, p) for n in entities["lost_customers"])))
                or (entities["staff_changes"] and re.search(STAFF_WORDS, p)))


def _check_entities(raw: dict, question: str, company: Company) -> tuple[dict, list[str]]:
    """Customers, suppliers and departments must exist in the company's books and be named in the question."""
    q, notes = question.lower(), []
    out = {"lost_customers": [], "failed_suppliers": [], "staff_changes": []}
    for name in raw.get("lost_customers") or []:
        c = find_customer(company, name)
        c = c if c and (re.search(CUSTOMER_WORDS, q) or _named(c.name, q)) else None
        if c and c.name not in out["lost_customers"]:
            out["lost_customers"].append(c.name)
        elif not c:
            notes.append(f"Ignored lost customer '{name}': not found in the customer book or not in the question")
    for name in raw.get("failed_suppliers") or []:
        x = find_supplier(company, name)
        x = x if x and (re.search(SUPPLIER_WORDS, q) or _named(x.name, q)) else None
        if x and x.name not in out["failed_suppliers"]:
            out["failed_suppliers"].append(x.name)
        elif not x:
            notes.append(f"Ignored failed supplier '{name}': not found in the supplier book or not in the question")
    for ch in raw.get("staff_changes") or []:
        dept, mode, value = ch.get("department", "all"), ch.get("mode", "pct"), ch.get("value")
        deps = find_departments(company, dept)
        if value is None or not deps or not re.search(STAFF_WORDS, q):
            notes.append(f"Ignored staff change '{dept}': department not found or staff not mentioned")
            continue
        if not _number_ok("pct", value, question):
            notes.append(f"Ignored staff change {value:g} in {dept}: that number is not in the question")
            continue
        if re.search(CUT_WORDS, q) and value > 0 and not re.search(r"hire|hiring|recruit|add", q):
            value = -value                                   # "cut 10%" means a reduction
        if mode == "people":
            value = value / sum(d.headcount for d in deps) * 100
        value = max(-90.0, min(100.0, value))
        dep_id = deps[0].id if len(deps) == 1 else "all"
        out["staff_changes"].append(StaffChange(department=dep_id, pct=round(value, 3)))
    return out, notes


def _apply_estimates(raw: list, fields: dict, changes: list[ItemChange], company: Company) -> list[dict]:
    """Events with no numbers (e.g. 'supplier goes bankrupt'): the AI proposed moderate moves.
    Python caps their size, never overrides a number the question gave, and labels each one."""
    used = []
    for e in (raw or [])[:3]:
        knob, value, reason = e.get("knob"), e.get("value"), (e.get("reason") or "").strip()
        if knob not in ESTIMATE_KNOBS or not value:
            continue
        cap = ESTIMATE_CAP.get(knob, ESTIMATE_CAP_PCT)
        value = round(max(-cap, min(cap, value)), 2)
        # Sign check: the number must go the way the AI's own reason says.
        r = reason.lower()
        up = re.search(r"more expensive|higher|increase|rise|more days|longer|later|pay more|costlier", r)
        down = re.search(r"cheaper|lower|decrease|drop|fall|reduc|cut|fewer|less", r)
        if knob == "dso_change_days" and re.search(r"slow|delay", r):
            up, down = True, None
        if up and not down and value < 0 or down and not up and value > 0:
            value = -value
        if knob in books.ITEMS:
            if any(c.item == knob for c in changes):
                continue
            changes.append(ItemChange(item=knob, mode="pct", value=value))
            label = books.ITEMS[knob]["label"]
        else:
            if fields.get(knob) is not None or (knob == "usd_egp_change_pct" and fields.get("usd_egp_rate") is not None):
                continue
            fields[knob] = value
            label = KNOB_LABELS.get(knob, knob)
        unit = {"egp_rate_change_bps": " basis points", "dso_change_days": " days"}.get(knob, "%")
        used.append(f"{label}: {value:+g}{unit}. Why: {reason}")
    return used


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
        fields, number_notes = _number_filter(question, fields, company)
        ignored += number_notes
        changes, change_notes = _check_changes(raw.get("changes"), question, company)
        ignored += change_notes
        entities, entity_notes = _check_entities(raw, question, company)
        ignored += entity_notes
        # The AI often also writes the customer's share as "units sold" or the supplier premium as "material
        # prices"; the company data already covers those, so these dropped guesses are not worth showing.
        covered = (["Units sold"] if entities["lost_customers"] or entities["failed_suppliers"] else []) + \
                  (["Raw material prices"] if entities["failed_suppliers"] else [])
        ignored = [n for n in ignored if not any(f"'{c}'" in n for c in covered)]
        try:
            if fields["usd_egp_rate"] is not None and fields["usd_egp_rate"] < 10:
                raise ValueError("usd_egp_rate must be the full exchange rate (EGP per USD), not a percentage")
            unsupported = [u for u in raw.get("unsupported", []) if u and not _covered(u, entities)]
            nothing = (not any(v is not None for v in fields.values()) and not changes
                       and not any(entities.values()))
            if nothing and not unsupported and error is None:
                raise ValueError("you filled nothing. Check the Items list: most questions map to 'changes'")
            if nothing and not unsupported:
                unsupported = [question]           # second try still empty: treat the whole question as an event
            estimates = []
            if unsupported:   # an event without numbers: a separate, focused AI step proposes moderate moves
                already = [k for k, v in fields.items() if v is not None] + [c.item for c in changes]
                estimates = _apply_estimates(_estimate(question, unsupported, company, already), fields, changes, company)
            for k in ("volume_change_pct", "price_change_pct", "input_cost_change_pct", "wage_change_pct"):
                if fields.get(k) is not None and fields[k] <= -100:
                    ignored.append(f"{k} {fields[k]:g}% would mean zero; the calculator uses -95% instead")
                    fields[k] = -95.0
            fields, conversions = _to_shock_fields(fields, company, question)
            if (entities["staff_changes"] and fields.get("wage_change_pct") is not None
                    and not re.search(r"salar|wage|pay\b|payroll|raise|bonus", question.lower())):
                ignored.append(f"Ignored 'Salaries' = {fields['wage_change_pct']:g}: the staff change already covers it")
                fields["wage_change_pct"] = None
            shock = Shock(**fields, changes=changes, chain_effects=True, **entities)
        except (ValidationError, ValueError) as e:
            error = str(e).splitlines()[0]
            continue
        understood = describe_shock(shock, company)
        estimated_for = [re.sub(r"\s*\(no [^)]*\)", "", u) for u in unsupported] if estimates else []
        if estimates:
            unsupported = []
        if not understood and not unsupported:
            unsupported = ["Nothing in this question matched a number the calculator can change"]
        return {
            "shock": shock,
            "understood": understood,
            "estimates": estimates,
            "estimated_for": estimated_for,
            "assumptions": [a for a in raw.get("assumptions", []) if a] + conversions,
            "ignored": ignored,
            "unsupported": unsupported,
        }
    raise ValueError(f"Could not understand the question: {error}")
