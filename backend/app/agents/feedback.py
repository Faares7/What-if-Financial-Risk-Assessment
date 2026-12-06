"""CFO feedback -> a saved rule. The AI classifies the sentence; Python checks the number really is in it.

Rule types:
- max_price_increase_pct  (number, percent)       -> caps price rises in every option
- extra_credit_line_egp   (number, EGP millions)  -> counted as available liquidity in every run
- note                    (no number)              -> given to the Synthesis agent as a policy to respect
"""
import re

from app.llm import chat

SYSTEM = """Classify a CFO's instruction for a financial what-if simulator.
type:
- "max_price_increase_pct": a limit on how much we can raise prices. value = the percent.
- "extra_credit_line_egp": extra borrowing / credit line / facility we can assume. value = the amount exactly as written.
- "note": anything else (a policy or preference without a number the calculator can use). value = null.
unit: "percent", "millions" (value written in millions, e.g. "5M", "5 million"), "units" (a full number like 5,000,000), or "none".
Copy the number exactly as written in the instruction. Do not convert it."""

SCHEMA = {
    "type": "object",
    "properties": {
        "type": {"type": "string", "enum": ["max_price_increase_pct", "extra_credit_line_egp", "note"]},
        "value": {"type": ["number", "null"]},
        "unit": {"type": "string", "enum": ["percent", "millions", "units", "none"]},
    },
    "required": ["type", "value", "unit"],
}

_NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")


def _numbers_in(text: str) -> list[float]:
    return [float(n.replace(",", "")) for n in _NUM.findall(text)]


def interpret(text: str) -> dict:
    out = chat(SYSTEM, f"Instruction: {text}", schema=SCHEMA)
    kind, value, unit = out.get("type", "note"), out.get("value"), out.get("unit", "none")
    nums = _numbers_in(text)
    if kind != "note" and value is None and len(nums) == 1:
        value = nums[0]                         # the AI saw the rule but left the number out: take it from the text

    if kind == "extra_credit_line_egp" and value is not None and not any(abs(n - value) < 1e-6 for n in nums):
        if any(abs(n - value * 1_000_000) < 1 for n in nums):
            unit = "millions"                   # text "20,000,000", AI wrote 20 (already millions)
            nums.append(value)
        elif any(abs(n * 1_000_000 - value) < 1 for n in nums) and re.search(r"million|\dm\b", text.lower()):
            unit = "units"                      # text "15 million", AI wrote 15,000,000
            nums.append(value)
    if kind != "note":
        if value is None or not any(abs(n - value) < 1e-6 for n in nums):
            return {"type": "note", "value": None,
                    "summary": f"Saved as a policy note (could not confirm a number in: \"{text}\")"}
        if kind == "max_price_increase_pct":
            if not 0 <= value <= 100:
                return {"type": "note", "value": None, "summary": "Saved as a policy note (price limit out of range)"}
            return {"type": kind, "value": value, "summary": f"Price rises capped at {value:g}% in every option"}
        # credit line -> EGP millions (Python does the unit conversion)
        egp_m = value / 1_000_000 if (unit == "units" or value >= 100_000) else value
        if unit == "none" and re.search(r"\bbn\b|billion", text.lower()):
            egp_m = value * 1000
        return {"type": kind, "value": round(egp_m, 3),
                "summary": f"Extra credit line of EGP {egp_m:,.1f}M counted as available cash in every run"}

    return {"type": "note", "value": None, "summary": "Policy note: given to the AI as a rule for every recommendation"}
