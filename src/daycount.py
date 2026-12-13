"""Day-count conventions and money-market helpers.

Conventions are written as NUMERATOR/DENOMINATOR, for example ``ACT/360``:

* numerator ``ACT``  - actual number of days between the dates
* numerator ``30``   - 30-day months (bond basis): D1 = 31 -> 30; D2 = 31 -> 30 only if D1 is then 30
* numerator ``30E``  - European 30-day months: D1 = 31 -> 30 and D2 = 31 -> 30
* denominator ``365`` / ``360`` - fixed
* denominator ``ACT`` - 366 if the period contains 29 February, otherwise 365 (AFB rule)

Holidays are not modelled: business days are Monday to Friday only.
"""
from __future__ import annotations

from datetime import date, timedelta

NUMERATORS = ("ACT", "30", "30E")
DENOMINATORS = ("ACT", "365", "360")


def add_business_days(d: date, n: int) -> date:
    """Move n business days forward (Mon-Fri only, no holiday calendar)."""
    step = 1 if n >= 0 else -1
    remaining = abs(n)
    while remaining:
        d += timedelta(days=step)
        if d.weekday() < 5:
            remaining -= 1
    return d


def includes_feb29(d1: date, d2: date) -> bool:
    """True if 29 February falls inside the period (d1, d2]."""
    for year in range(d1.year, d2.year + 1):
        try:
            leap_day = date(year, 2, 29)
        except ValueError:
            continue
        if d1 < leap_day <= d2:
            return True
    return False


def numerator_days(d1: date, d2: date, kind: str) -> int:
    if kind == "ACT":
        return (d2 - d1).days
    day1, day2 = d1.day, d2.day
    if kind == "30":
        if day1 == 31:
            day1 = 30
        if day2 == 31 and day1 == 30:
            day2 = 30
    elif kind == "30E":
        day1 = min(day1, 30)
        day2 = min(day2, 30)
    else:
        raise ValueError(f"Unknown numerator '{kind}'")
    return (d2.year - d1.year) * 360 + (d2.month - d1.month) * 30 + (day2 - day1)


def denominator_days(d1: date, d2: date, kind: str) -> int:
    if kind == "ACT":
        return 366 if includes_feb29(d1, d2) else 365
    if kind in ("365", "360"):
        return int(kind)
    raise ValueError(f"Unknown denominator '{kind}'")


def year_fraction(d1: date, d2: date, convention: str) -> float:
    """Year fraction between two dates, e.g. ``year_fraction(a, b, "ACT/360")``."""
    try:
        num, den = convention.split("/")
    except ValueError as exc:
        raise ValueError(f"Convention must look like 'ACT/360', got '{convention}'") from exc
    return numerator_days(d1, d2, num) / denominator_days(d1, d2, den)


def deposit_cash_in(principal: float, rate: float, start: date, end: date, convention: str) -> float:
    """Simple-interest deposit: principal * (1 + rate * year fraction)."""
    return principal * (1 + rate * year_fraction(start, end, convention))


def bill_annual_rate(price: float, days: int, basis: int = 360) -> float:
    """Annualised simple rate of a zero-coupon bill bought at ``price`` (per 1 of face value).

    rate = (1 / price - 1) / (days / basis)
    """
    return (1 / price - 1) / (days / basis)
