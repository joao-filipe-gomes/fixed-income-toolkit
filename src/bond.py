"""Fixed-rate bond valuation from a spot curve.

Scope (kept as in the original workbook): annual coupons, nominal of 100, prices quoted
clean in % of nominal, cash flows discounted with annual compounding at the spot rate
for each maturity (linear interpolation between curve points).

Time to a cash flow = days to the next coupon / 365 for the first one, then +1 year each.
Accrued interest = coupon * days since last coupon / days in the coupon period (ACT/ACT).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

import numpy as np
from scipy.optimize import brentq


@dataclass(frozen=True)
class Bond:
    coupon: float          # annual coupon rate, e.g. 0.03 for 3%
    maturity: date
    face: float = 100.0


@dataclass(frozen=True)
class Curve:
    """Spot curve: maturities in years (ascending) and annual spot rates."""
    years: tuple
    rates: tuple

    def rate(self, t: float) -> float:
        if t < self.years[0] or t > self.years[-1]:
            raise ValueError(
                f"Maturity {t:.3f}y is outside the curve ({self.years[0]}y to {self.years[-1]}y)"
            )
        return float(np.interp(t, self.years, self.rates))


def _shift_years(d: date, years: int) -> date:
    try:
        return d.replace(year=d.year + years)
    except ValueError:           # 29 Feb moved to a non-leap year
        return d.replace(year=d.year + years, day=28)


def coupon_dates(bond: Bond, settlement: date) -> list[date]:
    """Coupon dates after the settlement date, up to maturity (stepping back from maturity)."""
    dates, k = [], 0
    while True:
        d = _shift_years(bond.maturity, -k)
        if d <= settlement:
            break
        dates.append(d)
        k += 1
    return sorted(dates)


def previous_coupon_date(bond: Bond, settlement: date) -> date:
    first = coupon_dates(bond, settlement)[0]
    return _shift_years(first, -1)


def accrued_interest(bond: Bond, settlement: date) -> float:
    nxt = coupon_dates(bond, settlement)[0]
    prev = previous_coupon_date(bond, settlement)
    return bond.face * bond.coupon * (settlement - prev).days / (nxt - prev).days


def cash_flows(bond: Bond, settlement: date) -> list[tuple[date, float, float]]:
    """List of (date, time in years, cash flow)."""
    dates = coupon_dates(bond, settlement)
    t1 = (dates[0] - settlement).days / 365
    out = []
    for i, d in enumerate(dates):
        amount = bond.face * bond.coupon + (bond.face if i == len(dates) - 1 else 0.0)
        out.append((d, t1 + i, amount))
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
