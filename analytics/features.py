"""Step 8a: build the modelling table (one row per DELIVERED order) from the database.

TARGET  late = 1 if the order arrived on a later DATE than the delivery date promised to the customer.

FEATURES use only what is known when the order is placed or approved (no leakage):
  the promise (est_days), basket (items, price, freight, weight, volume), who/where
  (customer and seller state), payment, and purchase time.
  NOT used: delivered date, carrier hand-over date, review score (all known only later).

The SAME function reads the validated target (prefix tgt_) or the dirty staging data
(prefix stg_), so the two can be compared fairly.

Run from the project root:
    python -m analytics.features
"""
import argparse
import sqlite3

import numpy as np
import pandas as pd

from src.config import load_config

CATEGORICAL = ["customer_state", "seller_state", "payment_type", "category"]
NUMERIC = ["est_days", "approval_hours", "ship_limit_days", "n_items", "n_sellers", "n_products",
           "price", "freight", "freight_ratio", "weight_g", "avg_volume_cm3", "pay_value",
           "installments", "same_state", "purchase_month", "purchase_dow", "purchase_hour"]
FEATURES = NUMERIC + CATEGORICAL
TARGET = "late"
# columns that exist in the table for EDA only; they must never become model inputs
LEAKY = {"delivery_days", "delivered_ts", "late"}

QUERY = """
WITH it AS (
  SELECT i.order_id,
         COUNT(*)                                   AS n_items,
         COUNT(DISTINCT i.seller_id)                AS n_sellers,
         COUNT(DISTINCT i.product_id)               AS n_products,
         SUM(CAST(i.price AS REAL))                 AS price,
         SUM(CAST(i.freight_value AS REAL))         AS freight,
         SUM(CAST(pr.product_weight_g AS REAL))     AS weight_g,
         AVG(CAST(pr.product_length_cm AS REAL) * CAST(pr.product_height_cm AS REAL)
             * CAST(pr.product_width_cm AS REAL))   AS avg_volume_cm3,
         MIN(i.shipping_limit_date)                 AS ship_limit_ts,
         MIN(s.seller_state)                        AS seller_state,
         MIN(pr.product_category_name)              AS category
  FROM {p}order_items i
  LEFT JOIN {p}products pr ON pr.product_id = i.product_id
  LEFT JOIN {p}sellers  s  ON s.seller_id  = i.seller_id
  GROUP BY i.order_id),
pay AS (
  SELECT order_id,
         SUM(CAST(payment_value AS REAL))           AS pay_value,
         MAX(CAST(payment_installments AS INTEGER)) AS installments,
         MIN(payment_type)                          AS payment_type
  FROM {p}payments GROUP BY order_id)
SELECT o.order_id,
       o.order_purchase_timestamp       AS purchase_ts,
       o.order_approved_at              AS approved_ts,
       o.order_estimated_delivery_date  AS estimated_ts,
       o.order_delivered_customer_date  AS delivered_ts,
       c.customer_state,
       it.n_items, it.n_sellers, it.n_products, it.price, it.freight, it.weight_g,
       it.avg_volume_cm3, it.ship_limit_ts, it.seller_state, it.category,
       pay.pay_value, pay.installments, pay.payment_type
FROM {p}orders o
LEFT JOIN {p}customers c ON c.customer_id = o.customer_id
LEFT JOIN it  ON it.order_id  = o.order_id
LEFT JOIN pay ON pay.order_id = o.order_id
WHERE o.order_status = 'delivered' AND o.order_delivered_customer_date IS NOT NULL
"""


def build_features(db_path, prefix="tgt_"):
    con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    raw = pd.read_sql_query(QUERY.replace("{p}", prefix), con)
    con.close()

    ts = {c: pd.to_datetime(raw[f"{c}_ts"], errors="coerce")
          for c in ("purchase", "approved", "estimated", "delivered", "ship_limit")}
    day = 86400.0
    df = raw.drop(columns=[c for c in raw.columns if c.endswith("_ts")])
    df.insert(1, "purchase_ts", ts["purchase"])
    df["delivered_ts"] = ts["delivered"]
    df["est_days"] = (ts["estimated"] - ts["purchase"]).dt.total_seconds() / day
    df["approval_hours"] = (ts["approved"] - ts["purchase"]).dt.total_seconds() / 3600
    df["ship_limit_days"] = (ts["ship_limit"] - ts["purchase"]).dt.total_seconds() / day
    df["delivery_days"] = (ts["delivered"] - ts["purchase"]).dt.total_seconds() / day
    df["purchase_month"] = ts["purchase"].dt.month
    df["purchase_dow"] = ts["purchase"].dt.day_of_week
    df["purchase_hour"] = ts["purchase"].dt.hour
    total = df["price"] + df["freight"]
    df["freight_ratio"] = np.where(total > 0, df["freight"] / total, np.nan)
    both = df["customer_state"].notna() & df["seller_state"].notna()
    df["same_state"] = np.where(both, (df["customer_state"] == df["seller_state"]).astype(float), np.nan)
    df[TARGET] = (ts["delivered"].dt.normalize() > ts["estimated"].dt.normalize()).astype(int)

    for c in CATEGORICAL:      # plain object columns with NaN for missing (what scikit-learn expects)
        df[c] = df[c].astype(object).where(df[c].notna(), np.nan)
    df = df.replace([np.inf, -np.inf], np.nan)
    df = df[ts["purchase"].notna() & ts["estimated"].notna() & ts["delivered"].notna()]
    return df.sort_values("purchase_ts").reset_index(drop=True)


def main():
    cfg = load_config()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--db", default=cfg["paths"]["db"])
    ap.add_argument("--prefix", default="tgt_", choices=["tgt_", "stg_"])
    a = ap.parse_args()
    df = build_features(a.db, a.prefix)
    print(f"{a.prefix}: {len(df):,} delivered orders, {len(FEATURES)} features")
    print(f"late rate: {df[TARGET].mean():.2%}   purchases from {df.purchase_ts.min():%Y-%m-%d} to {df.purchase_ts.max():%Y-%m-%d}")
    miss = df[FEATURES].isna().mean().round(3)
    miss = miss[miss > 0]
    print("\nmissing values per feature:", "none" if miss.empty else "")
    if not miss.empty:
        print(miss.to_string())


if __name__ == "__main__":
    main()
