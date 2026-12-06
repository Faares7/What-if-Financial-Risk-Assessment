"""Hand-checked numbers for the calculator. Every expected value is worked out in the comment next to it."""
import pytest

from app.engine.models import Shock, load_company, load_terms
from app.engine.simulate import effective_fx, simulate

company = load_company()
terms = load_terms()
approx = lambda x: pytest.approx(x, abs=1e-3)


def run(**shock):
    return simulate(company, terms, Shock(**shock))


def cov(result, cid):
    return next(c for c in result.covenants if c["id"] == cid)


# ---------- Baseline ----------

def test_baseline_profit():
    v = run().values
    assert v["revenue"] == approx(1200)
    assert v["gross_margin_pct"] == approx(40)        # (1200 - 252 - 108 - 360) / 1200
    assert v["ebitda"] == approx(260)                 # 480 - 110 - 110
    assert v["net_income"] == approx(87.42)           # (260 - 50 - 97.2) x (1 - 22.5%)


def test_baseline_debt_and_covenants():
    r = run()
    v = r.values
    assert v["interest"] == approx(97.2)              # 8 x 7.8% x 50 = 31.2 ; 300 x 22% = 66
    assert v["debt_service"] == approx(177.2)         # 97.2 + 1.6 x 50
    assert v["dscr"] == approx(260 / 177.2)           # 1.467
    assert v["leverage"] == approx(550 / 260)         # (400 + 300 - 150) / 260 = 2.115
    assert not r.step_up_triggered
    assert all(c["ok"] for c in r.covenants)


def test_baseline_cash():
    v = run().values
    assert v["free_cash_flow"] == approx(17.42)       # 260 - 25.38 - 40 - 177.2
    assert v["cash_end"] == approx(167.42)
    assert v["runway_months"] is None                 # not burning cash


# ---------- Supplier FX-sharing clause ----------

def test_effective_fx():
    assert effective_fx(54, 50, 10, 0.5) == approx(54)     # +8%: inside the 10% band, no sharing
    assert effective_fx(70, 50, 10, 0.5) == approx(62.5)   # +40% -> 10% + 30% x 50% = +25%
    assert effective_fx(40, 50, 10, 0.5) == approx(42.5)   # -20% -> -(10% + 10% x 50%) = -15%


# ---------- Shock: USD/EGP 50 -> 70 ----------

def test_fx70_profit():
    v = run(usd_egp_rate=70).values
    assert v["fx_materials"] == approx(62.5)
    assert v["usd_materials"] == approx(315)          # 5.04 x 62.5
    assert v["ebitda"] == approx(197)                 # 260 - 63


def test_fx70_step_up_and_covenants():
    r = run(usd_egp_rate=70)
    v = r.values
    assert v["leverage"] == approx(710 / 197)         # (560 + 300 - 150) / 197 = 3.604
    assert r.step_up_triggered                        # > 2.5
    assert v["egp_interest"] == approx(69)            # 300 x (20% + 2% + 1%)
    assert v["usd_interest"] == approx(43.68)         # 8 x 7.8% x 70
    assert v["debt_service"] == approx(224.68)        # 43.68 + 69 + 1.6 x 70
    assert v["dscr"] == approx(197 / 224.68)          # 0.877
    assert not cov(r, "dscr_min")["ok"]
    assert not cov(r, "leverage_max")["ok"]
    assert cov(r, "min_cash")["ok"]                   # 150 - 75.4 = 74.6 >= 50


def test_fx70_cash():
    v = run(usd_egp_rate=70).values
    assert v["free_cash_flow"] == approx(-75.402)     # 197 - 7.722 - 40 - 224.68
    assert v["runway_months"] == approx(200 / (75.402 / 12))   # (150 cash + 50 credit) / monthly burn


# ---------- Other shocks ----------

def test_egp_rates_up_200bps():
    v = run(egp_rate_change_bps=200).values
    assert v["egp_interest"] == approx(72)            # 300 x 24%
    assert v["dscr"] == approx(260 / 183.2)


def test_volume_down_20pct():
    v = run(volume_change_pct=-20).values
    assert v["revenue"] == approx(960)
    assert v["ebitda"] == approx(92)                  # 960 - 201.6 - 86.4 - 360 - 220


def test_slower_customer_payments():
    v = run(dso_change_days=30).values
    assert v["working_capital_cash"] == approx(-1200 * 30 / 365)


def test_combined_fx70_with_10pct_price_rise():
    r = run(usd_egp_rate=70, price_change_pct=10)
    v = r.values
    assert v["revenue"] == approx(1320)
    assert v["ebitda"] == approx(317)
    assert not r.step_up_triggered                    # 710 / 317 = 2.24
    assert v["dscr"] == approx(317 / 221.68)          # 1.43 -> covenant restored
    assert cov(r, "dscr_min")["ok"]


def test_extra_credit_line_adds_liquidity():
    r = simulate(company, terms, Shock(), extra_credit_line=5)
    assert r.values["credit_available"] == approx(55)


def test_deterministic():
    assert run(usd_egp_rate=70).values == run(usd_egp_rate=70).values
