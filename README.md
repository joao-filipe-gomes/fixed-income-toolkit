<img src="assets/banner.png" alt="Fixed Income Toolkit" width="100%">

Small Python library that values a fixed-rate bond from a spot curve and answers the questions I used to work through in Excel for a postgraduate course on interest-rate markets: what is the bond worth, what is the accrued interest, what is the yield at the market price, and what return do I really earn if I reinvest the coupons.

> **What this shows:** Bond maths done carefully: day-count conventions, accrued interest, discounting on a spot curve, forward rates, reinvestment and early-sale returns. Every function is tested against a workbook or an identity.

![Spot curve](docs/curve.png)

All data in this repository is **fictional** (a made-up bond and curve).

## What it does

| Step | Function | Method |
|---|---|---|
| Settlement date | `add_business_days` | Trade date + 2 business days (Monday to Friday, no holiday calendar) |
| Cash flows | `cash_flows` | Annual or semiannual coupons (`freq`). Coupon = rate / freq, or rate x year fraction of its period (`coupon_basis`, e.g. `ACT/360`). Time to a flow: first stub / 365 then regular periods, or a day count from settlement (`time_basis`, e.g. `30/360`) |
| Spot rate | `Curve.rate` | Linear interpolation between curve points; refuses to extrapolate unless `extrapolate=True` (line through the two nearest points) |
| Value | `value_from_curve` | Sum of cash flows discounted at the spot rate of each maturity (annual compounding) = **dirty** value |
| Accrued interest | `accrued_interest` | Coupon x days since last coupon / days in the coupon period (ACT/ACT) |
| Clean value | `value_from_curve` | Dirty value minus accrued interest |
| Trading decision | `trading_decision` | Sell at the bid if bid (dirty) > value; buy at the ask if ask (dirty) < value |
| Yield to maturity | `ytm` | The single rate that discounts the cash flows to the market (dirty) price |
| Total realised return | `total_return` | Each coupon is reinvested to maturity at the forward rate implied by today's curve; annualised |
| Early-sale return | `horizon_return` | Buy now, sell at a horizon date: earlier flows are reinvested to the horizon at forward rates, later flows are valued at the horizon with forward rates (forward-implied sale price); annualised |

Day counts and money-market helpers (`src/daycount.py`):

- `year_fraction(d1, d2, "ACT/360")` for the nine combinations of numerator (`ACT`, `30`, `30E`) and denominator (`ACT`, `365`, `360`). `ACT` as denominator follows the AFB rule: 366 if the period contains 29 February, otherwise 365.
- `deposit_cash_in`: cash received on a simple-interest deposit.
- `bill_annual_rate`: annualised simple rate of a zero-coupon bill, `(1 / price - 1) / (days / basis)`.

## Run it

```bash
pip install -r requirements.txt
python src/run.py data/sample_curve.csv data/sample_bond.json --chart docs/curve.png
pytest
```

Output for the sample bond (3.00% coupon, maturity 20 Jan 2030, traded 1 Mar 2024):

```
   settlement_date: 2024-03-05
 theoretical_dirty: 100.400016
  accrued_interest: 0.368852
 theoretical_clean: 100.031164
         bid_dirty: 100.548852
         ask_dirty: 100.708852
            action: SELL at bid
        ytm_at_ask: 0.029340
 trr_buying_at_ask: 0.029554
      horizon_date: 2026-01-20
 horizon_sale_value: 99.245057
horizon_annual_return: 0.024144
```

The last three lines are the early-sale case: buying at the ask and selling on 20 Jan 2026 gives 2.41% a year if the curve's forward rates come true. Reading it: the bid (100.549) is above the curve-based value (100.400), so the model says to sell at the bid; the ask is also above the value, so it is not a buy.

## How it was checked

The logic follows a spreadsheet I built for the course (coupon dates, accrued interest, discounting at interpolated spot rates, forward rates, reinvestment). The reference numbers in `tests/test_fixedincome.py` come from running the same inputs through that spreadsheet, and the Python results match to 9 decimals. The early-sale return, and a fair value with ACT/360 coupons and 30/360 discount times, were checked the same way against two further workbooks and agree to 12 decimals. Other tests check identities: a par bond on a coupon date with a flat curve is worth 100, clean + accrued = dirty, the YTM reprices the bond, and on a flat curve the total return equals the yield.

One difference worth knowing: Excel's `YIELD()` counts the first period as days / days-in-period, so it differs slightly from discounting with days / 365 when the coupon period contains 29 February. This toolkit uses days / 365, like the spreadsheet's discounting sheet.

## Limits

- Coupons once to twelve times a year (a divisor of 12); redemption at face value, which is 100 by default; clean prices quoted in % of face.
- The horizon return assumes the curve's forward rates come true. It is a scenario, not a forecast.
- No holiday calendar; no duration or convexity; the curve is given, not estimated.
- A teaching-level tool: not a pricing system and not investment advice.
