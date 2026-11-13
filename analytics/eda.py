"""Step 8d: exploratory data analysis on the VALIDATED target tables.

Output: reports/output/analytics/eda_*.png and eda_summary.json

Run from the project root:
    python -m analytics.eda
"""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from analytics import plotstyle
from analytics.features import TARGET, build_features
from src.config import load_config


def main():
    cfg = load_config()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--db", default=cfg["paths"]["db"])
    ap.add_argument("--out", default=cfg["paths"]["reports"] / "analytics")
    a = ap.parse_args()
    out = Path(a.out)
    df = build_features(a.db, "tgt_")
    plotstyle.apply()
    import matplotlib.pyplot as plt
    B, O, G = plotstyle.BLUE, plotstyle.ORANGE, plotstyle.GRAY
    df["month"] = df.purchase_ts.dt.to_period("M").dt.to_timestamp()
    overall = df[TARGET].mean()

    # 1. volume per month
    m = df.groupby("month").size()
    m = m[m >= 0.05 * m.max()]          # drop the tiny first/last months so partial data does not mislead
    fig, ax = plt.subplots(figsize=(8.5, 3.8))
    ax.bar(m.index, m.values, width=22, color=B)
    ax.set(title="Delivered orders per month", ylabel="Orders"); ax.grid(axis="x", visible=False)
    plotstyle.save(fig, out / "eda_1_orders_per_month.png")

    # 2. late rate per month
    r = df.groupby("month")[TARGET].agg(["mean", "size"]); r = r[r["size"] >= 300]
    fig, ax = plt.subplots(figsize=(8.5, 3.8))
    ax.plot(r.index, r["mean"] * 100, color=B)
    ax.axhline(overall * 100, color=G, ls="--", lw=1.2)
    ax.text(r.index[0], overall * 100 + 0.4, f"overall {overall:.1%}", color=plotstyle.INK2, fontsize=9)
    ax.set(title="Share of orders delivered late, by purchase month", ylabel="% late"); ax.set_ylim(bottom=0)
    plotstyle.save(fig, out / "eda_2_late_rate_by_month.png")

    # 3. promised vs actual delivery time
    hi = float(np.nanpercentile(pd.concat([df.est_days, df.delivery_days]), 99))
    bins = np.linspace(0, hi, 40)
    fig, ax = plt.subplots(figsize=(8.5, 3.8))
    ax.hist(df.delivery_days[df.delivery_days <= hi], bins=bins, color=B, alpha=0.9,
            label=f"Actual delivery (median {df.delivery_days.median():.0f} days)")
    ax.hist(df.est_days[df.est_days <= hi], bins=bins, histtype="step", color=O, lw=2.2,
            label=f"Promised delivery (median {df.est_days.median():.0f} days)")
    ax.set(title="Promised vs actual delivery time", xlabel="Days from purchase (longest 1% not shown)", ylabel="Orders")
    ax.legend()
    plotstyle.save(fig, out / "eda_3_promised_vs_actual.png")

    # 4. late rate by customer state
    s = df.groupby("customer_state")[TARGET].agg(["mean", "size"]); s = s[s["size"] >= 200].sort_values("mean")
    fig, ax = plt.subplots(figsize=(8.5, max(3.8, 0.24 * len(s) + 1.2)))
    ax.barh(s.index, s["mean"] * 100, color=B, height=0.62)
    ax.axvline(overall * 100, color=G, ls="--", lw=1.2)
    for y_, v in enumerate(s["mean"] * 100):
        ax.text(v + 0.25, y_, f"{v:.1f}%", va="center", fontsize=8, color=plotstyle.INK2)
    ax.set(title="Late rate by customer state (states with 200+ orders)", xlabel="% late"); ax.grid(axis="y", visible=False)
    plotstyle.save(fig, out / "eda_4_late_by_state.png")

    # 5. late rate by promised delivery time
    q = pd.qcut(df.est_days, 8, duplicates="drop")
    g = df.groupby(q, observed=True)[TARGET].mean() * 100
    labels = [f"{iv.left:.0f}-{iv.right:.0f}" for iv in g.index]
    fig, ax = plt.subplots(figsize=(8.5, 3.8))
    ax.bar(labels, g.values, color=B, width=0.6)
    ax.axhline(overall * 100, color=G, ls="--", lw=1.2)
    ax.set(title="Late rate by promised delivery time (equal-sized groups of orders)", xlabel="Promised days", ylabel="% late")
    ax.grid(axis="x", visible=False)
    plotstyle.save(fig, out / "eda_5_late_by_promise.png")

    summary = {"n_orders": len(df), "late_rate": float(overall),
               "median_delivery_days": float(df.delivery_days.median()), "median_promised_days": float(df.est_days.median()),
               "median_price": float(df.price.median()), "median_freight": float(df.freight.median()),
               "worst_state": s.index[-1] if len(s) else None, "worst_state_rate": float(s["mean"].iloc[-1]) if len(s) else None,
               "best_state": s.index[0] if len(s) else None, "best_state_rate": float(s["mean"].iloc[0]) if len(s) else None,
               "figures": [
                   ["eda_1_orders_per_month.png",
                    f"{m.index.min():%b %Y} to {m.index.max():%b %Y}; busiest month {m.idxmax():%b %Y} ({m.max():,} orders)."],
                   ["eda_2_late_rate_by_month.png",
                    f"Monthly late rate ranges from {r['mean'].min():.1%} ({r['mean'].idxmin():%b %Y}) to "
                    f"{r['mean'].max():.1%} ({r['mean'].idxmax():%b %Y}); overall {overall:.1%}."],
                   ["eda_3_promised_vs_actual.png",
                    f"Median actual delivery is {df.delivery_days.median():.0f} days against a median promise of "
                    f"{df.est_days.median():.0f} days."],
                   ["eda_4_late_by_state.png",
                    f"Late rate ranges from {s.index[0]} ({s['mean'].iloc[0]:.1%}) to {s.index[-1]} ({s['mean'].iloc[-1]:.1%})."],
                   ["eda_5_late_by_promise.png",
                    f"Late rate ranges from {g.min():.1f}% to {g.max():.1f}% across the eight promise groups."]]}
    (out / "eda_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"{len(df):,} orders analysed, late rate {overall:.2%}; 5 charts saved -> {out}")


if __name__ == "__main__":
    main()
