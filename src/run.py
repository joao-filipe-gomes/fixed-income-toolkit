"""Value a bond from a spot curve and print the results.

    python src/run.py data/sample_curve.csv data/sample_bond.json
"""
import argparse
import json
import pathlib
from datetime import date

import pandas as pd

from bond import Bond, Curve, cash_flows, forward_rate, horizon_return, total_return, trading_decision, value_from_curve, ytm
from daycount import add_business_days


def load_curve(path: str) -> Curve:
    df = pd.read_csv(path).sort_values("years")
    return Curve(tuple(df["years"]), tuple(df["spot_rate"]))


def analyse(curve: Curve, spec: dict) -> dict:
    bond = Bond(spec["coupon"], date.fromisoformat(spec["maturity"]), freq=spec.get("freq", 1),
                coupon_basis=spec.get("coupon_basis", "ACT/ACT"), time_basis=spec.get("time_basis", "ACT/365"))
    trade = date.fromisoformat(spec["trade_date"])
    settlement = add_business_days(trade, spec.get("settlement_lag_business_days", 2))
    val = value_from_curve(bond, settlement, curve)
    dec = trading_decision(spec["bid_clean"], spec["ask_clean"], val["dirty"], val["accrued"])
    extra = {}
    if "horizon" in spec:
        h = horizon_return(bond, settlement, curve, dec["ask_dirty"], date.fromisoformat(spec["horizon"]))
        extra = {"horizon_date": spec["horizon"], "horizon_sale_value": h["sale_value"],
                 "horizon_annual_return": h["annual_return"]}
    return {
        "bond": spec.get("name", ""),
        "trade_date": trade.isoformat(),
        "settlement_date": settlement.isoformat(),
        "theoretical_dirty": val["dirty"],
        "accrued_interest": val["accrued"],
        "theoretical_clean": val["clean"],
        "bid_dirty": dec["bid_dirty"],
        "ask_dirty": dec["ask_dirty"],
        "action": "SELL at bid" if dec["sell"] else ("BUY at ask" if dec["buy"] else "no trade"),
        "ytm_at_ask": ytm(bond, settlement, dec["ask_dirty"]),
        "ytm_at_bid": ytm(bond, settlement, dec["bid_dirty"]),
        "trr_buying_at_ask": total_return(bond, settlement, curve, dec["ask_dirty"]),
        **extra,
    }


def plot(curve: Curve, spec: dict, result: dict, path: str) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np

    bond = Bond(spec["coupon"], date.fromisoformat(spec["maturity"]))
    settlement = date.fromisoformat(result["settlement_date"])
    flows = cash_flows(bond, settlement)
    grid = np.linspace(curve.years[0], curve.years[-1], 200)
    fig, ax = plt.subplots(figsize=(8, 4.2))
    ax.plot(grid, [100 * curve.rate(t) for t in grid], color="#005966", label="Spot curve (interpolated)")
    ax.scatter(curve.years, [100 * r for r in curve.rates], color="#005966", s=18, zorder=3, label="Curve points")
    ax.scatter([t for _, t, _ in flows], [100 * curve.rate(t) for _, t, _ in flows], color="#e69f00",
               zorder=4, label="Bond cash flows")
    ax.axhline(100 * result["ytm_at_ask"], color="#6b7280", linestyle="--", label="YTM at ask (single flat rate)")
    ax.set_xlabel("Years from settlement")
    ax.set_ylabel("Rate (%)")
    ax.set_title("Spot curve vs yield to maturity (fictional data)")
    ax.grid(alpha=0.25)
    ax.legend(frameon=False, fontsize=8)
    fig.tight_layout()
    fig.savefig(path, dpi=130)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("curve")
    p.add_argument("bond")
    p.add_argument("--out", default="output")
    p.add_argument("--chart", default=None, help="optional path for a PNG chart")
    a = p.parse_args()
    spec = json.loads(pathlib.Path(a.bond).read_text())
    curve = load_curve(a.curve)
    result = analyse(curve, spec)
    out = pathlib.Path(a.out)
    out.mkdir(exist_ok=True)
    (out / "results.json").write_text(json.dumps(result, indent=2))
    for k, v in result.items():
        print(f"{k:>20}: {v:.6f}" if isinstance(v, float) else f"{k:>20}: {v}")
    if a.chart:
        plot(curve, spec, result, a.chart)


if __name__ == "__main__":
    main()
