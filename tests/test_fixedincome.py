import sys, pathlib
from datetime import date
import pytest
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))
from bond import Bond, Curve, accrued_interest, coupon_dates, forward_rate, total_return, trading_decision, value_from_curve, ytm
from daycount import add_business_days, bill_annual_rate, deposit_cash_in, year_fraction
from run import analyse, load_curve

ROOT = pathlib.Path(__file__).resolve().parents[1]


# --- reference values: same inputs run through an Excel workbook (COUPNCD, COUPDAYBS, YIELD, forwards) ---
def test_matches_excel_reference():
    curve = load_curve(ROOT / "data" / "sample_curve.csv")
    import json
    spec = json.loads((ROOT / "data" / "sample_bond.json").read_text())
    r = analyse(curve, spec)
    assert r["settlement_date"] == "2024-03-05"
    assert r["theoretical_dirty"] == pytest.approx(100.400016071824, abs=1e-9)
    assert r["accrued_interest"] == pytest.approx(0.368852459016393, abs=1e-9)
    assert r["theoretical_clean"] == pytest.approx(100.031163612808, abs=1e-9)
    # YTM checked with the workbook's discounting sheet: PV at this rate equals the market price (error 0).
    # Excel's YIELD() gives 0.0293530 here because it counts the first period as days/366 (leap-year
    # coupon period) instead of days/365 as the workbook's discounting does.
    assert r["ytm_at_ask"] == pytest.approx(0.02933985692300962, abs=1e-9)
    assert r["trr_buying_at_ask"] == pytest.approx(0.0295535429887428, abs=1e-9)
    assert r["action"] == "SELL at bid"


# --- bond logic ---
def test_par_bond_on_coupon_date_with_flat_curve_is_worth_par():
    bond = Bond(0.03, date(2027, 1, 20))
    flat = Curve((0.5, 5.0), (0.03, 0.03))
    v = value_from_curve(bond, date(2025, 1, 20), flat)
    assert v["dirty"] == pytest.approx(100.0, abs=1e-9)
    assert v["accrued"] == pytest.approx(0.0)


def test_clean_plus_accrued_is_dirty_and_ytm_reprices():
    bond = Bond(0.04, date(2029, 6, 30))
    st = date(2024, 9, 3)
    curve = Curve((0.5, 6.0), (0.02, 0.03))
    v = value_from_curve(bond, st, curve)
    assert v["clean"] + v["accrued"] == pytest.approx(v["dirty"])
    y = ytm(bond, st, v["dirty"])
    from bond import cash_flows
    assert sum(cf * (1 + y) ** (-t) for _, t, cf in cash_flows(bond, st)) == pytest.approx(v["dirty"], abs=1e-9)


def test_coupon_dates_and_accrued():
    bond = Bond(0.05, date(2028, 3, 1))
    assert coupon_dates(bond, date(2025, 6, 1))[0] == date(2026, 3, 1)
    # 92 days since 1 Mar 2025 over a 365-day period
    assert accrued_interest(bond, date(2025, 6, 1)) == pytest.approx(100 * 0.05 * 92 / 365)


def test_curve_refuses_to_extrapolate():
    with pytest.raises(ValueError):
        Curve((1, 5), (0.02, 0.03)).rate(6)


def test_forward_rate_between_two_spots():
    assert forward_rate(0.02, 1, 0.03, 2) == pytest.approx(1.03 ** 2 / 1.02 - 1)


def test_trr_equals_ytm_on_flat_curve():
    bond = Bond(0.03, date(2027, 1, 20))
    flat = Curve((0.5, 5.0), (0.03, 0.03))
    st = date(2025, 1, 20)
    assert total_return(bond, st, flat, 100.0) == pytest.approx(0.03, abs=1e-9)


def test_trading_decision_rules():
    d = trading_decision(100.0, 100.2, value_dirty=101.5, accrued=0.5)
    assert d["buy"] and not d["sell"]
    d = trading_decision(100.0, 100.2, value_dirty=100.1, accrued=0.5)
    assert d["sell"] and not d["buy"]


# --- day counts ---
def test_business_days_skip_weekends():
    assert add_business_days(date(2024, 3, 1), 2) == date(2024, 3, 5)   # Friday -> Tuesday


def test_act_360_and_act_365():
    a, b = date(2024, 1, 10), date(2024, 4, 10)       # 91 days
    assert year_fraction(a, b, "ACT/360") == pytest.approx(91 / 360)
    assert year_fraction(a, b, "ACT/365") == pytest.approx(91 / 365)


def test_act_act_uses_366_only_when_period_has_29_feb():
    assert year_fraction(date(2024, 1, 1), date(2024, 7, 1), "ACT/ACT") == pytest.approx(182 / 366)
    assert year_fraction(date(2024, 3, 1), date(2024, 9, 1), "ACT/ACT") == pytest.approx(184 / 365)


def test_30_day_month_variants():
    a, b = date(2024, 1, 31), date(2024, 3, 31)
    assert year_fraction(a, b, "30/360") == pytest.approx(60 / 360)
    assert year_fraction(a, b, "30E/360") == pytest.approx(60 / 360)
    a2 = date(2024, 1, 15)   # D1 is not 30/31: bond basis keeps D2 = 31, European basis does not
    assert year_fraction(a2, b, "30/360") == pytest.approx(76 / 360)
    assert year_fraction(a2, b, "30E/360") == pytest.approx(75 / 360)


def test_deposit_and_bill_rate():
    assert deposit_cash_in(1_000_000, 0.016, date(2024, 1, 10), date(2024, 4, 10), "ACT/360") == pytest.approx(
        1_000_000 * (1 + 0.016 * 91 / 360)
    )
    assert bill_annual_rate(0.9975, 91) == pytest.approx((1 / 0.9975 - 1) / (91 / 360))


# --- v2: early sale (horizon return), coupon/time bases, semiannual coupons ---
from bond import coupon_amount, horizon_return, cash_flows  # noqa: E402


def test_early_sale_matches_workbook():
    # Same inputs as a course workbook on the early sale of a 2-year bond after about one year
    bond = Bond(0.01, date(2024, 3, 25), face=1.0)
    curve = Curve((1, 2, 3), (-0.0025, 0.001, 0.0075), extrapolate=True)
    sd = date(2022, 3, 15)
    dirty = 1.0185 + accrued_interest(bond, sd)
    r = horizon_return(bond, sd, curve, dirty, date(2023, 3, 25))
    assert dirty == pytest.approx(1.0282260273972603, abs=1e-12)
    assert r["final_value"] == pytest.approx(1.025080243978522, abs=1e-12)
    assert r["annual_return"] == pytest.approx(-0.0029779647784524688, abs=1e-12)


def test_horizon_at_maturity_equals_total_return():
    curve = Curve((0.5, 1, 2, 3, 5), (0.009, 0.01, 0.02, 0.025, 0.03))
    bond = Bond(0.03, date(2027, 6, 30))
    sd = date(2024, 7, 2)
    dirty = 101.0
    assert horizon_return(bond, sd, curve, dirty, bond.maturity)["annual_return"] == pytest.approx(
        total_return(bond, sd, curve, dirty), abs=1e-12)


def test_flat_curve_gives_the_curve_rate_for_any_horizon():
    curve = Curve((1, 5), (0.04, 0.04))
    bond = Bond(0.04, date(2028, 1, 15), face=100.0)
    sd = date(2025, 1, 15) 
    val = value_from_curve(bond, sd, curve)["dirty"]
    for h in (date(2026, 1, 15), date(2027, 1, 15), date(2028, 1, 15)):
        assert horizon_return(bond, sd, curve, val, h)["annual_return"] == pytest.approx(0.04, abs=1e-9)


def test_actual_360_coupons_and_30_360_times_match_workbook():
    bond = Bond(0.0565, date(2024, 2, 15), face=1.0, coupon_basis="ACT/360", time_basis="30/360")
    curve = Curve((0.25, 0.5, 1, 2, 3, 4, 5),
                  (0.01718, 0.02088, 0.02521, 0.02629, 0.02518, 0.02542, 0.02582), extrapolate=True)
    sd = date(2023, 1, 25)
    v = value_from_curve(bond, sd, curve)
    assert accrued_interest(bond, sd) == pytest.approx(0.05398888888888889, abs=1e-12)
    assert v["dirty"] == pytest.approx(1.0870364499341085, abs=1e-12)


def test_semiannual_cash_flows_by_hand():
    bond = Bond(0.0565, date(2024, 2, 15), face=1.0, freq=2, coupon_basis="ACT/360", time_basis="30/360")
    flows = cash_flows(bond, date(2023, 1, 25))
    assert [d for d, _, _ in flows] == [date(2023, 2, 15), date(2023, 8, 15), date(2024, 2, 15)]
    assert [t for _, t, _ in flows] == pytest.approx([20 / 360, 200 / 360, 380 / 360], abs=1e-14)
    assert flows[0][2] == pytest.approx(0.0565 * 184 / 360, abs=1e-14)   # 15 Aug 2022 -> 15 Feb 2023
    assert flows[1][2] == pytest.approx(0.0565 * 181 / 360, abs=1e-14)
    assert flows[2][2] == pytest.approx(0.0565 * 184 / 360 + 1, abs=1e-14)


def test_semiannual_par_bond_prices_at_par_on_a_flat_curve():
    # ACT/ACT coupons with half-yearly payments: on a coupon date the value of a bond whose coupon
    # equals the (semiannually compounded) yield is par.
    y = 0.05
    annual_equiv = (1 + y / 2) ** 2 - 1
    curve = Curve((0.5, 10), (annual_equiv, annual_equiv))
    bond = Bond(y, date(2030, 3, 31), freq=2, time_basis="30/360")
    sd = date(2025, 3, 31)
    assert value_from_curve(bond, sd, curve)["dirty"] == pytest.approx(100.0, abs=1e-9)


def test_month_end_dates_are_cut_to_the_month():
    bond = Bond(0.04, date(2026, 8, 31), freq=2)
    ds = coupon_dates(bond, date(2025, 9, 1))
    assert ds == [date(2026, 2, 28), date(2026, 8, 31)]


def test_curve_extrapolation_off_by_default():
    with pytest.raises(ValueError):
        Curve((1, 2), (0.01, 0.02)).rate(0.5)
    assert Curve((1, 2), (0.01, 0.02), extrapolate=True).rate(0.5) == pytest.approx(0.005)


def test_coupon_amount_actual_basis():
    bond = Bond(0.05, date(2026, 1, 1), face=100.0, coupon_basis="ACT/365")
    assert coupon_amount(bond, date(2025, 1, 1), date(2026, 1, 1)) == pytest.approx(5.0)
