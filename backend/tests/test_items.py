"""Generic changes ('any number in the books') and the parser's Python checks. No AI needed."""
import pytest

from app.agents.parser import _apply_estimates, _check_changes, _number_filter, _number_ok
from app.engine.items import as_pct
from app.engine.models import ItemChange, Shock, load_company, load_terms
from app.engine.simulate import simulate

C, T = load_company(), load_terms()


def run(*changes):
    return simulate(C, T, Shock(changes=[ItemChange(item=i, mode=m, value=v) for i, m, v in changes])).values


def test_debt_plus_150_pct_hand_checked():
    v = run(("total_debt", "pct", 150))
    assert v["usd_debt_egp"] == pytest.approx(1000)          # $8M x 2.5 x 50
    assert v["net_debt"] == pytest.approx(1000 + 750 - 150)
    assert v["leverage"] == pytest.approx(1600 / 260, rel=1e-4)          # > 2.5 -> EGP step-up
    assert v["egp_interest"] == pytest.approx(750 * 0.23)      # 20% + 2% + 1% step-up
    assert v["usd_interest"] == pytest.approx(20 * 0.078 * 50)
    assert v["repayments"] == pytest.approx(4 * 50)
    assert v["dscr"] == pytest.approx(260 / 450.5, rel=1e-4)
    assert v["credit_available"] == 0                          # 750 drawn > 350 limit: no unused credit, not negative


def test_add_and_set_modes():
    assert as_pct(C, "total_debt", "add", 350) == pytest.approx(50)   # 700 total -> +350
    assert as_pct(C, "cash", "set", 30) == pytest.approx(-80)
    # Less cash -> net debt 670 -> leverage 2.58 > 2.5 -> EGP step-up: +3 interest, -0.675 tax
    v = run(("cash", "set", 30))
    assert v["leverage"] == pytest.approx(670 / 260, rel=1e-4)
    assert v["cash_end"] == pytest.approx(30 + 17.42 - 3 + 0.675)
    assert run(("tax_rate", "set", 30))["tax"] == pytest.approx(112.8 * 0.30)


def test_company_not_mutated():
    run(("total_debt", "pct", 100), ("capex", "add", 200))
    assert C.debt.egp_revolver.drawn == 300 and C.income.capex == 40


def test_number_checks():
    assert _number_ok("pct", 150, "what if debt increased by 150%")
    assert not _number_ok("pct", 100, "what if we lose our biggest customer")
    assert _number_ok("pct", 100, "what if electricity prices double")
    assert _number_ok("add", 1500, "we borrow 1.5 billion more")
    assert _number_ok("set", 20, "cash falls to EGP 20,000,000")


def test_change_needs_matching_words_and_number():
    kept, notes = _check_changes([{"item": "total_debt", "mode": "pct", "value": 150},
                                  {"item": "capex", "mode": "pct", "value": 150}],
                                 "what if the company debt increased by 150%", C)
    assert [k.item for k in kept] == ["total_debt"] and len(notes) == 1


def test_main_lever_number_filter():
    fields, notes = _number_filter("What if we lose our biggest customer?",
                                   {"volume_change_pct": -100, "egp_rate_change_bps": None}, C)
    assert fields["volume_change_pct"] is None and notes
    fields, _ = _number_filter("What if interest rates rise to 25%?", {"egp_rate_change_bps": 500}, C)
    assert fields["egp_rate_change_bps"] == 500


def test_estimates_capped_signed_and_never_override():
    fields, changes = {"volume_change_pct": -20, "input_cost_change_pct": None}, []
    used = _apply_estimates([
        {"knob": "volume_change_pct", "value": -40, "reason": "x"},                          # question gave a number: skip
        {"knob": "input_cost_change_pct", "value": -90, "reason": "a new supplier is more expensive"},
        {"knob": "capex", "value": 30, "reason": "repairs"}], fields, changes, C)
    assert fields["volume_change_pct"] == -20
    assert fields["input_cost_change_pct"] == 50                                             # capped to 50, sign fixed
    assert changes[0].item == "capex" and len(used) == 2
