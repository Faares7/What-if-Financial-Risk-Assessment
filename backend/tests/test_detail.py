"""The new detail data: customers, suppliers, staff, knock-on effects, monthly cash, break-even. Hand-checked."""
import pytest

from app.engine.breakeven import find_breakevens
from app.engine.checks import check_data
from app.engine.models import Shock, StaffChange, load_company, load_terms
from app.engine.simulate import simulate

C, T = load_company(), load_terms()


def v(**kw):
    return simulate(C, T, Shock(**kw))


def test_data_files_agree():
    assert check_data(C) == []


@pytest.mark.parametrize("shock", [Shock(), Shock(usd_egp_rate=70, chain_effects=True),
                                   Shock(lost_customers=["biggest"], dso_change_days=10),
                                   Shock(staff_changes=[StaffChange(department="production", pct=-10)])])
def test_december_cash_equals_yearly_calculation(shock):
    r = simulate(C, T, shock)
    assert r.monthly[-1]["cash"] == pytest.approx(r.values["cash_end"], abs=0.01)
    assert r.values["cash_low"] == pytest.approx(min(m["cash"] for m in r.monthly), abs=0.01)


def test_under_stress_tightest_month_is_december():
    assert all(c["ok"] for c in v().covenants)
    r = v(usd_egp_rate=70, chain_effects=True)
    assert min(r.monthly, key=lambda m: m["cash"])["month"] == "Dec"     # USD instalment due 31 Dec (clause 5.1)


def test_lose_biggest_customer():
    r = v(lost_customers=["biggest"])
    assert r.drivers.lost_customers[0]["name"] == "Cairo Retail Distribution Co."
    assert r.values["revenue"] == pytest.approx(1200 * 0.82)
    # remaining customers pay in (6000.3 - 18*60) / 82 days
    assert r.drivers.dso_change_days == pytest.approx((6000.3 - 1080) / 82 - 6000.3 / 100, abs=1e-6)


def test_main_supplier_fails():
    r = v(failed_suppliers=["main"], usd_egp_rate=70)
    assert r.drivers.failed_suppliers[0]["name"] == "Orion Polymers Trading FZE"
    # backup 12% dearer on 70% of imports; 12 weeks to qualify - 6 weeks of stock = 6 weeks lost
    assert r.values["revenue"] == pytest.approx(1200 * (1 - 6 / 52))
    # FX clause lost on Orion's 70%: 0.3 x 62.5 + 0.7 x 70
    assert r.values["fx_materials"] == pytest.approx(0.3 * 62.5 + 0.7 * 70)


def test_cut_production_staff():
    r = v(staff_changes=[StaffChange(department="production", pct=-10)])
    assert r.values["wages"] == pytest.approx(110 - 6 * 11 / 12)                  # saving after 1 month notice
    assert r.values["one_off_costs"] == pytest.approx(42 * (60 / 420 / 12) * 2 * 6)  # severance: 2 months x 6 years
    assert r.values["revenue"] == pytest.approx(1200 * (1 - 5 * 11 / 12 / 100))     # cut beyond 5% spare capacity


def test_knock_on_union_raise():
    r = v(usd_egp_rate=70, chain_effects=True)
    c = r.drivers.chain
    assert c["inflation_after"] == pytest.approx(13 + 0.2 * 40)
    assert c["raise_new_pct"] == pytest.approx(0.7 * 21)
    assert r.values["wages"] == pytest.approx(110 * (1 + (14.7 - 9.1) / 100 * 6 / 12))
    assert v(usd_egp_rate=70, chain_effects=True, wage_change_pct=0).drivers.chain.get("raise_new_pct") is None


def test_supplier_shortfall_fee():
    assert v(volume_change_pct=-20).values["shortfall_fee"] == pytest.approx(0)     # exactly 80%: no fee
    fee = v(volume_change_pct=-25).values["shortfall_fee"]
    assert fee == pytest.approx(0.05 * 5.04 * 0.7 * 50 * 0.15)


def test_breakeven_matches_calculator():
    b = {x["lever"]: x for x in find_breakevens(C, T, Shock(chain_effects=True))}
    fx = b["usd_egp_rate"]
    assert fx["kind"] == "breaks_at"
    assert all(c["ok"] for c in v(usd_egp_rate=fx["limit"] - 0.01, chain_effects=True).covenants)
    assert not all(c["ok"] for c in v(usd_egp_rate=fx["limit"] + 0.05, chain_effects=True).covenants)


def test_treasury_wrong_direction_is_caught():
    from app.agents.specialists import cash_contradicts as c
    wrong = "the lowest cash balance of EGP 137.2 million, which is significantly below the minimum required of EGP 50 million."
    assert c(wrong, 87.2)
    assert not c("Lowest cash of EGP 137.2 million stays above the minimum of EGP 50 million.", 87.2)
    assert not c("Loan payment coverage stays above the required 1.25.", -10)
    assert c("Cash of 38.6 million remains above the minimum of 50.", -11.4)
    assert not c("Cash is fine. Loan coverage falls below the required 1.25.", 87.2)


def test_treasury_all_kept_claim_is_caught():
    from app.agents.specialists import promises_contradict as p
    claim = "Despite December's tight cash situation, the company managed to keep all its financial promises, including covering loan payments."
    assert p(claim, True)
    assert not p(claim, False)
    assert p("All cash promises are kept throughout the year.", True)
    assert not p("Two promises are broken: loan coverage and debt-to-profit.", True)


def test_brief_checks_catch_wrong_claims():
    from app.agents.grounding import allowed_numbers, clean_sentences, promises_contradict as p
    # all broken, when only 2 of 3 are
    assert p("All Promises Were Broken in Scenario: two key promises were broken.", 2, 3)
    assert not p("All three promises are broken.", 3, 3)
    # talk of a breach when nothing is broken; hypotheticals are fine
    assert p("It falls short of covering loan payments, triggering cross-default risks.", 0, 3)
    assert not p("Coverage could break if the dollar reaches 50.69.", 0, 3)
    assert not p("No loan promise is broken.", 0, 3)
    text = "Cash stays at 137.2 million. The company must raise at least EGP 23.58 million to recover."
    kept, removed = clean_sentences(text, allowed_numbers("137.2"))
    assert kept == "Cash stays at 137.2 million." and len(removed) == 1


def test_option_salary_cut_keeps_the_union_raise():
    """An option's salary lever must come on top of the knock-on union raise, not switch it off."""
    from app.agents.mitigation import check_mitigations
    c, t = load_company(), load_terms()
    shock = Shock(usd_egp_rate=70, chain_effects=True)
    opt = [{"title": "Cut pay", "description": "Cut all salaries 5%", "levers": {"wage_change_pct": -5}}]
    got = check_mitigations(opt, shock, c, t, [], -0.5, 0.0)[0]["result"]["dscr"]
    cheaper = c.model_copy(deep=True)
    cheaper.income.wages *= 0.95
    right = simulate(cheaper, t, shock).values["dscr"]                      # raise kept, then 5% cut
    old_bug = simulate(c, t, shock.model_copy(update={"wage_change_pct": -5})).values["dscr"]  # raise lost
    assert got == pytest.approx(right, rel=1e-6)
    assert got < old_bug


def test_option_levers_are_limited():
    from app.agents.mitigation import check_mitigations
    c, t = load_company(), load_terms()
    opt = [{"title": "Cheaper resin", "description": "Negotiate material prices", "levers": {"input_cost_change_pct": -38.17}}]
    m = check_mitigations(opt, Shock(chain_effects=True), c, t, [], -0.5, 0.0)[0]
    assert any("limited from -38.17% to -10%" in n for n in m["notes"])


def test_alarm_headline_caught_when_nothing_is_broken():
    from app.agents.grounding import promises_contradict as p
    assert p("Cash flow issues in December threaten loan compliance, necessitating immediate action.", 0, 3)
    assert not p("Coverage would become critical if the dollar reached 50.69.", 0, 3)
    assert not p("Cash flow issues in December threaten loan compliance.", 2, 3)


def test_agent_card_never_empty(monkeypatch):
    """If every AI finding is removed, the Treasury card shows a correct finding written by the software."""
    import app.agents.specialists as sp
    wrong = {"findings": [{"title": "December", "detail": "Cash of 68.9 million is below the minimum required of 50.",
                           "source": "Calculator results"}] * 2}
    monkeypatch.setattr(sp, "chat", lambda *a, **k: wrong)
    c, t = load_company(), load_terms()
    shock = Shock(usd_egp_rate=70, chain_effects=True)
    base, shocked = simulate(c, t, Shock(chain_effects=True)), simulate(c, t, shock)
    r = sp.treasury_agent(c, base, shocked, find_breakevens(c, t, shock, 0.0))
    assert r["dropped"] == 2 and len(r["findings"]) == 1 and r["findings"][0]["auto"]
    assert "above the EGP 50M minimum" in r["findings"][0]["detail"]


MARKET = {"fx": {"usd_egp": 53.92, "as_of": "2026-12-06T00:00:00+00:00", "source": "test", "live": False},
          "benchmarks": {"egypt_inflation_pct": {"value": 13.0}, "sector_import_share_pct": {"value": 55},
                         "sector_gross_margin_pct": {"value": 34}, "price_elasticity": {"value": -0.5}}}


@pytest.mark.parametrize("shock, expect", [
    (Shock(usd_egp_rate=70), {"Dollar and imports"}),
    (Shock(egp_rate_change_bps=200), {"Interest rates and borrowing"}),
    (Shock(volume_change_pct=-20), {"Demand and pricing"}),
    (Shock(lost_customers=["biggest"]), {"Demand and pricing", "Customers"}),
    (Shock(failed_suppliers=["main"]), {"Suppliers and materials"}),
    (Shock(staff_changes=[StaffChange(department="production", pct=-10)]), {"Salaries and labour market"}),
    (Shock(), {"Company costs and margins"}),
])
def test_market_agent_looks_at_the_question_topics(shock, expect):
    from app.agents.context import market_topics
    assert set(market_topics(C, shock, MARKET)) == expect


def test_market_agent_drops_dollar_talk_when_dollar_unchanged(monkeypatch):
    import app.agents.context as ctx
    notes = ["Cairo Retail Distribution Co. is 18% of sales, so losing it is a big hit.",
             "The dollar at 53.92 makes imports more expensive.",
             "Competitors average a 34% gross margin."]
    monkeypatch.setattr(ctx, "chat", lambda *a, **k: {"bullets": notes})
    out = ctx.external_context(MARKET, C, Shock(lost_customers=["biggest"]), ["Customer lost"])
    assert out["notes"] == [notes[0], notes[2]] and out["notes_dropped"] == 1 and not out["auto"]

    monkeypatch.setattr(ctx, "chat", lambda *a, **k: {"bullets": [notes[1]]})
    out = ctx.external_context(MARKET, C, Shock(lost_customers=["biggest"]), [])
    assert out["auto"] and "18% of sales" in out["notes"][0]

    out = ctx.external_context(MARKET, C, Shock(usd_egp_rate=70), [])     # the dollar is the topic: kept
    assert out["notes"] == [notes[1]]
