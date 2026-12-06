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
