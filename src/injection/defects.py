"""One function per defect type.

Every defect function has the same signature:
    defect_xxx(tables, rng, n, used) -> list[dict]

  tables : dict of DataFrames, ALL columns are strings (exactly as in the CSV)
  rng    : numpy random Generator (seeded, so a run can be replayed)
  n      : how many rows to corrupt
  used   : dict  table_name -> set of row positions already corrupted,
           so two defects never hit the same row (clean attribution)

Each function modifies `tables` in place and returns manifest entries:
    {"defect", "table", "key", "column", "original", "injected"}
The manifest is the GROUND TRUTH used later to measure detection rate.

To add a new defect: write a function like the ones below and add it to DEFECTS.
"""
import numpy as np
import pandas as pd

TEXT_VALUES = ["abc", "N/A", "free", "ten", "NULL", "--", "?"]
TS_FORMAT = "%Y-%m-%d %H:%M:%S"


# ----------------------------------------------------------------- helpers
def _pick(df, rng, n, used_set, mask=None):
    """Pick n distinct row positions that are not already used (and match mask)."""
    positions = np.arange(len(df)) if mask is None else np.flatnonzero(mask.to_numpy())
    positions = np.setdiff1d(positions, np.fromiter(used_set, dtype=int, count=len(used_set)))
    n = min(n, len(positions))
    if n == 0:
        return []
    chosen = rng.choice(positions, size=n, replace=False)
    used_set.update(int(i) for i in chosen)
    return [int(i) for i in chosen]


def _item_key(df, i):
    return f"{df.at[i, 'order_id']}|{df.at[i, 'order_item_id']}"


def _entry(defect, table, key, column, original, injected):
    return {"defect": defect, "table": table, "key": key,
            "column": column, "original": original, "injected": injected}


# ----------------------------------------------------------------- defects
def defect_null_customer_id(tables, rng, n, used):
    df, out = tables["orders"], []
    for i in _pick(df, rng, n, used["orders"]):
        out.append(_entry("null_customer_id", "orders", df.at[i, "order_id"],
                          "customer_id", df.at[i, "customer_id"], ""))
        df.at[i, "customer_id"] = ""
    return out


def defect_orphan_customer_id(tables, rng, n, used):
    """customer_id that looks real (32 hex chars) but does not exist in customers."""
    df, out = tables["orders"], []
    existing = set(tables["customers"]["customer_id"])
    for i in _pick(df, rng, n, used["orders"]):
        while True:
            fake = "".join(rng.choice(list("0123456789abcdef"), 32))
            if fake not in existing:
                break
        out.append(_entry("orphan_customer_id", "orders", df.at[i, "order_id"],
                          "customer_id", df.at[i, "customer_id"], fake))
        df.at[i, "customer_id"] = fake
    return out


def defect_delivery_before_purchase(tables, rng, n, used):
    df, out = tables["orders"], []
    purchase = pd.to_datetime(df["order_purchase_timestamp"], errors="coerce")
    delivered = pd.to_datetime(df["order_delivered_customer_date"], errors="coerce")
    mask = purchase.notna() & delivered.notna()
    for i in _pick(df, rng, n, used["orders"], mask):
        days = int(rng.integers(1, 6))
        new = (purchase.iloc[i] - pd.Timedelta(days=days)).strftime(TS_FORMAT)
        out.append(_entry("delivery_before_purchase", "orders", df.at[i, "order_id"],
                          "order_delivered_customer_date",
                          df.at[i, "order_delivered_customer_date"], new))
        df.at[i, "order_delivered_customer_date"] = new
    return out


def defect_negative_price(tables, rng, n, used):
    df, out = tables["order_items"], []
    mask = pd.to_numeric(df["price"], errors="coerce") > 0
    for i in _pick(df, rng, n, used["order_items"], mask):
        old = df.at[i, "price"]
        out.append(_entry("negative_price", "order_items", _item_key(df, i),
                          "price", old, "-" + old))
        df.at[i, "price"] = "-" + old
    return out


def defect_text_in_price(tables, rng, n, used):
    df, out = tables["order_items"], []
    mask = pd.to_numeric(df["price"], errors="coerce") > 0
    for i in _pick(df, rng, n, used["order_items"], mask):
        new = str(rng.choice(TEXT_VALUES))
        out.append(_entry("text_in_price", "order_items", _item_key(df, i),
                          "price", df.at[i, "price"], new))
        df.at[i, "price"] = new
    return out


def defect_duplicate_orders(tables, rng, n, used):
    """Append exact copies of untouched order rows. Must run LAST (it adds rows)."""
    df, out = tables["orders"], []
    chosen = _pick(df, rng, n, used["orders"])
    if chosen:
        copies = df.iloc[chosen]
        for i in chosen:
            out.append(_entry("duplicate_orders", "orders", df.at[i, "order_id"],
                              None, None, "exact duplicate row appended"))
        tables["orders"] = pd.concat([df, copies], ignore_index=True)
    return out


# (name, function, table it targets). ORDER MATTERS: duplicates must be last.
DEFECTS = [
    ("null_customer_id",         defect_null_customer_id,         "orders"),
    ("orphan_customer_id",       defect_orphan_customer_id,       "orders"),
    ("delivery_before_purchase", defect_delivery_before_purchase, "orders"),
    ("negative_price",           defect_negative_price,           "order_items"),
    ("text_in_price",            defect_text_in_price,            "order_items"),
    ("duplicate_orders",         defect_duplicate_orders,         "orders"),
]
