"""Fixed-rate bond valuation from a spot curve.

Cash flows are discounted with annual compounding at the spot rate for each maturity (linear
interpolation between curve points, optionally extrapolated with the two nearest points).

Defaults (as in the first version): annual coupons, nominal of 100, prices quoted clean in % of
nominal, coupon = rate / frequency (ACT/ACT) and time to a cash flow = days to the next coupon / 365,
then one coupon period more for each further flow.

Optional, per bond:
* ``freq``         - coupons per year (1 or 2, any divisor of 12)
* ``coupon_basis`` - ``ACT/ACT`` (rate / freq) or a day count such as ``ACT/360``, where each coupon is
                     rate x year fraction of its period (also used for the accrued interest)
* ``time_basis``   - ``ACT/365`` (legacy: first stub / 365, then regular periods) or a day count such as
                     ``30/360`` measured from the settlement date to each cash flow
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

import numpy as np
from scipy.optimize import brentq

from daycount import year_fraction


@dataclass(frozen=True)
class Bond:
    coupon: float          # annual coupon rate, e.g. 0.03 for 3%
    maturity: date
    face: float = 100.0
    freq: int = 1
    coupon_basis: str = "ACT/ACT"
    time_basis: str = "ACT/365"


@dataclass(frozen=True)
class Curve:
    """Spot curve: maturities in years (ascending) and annual spot rates.

    Outside the curve an error is raised, unless ``extrapolate`` is True: the line through the two
    nearest curve points is then extended (what a spreadsheet FORECAST over two points does).
    """
    years: tuple
    rates: tuple
    extrapolate: bool = False

    def rate(self, t: float) -> float:
        if self.extrapolate and (t < self.years[0] or t > self.years[-1]):
            (x0, x1), (y0, y1) = (self.years[:2], self.rates[:2]) if t < self.years[0] \
                else (self.years[-2:], self.rates[-2:])
            return float(y0 + (y1 - y0) * (t - x0) / (x1 - x0))
        if t < self.years[0] or t > self.years[-1]:
            raise ValueError(
                f"Maturity {t:.3f}y is outside the curve ({self.years[0]}y to {self.years[-1]}y)"
            )
        return float(np.interp(t, self.years, self.rates))


def _shift_months(d: date, months: int) -> date:
    """Move a date by whole months; the day is cut to the month's last day if needed."""
    total = d.year * 12 + (d.month - 1) + months
    year, month = divmod(total, 12)
    month += 1
    day = d.day
    while True:
        try:
            return date(year, month, day)
        except ValueError:      # e.g. 29 Feb in a non-leap year
            day -= 1


def _period_months(bond: Bond) -> int:
    if bond.freq <= 0 or 12 % bond.freq:
        raise ValueError("freq must be a divisor of 12 (1, 2, 3, 4, 6 or 12)")
    return 12 // bond.freq


def coupon_dates(bond: Bond, settlement: date) -> list[date]:
    """Coupon dates after the settlement date, up to maturity (stepping back from maturity)."""
    step = _period_months(bond)
    dates, k = [], 0
    while True:
        d = _shift_months(bond.maturity, -step * k)
        if d <= settlement:
            break
        dates.append(d)
        k += 1
    return sorted(dates)


def previous_coupon_date(bond: Bond, settlement: date) -> date:
    first = coupon_dates(bond, settlement)[0]
    return _shift_months(first, -_period_months(bond))


def coupon_amount(bond: Bond, start: date, end: date) -> float:
    """Coupon paid at ``end`` for the period that began at ``start``."""
    if bond.coupon_basis == "ACT/ACT":
        return bond.face * bond.coupon / bond.freq
    return bond.face * bond.coupon * year_fraction(start, end, bond.coupon_basis)


def accrued_interest(bond: Bond, settlement: date) -> float:
    nxt = coupon_dates(bond, settlement)[0]
    prev = previous_coupon_date(bond, settlement)
    if bond.coupon_basis == "ACT/ACT":
        return bond.face * bond.coupon / bond.freq * (settlement - prev).days / (nxt - prev).days
    return bond.face * bond.coupon * year_fraction(prev, settlement, bond.coupon_basis)


def cash_flows(bond: Bond, settlement: date) -> list[tuple[date, float, float]]:
    """List of (date, time in years, cash flow)."""
    dates = coupon_dates(bond, settlement)
    step = _period_months(bond)
    t1 = (dates[0] - settlement).days / 365
    out = []
    for i, d in enumerate(dates):
        amount = coupon_amount(bond, _shift_months(d, -step), d) + (bond.face if i == len(dates) - 1 else 0.0)
        t = t1 + i / bond.freq if bond.time_basis == "ACT/365" else year_fraction(settlement, d, bond.time_basis)
        out.append((d, t, amount))
    return out


def value_from_curve(bond: Bond, settlement: date, curve: Curve) -> dict:
    """Theoretical value (dirty), accrued interest and clean value."""
    flows = cash_flows(bond, settlement)
    dirty = sum(cf * (1 + curve.rate(t)) ** (-t) for _, t, cf in flows)
    ai = accrued_interest(bond, settlement)
    return {"dirty": dirty, "accrued": ai, "clean": dirty - ai}


def ytm(bond: Bond, settlement: date, dirty_price: float) -> float:
    """Yield to maturity (annual compounding) that reprices the bond to ``dirty_price``."""
    flows = cash_flows(bond, settlement)

    def gap(y: float) -> float:
        return sum(cf * (1 + y) ** (-t) for _, t, cf in flows) - dirty_price

    return brentq(gap, -0.5, 1.0, xtol=1e-14)


def forward_rate(spot_a: float, t_a: float, spot_b: float, t_b: float) -> float:
    """Annual forward rate between t_a and t_b implied by two spot rates."""
    return ((1 + spot_b) ** t_b / (1 + spot_a) ** t_a) ** (1 / (t_b - t_a)) - 1


def total_return(bond: Bond, settlement: date, curve: Curve, purchase_dirty: float) -> float:
    """Annualised total realised return (TRR).

    Each coupon is reinvested until maturity at the forward rate implied by the curve today.
    """
    flows = cash_flows(bond, settlement)
    t_n = flows[-1][1]
    s_n = curve.rate(t_n)
    final_value = flows[-1][2]
    for _, t, cf in flows[:-1]:
        f = forward_rate(curve.rate(t), t, s_n, t_n)
        final_value += cf * (1 + f) ** (t_n - t)
    return (final_value / purchase_dirty) ** (1 / t_n) - 1


def trading_decision(bid_clean: float, ask_clean: float, value_dirty: float, accrued: float) -> dict:
    """Compare market prices with the theoretical value.

    Sell at the bid if the bid (dirty) is above the value; buy at the ask if the ask (dirty)
    is below the value; otherwise do nothing.
    """
    bid_dirty, ask_dirty = bid_clean + accrued, ask_clean + accrued
    return {
        "bid_dirty": bid_dirty,
        "ask_dirty": ask_dirty,
        "sell": bid_dirty > value_dirty,
        "buy": ask_dirty < value_dirty,
    }


def horizon_return(bond: Bond, settlement: date, curve: Curve, purchase_dirty: float, horizon: date) -> dict:
    """Annualised return of buying at ``purchase_dirty`` and selling at ``horizon`` (early sale).

    * flows paid up to the horizon are reinvested until the horizon at the forward rate implied by
      today's curve;
    * flows paid later are valued at the horizon with the forward rates from the horizon to each of them
      (so the sale price is the forward-implied dirty price).

    With ``horizon`` equal to the maturity this is the same as ``total_return``.
    """
    flows = cash_flows(bond, settlement)
    if horizon <= settlement:
        raise ValueError("horizon must be after the settlement date")
    on_flow_date = [t for d, t, _ in flows if d == horizon]
    if on_flow_date:                       # horizon on a payment date: use that flow's own time
        t_h = on_flow_date[0]
    elif bond.time_basis == "ACT/365":
        t_h = (horizon - settlement).days / 365
    else:
        t_h = year_fraction(settlement, horizon, bond.time_basis)
    s_h = curve.rate(t_h)
    reinvested = sale_value = 0.0
    for d, t, cf in flows:
        if d <= horizon:
            factor = 1.0 if t == t_h else (1 + forward_rate(curve.rate(t), t, s_h, t_h)) ** (t_h - t)
            reinvested += cf * factor
        else:
            sale_value += cf / (1 + forward_rate(s_h, t_h, curve.rate(t), t)) ** (t - t_h)
    final = reinvested + sale_value
    return {"horizon_years": t_h, "reinvested_flows": reinvested, "sale_value": sale_value,
            "final_value": final, "annual_return": (final / purchase_dirty) ** (1 / t_h) - 1}
