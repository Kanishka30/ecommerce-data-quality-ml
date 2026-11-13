"""Makes a SMALL, FAKE, Olist-shaped dataset so the pipeline can run where the real data is not available
(GitHub Actions, a fresh clone, a quick demo).

It is NOT real data and its model results mean nothing. It only needs the same files, columns and
kinds of values as Olist so that every step of the framework can run end to end.

    python tools/make_sample_data.py                      # 8,000 orders -> data/raw/
    python tools/make_sample_data.py --orders 3000 --seed 5

Safety: it refuses to write into a folder that already holds Olist files, so your real data
is never overwritten. (Use --force only if you really mean it.)
"""
import argparse
import csv
import sys
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
FMT = "%Y-%m-%d %H:%M:%S"
STATES = ["SP", "RJ", "MG", "RS", "PR", "SC", "BA", "GO", "PE", "CE", "DF", "ES", "AM", "PA", "MA"]
# bigger share for SP, and farther states take longer to deliver (this gives the model something to learn)
STATE_P = np.array([40, 13, 12, 6, 6, 4, 4, 3, 3, 2, 2, 2, 1, 1, 1], dtype=float)
STATE_P /= STATE_P.sum()
STATE_DAYS = dict(zip(STATES, [8, 10, 11, 13, 12, 13, 17, 14, 18, 19, 12, 11, 25, 21, 22]))
CATEGORIES = ["beleza_saude", "informatica_acessorios", "cama_mesa_banho", "esporte_lazer", "moveis_decoracao",
              "utilidades_domesticas", "brinquedos", "relogios_presentes", "telefonia", "automotivo"]
EN = {c: c.replace("_", " ") for c in CATEGORIES}
PAY_TYPES = ["credit_card", "boleto", "voucher", "debit_card"]
PAY_P = [0.74, 0.20, 0.03, 0.03]


def write(folder, name, header, rows):
    with open(folder / name, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


def build(folder, n_orders, seed):
    rng = np.random.default_rng(seed)
    used = set()

    def uid():
        while True:
            v = "%016x%016x" % (int(rng.integers(0, 2**62)), int(rng.integers(0, 2**62)))
            if v not in used:
                used.add(v)
                return v

    # ---- dimension tables
    n_cust = n_orders
    zips = [f"{z:05d}" for z in rng.integers(1000, 99999, 40)]
    c_state = rng.choice(STATES, n_cust, p=STATE_P)
    cust = [(uid(), uid(), zips[int(rng.integers(0, len(zips)))], "city_" + s.lower(), s) for s in c_state]
    n_sellers = max(30, n_orders // 80)
    s_state = rng.choice(STATES, n_sellers, p=STATE_P)
    sellers = [(uid(), zips[int(rng.integers(0, len(zips)))], "city_" + s.lower(), s) for s in s_state]
    seller_delay = rng.normal(0, 1.2, n_sellers)               # some sellers are slower than others
    n_prod = max(60, n_orders // 12)
    prod_ids = [uid() for _ in range(n_prod)]
    prod_cat = rng.choice(CATEGORIES, n_prod)
    prod_weight = rng.lognormal(6.5, 0.9, n_prod).astype(int) + 50
    products = []
    for i, p in enumerate(prod_ids):
        cat = prod_cat[i] if i % 97 else ""                     # a few products with no category (a warning, as in Olist)
        products.append((p, cat, int(rng.integers(20, 70)), int(rng.integers(100, 1500)), int(rng.integers(1, 6)),
                         int(prod_weight[i]), int(rng.integers(10, 60)), int(rng.integers(5, 40)), int(rng.integers(8, 50))))

    # ---- orders (Jan 2017 .. Aug 2018, with a busy period in Nov 2017)
    start, span_min = datetime(2017, 1, 1), 600 * 24 * 60
    mins = np.sort(rng.integers(0, span_min, n_orders))
    orders, items, pays, reviews = [], [], [], []
    for i in range(n_orders):
        t = start + timedelta(minutes=int(mins[i]))
        cid = cust[i][0]
        cs = cust[i][4]
        status = rng.choice(["delivered", "shipped", "canceled", "unavailable"], p=[0.965, 0.015, 0.015, 0.005])
        n_it = int(rng.choice([1, 2, 3], p=[0.86, 0.11, 0.03]))
        sel = [int(rng.integers(0, n_sellers)) for _ in range(n_it)]
        approved = t + timedelta(minutes=int(rng.integers(10, 60 * 36)))
        carrier = approved + timedelta(hours=int(rng.integers(6, 24 * 5)))
        # delivery time: distance + slow seller + busy season + noise
        busy = 3.0 if (t.year == 2017 and t.month in (11, 12)) else 0.0
        days = STATE_DAYS[cs] + float(np.mean([seller_delay[s] for s in sel])) + busy + rng.gamma(2.0, 1.6) - 2.5
        days = max(1.5, days)
        delivered = carrier + timedelta(days=days)
        promised = t + timedelta(days=STATE_DAYS[cs] + 9 + float(rng.integers(0, 4)))  # the promise is a bit generous
        deliv_str = delivered.strftime(FMT) if status == "delivered" else ""
        if status == "delivered" and i % 400 == 0:
            deliv_str = ""                                       # delivered but no date: a natural warning, like Olist
        uid_o = uid()
        orders.append((uid_o, cid, status, t.strftime(FMT), approved.strftime(FMT),
                       carrier.strftime(FMT) if status != "canceled" else "",
                       deliv_str, promised.strftime(FMT)))
        total = 0.0
        for k in range(n_it):
            pi = int(rng.integers(0, n_prod))
            price = round(float(rng.lognormal(4.2, 0.8)) + 5, 2)
            freight = round(float(7 + 0.0025 * prod_weight[pi] + rng.gamma(2.0, 3.0)), 2)
            total += price + freight
            items.append((uid_o, k + 1, prod_ids[pi], sellers[sel[k]][0],
                          (approved + timedelta(days=3)).strftime(FMT), f"{price:.2f}", f"{freight:.2f}"))
        ptype = str(rng.choice(PAY_TYPES, p=PAY_P))
        inst = int(rng.choice([1, 2, 3, 4, 6, 10], p=[0.5, 0.12, 0.1, 0.08, 0.1, 0.1])) if ptype == "credit_card" else 1
        pays.append((uid_o, 1, ptype, inst, f"{total:.2f}"))
        if rng.random() < 0.85:
            late = status == "delivered" and delivered > promised
            score = int(rng.choice([1, 2, 3], p=[0.55, 0.2, 0.25])) if late else int(rng.choice([3, 4, 5], p=[0.1, 0.25, 0.65]))
            reviews.append((uid(), uid_o, score, "", "ok, thanks" if score > 2 else "late, not happy\nplease fix",
                            (t + timedelta(days=int(days))).strftime(FMT), (t + timedelta(days=int(days) + 1)).strftime(FMT)))

    # ---- files
    write(folder, "olist_customers_dataset.csv",
          ["customer_id", "customer_unique_id", "customer_zip_code_prefix", "customer_city", "customer_state"], cust)
    write(folder, "olist_sellers_dataset.csv",
          ["seller_id", "seller_zip_code_prefix", "seller_city", "seller_state"], sellers)
    write(folder, "olist_products_dataset.csv",
          ["product_id", "product_category_name", "product_name_lenght", "product_description_lenght",
           "product_photos_qty", "product_weight_g", "product_length_cm", "product_height_cm", "product_width_cm"], products)
    write(folder, "olist_orders_dataset.csv",
          ["order_id", "customer_id", "order_status", "order_purchase_timestamp", "order_approved_at",
           "order_delivered_carrier_date", "order_delivered_customer_date", "order_estimated_delivery_date"], orders)
    write(folder, "olist_order_items_dataset.csv",
          ["order_id", "order_item_id", "product_id", "seller_id", "shipping_limit_date", "price", "freight_value"], items)
    write(folder, "olist_order_payments_dataset.csv",
          ["order_id", "payment_sequential", "payment_type", "payment_installments", "payment_value"], pays)
    write(folder, "olist_order_reviews_dataset.csv",
          ["review_id", "order_id", "review_score", "review_comment_title", "review_comment_message",
           "review_creation_date", "review_answer_timestamp"], reviews)
    write(folder, "olist_geolocation_dataset.csv",
          ["geolocation_zip_code_prefix", "geolocation_lat", "geolocation_lng", "geolocation_city", "geolocation_state"],
          [(z, f"{-23.5 + rng.normal(0, 3):.5f}", f"{-46.6 + rng.normal(0, 3):.5f}", "city", "SP") for z in zips for _ in range(3)])
    write(folder, "product_category_name_translation.csv",
          ["product_category_name", "product_category_name_english"], [(c, EN[c]) for c in CATEGORIES])
    return len(orders), len(items)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--out", default=str(ROOT / "data" / "raw"))
    ap.add_argument("--orders", type=int, default=8000)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--force", action="store_true", help="overwrite existing Olist files (DANGEROUS)")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    if (out / "olist_orders_dataset.csv").exists() and not a.force:
        sys.exit(f"REFUSED: {out} already contains Olist files. Not overwriting (use another --out, or --force).")
    n_o, n_i = build(out, a.orders, a.seed)
    print(f"Sample data (FAKE) written to {out}: {n_o:,} orders, {n_i:,} items, seed {a.seed}")


if __name__ == "__main__":
    main()
