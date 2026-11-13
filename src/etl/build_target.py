"""Step 4 of the pipeline: staging (stg_*) -> quarantine_* + target (tgt_*).

RULES
  1. Fresh checks are run on staging first (so findings can never be stale).
  2. Duplicates: the first copy is kept, extra copies are quarantined.
  3. Any other ERROR finding -> that row is quarantined with the reason.
  4. Orders are all-or-nothing: if an order, or any of its items / payments /
     reviews, has an error, the WHOLE order and all its child rows are
     quarantined. (Otherwise an order would be left with missing items and
     its total price would be wrong for analytics.)
  5. WARNING findings are only reported; the rows are kept.
  6. Target tables are typed and have PRIMARY KEY / FOREIGN KEY / NOT NULL
     constraints. If a defect ever slipped through, the load would FAIL loudly.
  7. The same checks are re-run on the target: errors must be 0.

OUTPUT TABLES
  tgt_*                  clean, typed data   (geolocation is NOT loaded: no checks cover it yet)
  quarantine_*           rejected rows + reject_reason (one per source table)
  etl_quarantine_index   (src_table, src_rowid, reason) for reconciliation
  etl_run_log            row counts per table

Run from the project root:
    python -m src.etl.build_target
"""
import argparse
import sqlite3
import sys
from datetime import datetime, timezone

from src.checks.run_checks import run as run_checks
from src.config import load_config

KEYS = {
    "customers": ["customer_id"],
    "products": ["product_id"],
    "sellers": ["seller_id"],
    "orders": ["order_id"],
    "order_items": ["order_id", "order_item_id"],
    "payments": ["order_id", "payment_sequential"],
    "reviews": ["review_id", "order_id"],
}
ORDER_TABLES = ["orders", "order_items", "payments", "reviews"]
LOAD_ORDER = ["customers", "products", "sellers", "translation",
              "orders", "order_items", "payments", "reviews"]
QUARANTINE_TABLES = list(KEYS)

DDL = {
    "customers": """CREATE TABLE tgt_customers (
        customer_id TEXT PRIMARY KEY, customer_unique_id TEXT,
        customer_zip_code_prefix TEXT, customer_city TEXT, customer_state TEXT)""",
    "products": """CREATE TABLE tgt_products (
        product_id TEXT PRIMARY KEY, product_category_name TEXT,
        product_name_lenght INTEGER, product_description_lenght INTEGER,
        product_photos_qty INTEGER, product_weight_g REAL, product_length_cm REAL,
        product_height_cm REAL, product_width_cm REAL)""",
    "sellers": """CREATE TABLE tgt_sellers (
        seller_id TEXT PRIMARY KEY, seller_zip_code_prefix TEXT,
        seller_city TEXT, seller_state TEXT)""",
    "translation": """CREATE TABLE tgt_translation (
        product_category_name TEXT PRIMARY KEY, product_category_name_english TEXT)""",
    "orders": """CREATE TABLE tgt_orders (
        order_id TEXT PRIMARY KEY,
        customer_id TEXT NOT NULL REFERENCES tgt_customers(customer_id),
        order_status TEXT NOT NULL, order_purchase_timestamp TEXT, order_approved_at TEXT,
        order_delivered_carrier_date TEXT, order_delivered_customer_date TEXT,
        order_estimated_delivery_date TEXT)""",
    "order_items": """CREATE TABLE tgt_order_items (
        order_id TEXT NOT NULL REFERENCES tgt_orders(order_id),
        order_item_id INTEGER NOT NULL,
        product_id TEXT NOT NULL REFERENCES tgt_products(product_id),
        seller_id TEXT NOT NULL REFERENCES tgt_sellers(seller_id),
        shipping_limit_date TEXT, price REAL NOT NULL, freight_value REAL NOT NULL,
        PRIMARY KEY (order_id, order_item_id))""",
    "payments": """CREATE TABLE tgt_payments (
        order_id TEXT NOT NULL REFERENCES tgt_orders(order_id),
        payment_sequential INTEGER NOT NULL, payment_type TEXT,
        payment_installments INTEGER, payment_value REAL NOT NULL,
        PRIMARY KEY (order_id, payment_sequential))""",
    "reviews": """CREATE TABLE tgt_reviews (
        review_id TEXT NOT NULL,
        order_id TEXT NOT NULL REFERENCES tgt_orders(order_id),
        review_score INTEGER, review_comment_title TEXT, review_comment_message TEXT,
        review_creation_date TEXT, review_answer_timestamp TEXT)""",
}

# staging (TEXT) -> target (typed)
SELECT = {
    "customers": "customer_id, customer_unique_id, customer_zip_code_prefix, customer_city, customer_state",
    "products": """product_id, product_category_name, CAST(product_name_lenght AS INTEGER),
        CAST(product_description_lenght AS INTEGER), CAST(product_photos_qty AS INTEGER),
        CAST(product_weight_g AS REAL), CAST(product_length_cm AS REAL),
        CAST(product_height_cm AS REAL), CAST(product_width_cm AS REAL)""",
    "sellers": "seller_id, seller_zip_code_prefix, seller_city, seller_state",
    "translation": "product_category_name, product_category_name_english",
    "orders": """order_id, customer_id, order_status, order_purchase_timestamp, order_approved_at,
        order_delivered_carrier_date, order_delivered_customer_date, order_estimated_delivery_date""",
    "order_items": """order_id, CAST(order_item_id AS INTEGER), product_id, seller_id,
        shipping_limit_date, CAST(price AS REAL), CAST(freight_value AS REAL)""",
    "payments": """order_id, CAST(payment_sequential AS INTEGER), payment_type,
        CAST(payment_installments AS INTEGER), CAST(payment_value AS REAL)""",
    "reviews": """review_id, order_id, CAST(review_score AS INTEGER), review_comment_title,
        review_comment_message, review_creation_date, review_answer_timestamp""",
}


def _key(alias, cols):
    return " || '|' || ".join(f"{alias}.{c}" for c in cols)


def find_rows_to_quarantine(con):
    """Fills etl_quarantine_index from the ERROR findings of the staging stage."""
    con.execute("DROP TABLE IF EXISTS temp._err")
    con.execute("""CREATE TEMP TABLE _err AS
        SELECT table_name, row_key, check_name FROM dq_findings
        WHERE stage = 'staging' AND severity = 'error'""")
    con.execute("CREATE INDEX temp.idx_err ON _err(table_name, row_key)")
    con.execute("DROP TABLE IF EXISTS temp._q")
    con.execute("""CREATE TEMP TABLE _q (src_table TEXT, src_rowid INTEGER, reason TEXT,
                   order_id TEXT, do_cascade INTEGER)""")

    for t, cols in KEYS.items():
        # Materialise each row's key ONCE and index it. (Joining on the expression itself makes
        # SQLite re-scan the whole table for every bad row: minutes instead of seconds.)
        order_col = ", s.order_id AS oid" if t in ORDER_TABLES else ""
        con.execute(f"DROP TABLE IF EXISTS temp._k_{t}")
        con.execute(f"CREATE TEMP TABLE _k_{t} AS SELECT s.rowid AS rid, {_key('s', cols)} AS k{order_col} FROM stg_{t} s")
        con.execute(f"CREATE INDEX temp.idx_k_{t} ON _k_{t}(k)")
        oid, casc = ("k.oid", 1) if t in ORDER_TABLES else ("NULL", 0)
        # a) every non-duplicate error: reject all matching rows
        con.execute(f"""INSERT INTO _q
            SELECT '{t}', k.rid, e.check_name, {oid}, {casc}
            FROM _err e JOIN _k_{t} k ON k.k = e.row_key
            WHERE e.table_name = '{t}' AND e.check_name NOT LIKE 'duplicate%'""")
        con.execute(f"""INSERT INTO _q
            SELECT '{t}', s.rowid, e.check_name, {"s.order_id" if t in ORDER_TABLES else "NULL"}, {casc}
            FROM _err e JOIN stg_{t} s ON s.rowid = CAST(substr(e.row_key, 7) AS INTEGER)
            WHERE e.table_name = '{t}' AND e.row_key LIKE 'rowid:%' AND e.check_name NOT LIKE 'duplicate%'""")
        # b) duplicates: keep the first copy, reject the extra copies (no cascade)
        con.execute(f"""INSERT INTO _q
            SELECT '{t}', k.rid, e.check_name, NULL, 0
            FROM _err e JOIN _k_{t} k ON k.k = e.row_key
            WHERE e.table_name = '{t}' AND e.check_name LIKE 'duplicate%'
              AND k.rid <> (SELECT MIN(k2.rid) FROM _k_{t} k2 WHERE k2.k = k.k)""")

    con.execute("CREATE INDEX temp.idx_q ON _q(src_table, src_rowid)")
    # c) orders are all-or-nothing
    con.execute("DROP TABLE IF EXISTS temp._bad_orders")
    con.execute("""CREATE TEMP TABLE _bad_orders AS
        SELECT order_id, group_concat(DISTINCT reason) AS reasons
        FROM _q WHERE do_cascade = 1 AND order_id IS NOT NULL GROUP BY order_id""")
    con.execute("CREATE INDEX temp.idx_bad ON _bad_orders(order_id)")
    for t in ORDER_TABLES:
        con.execute(f"""INSERT INTO _q
            SELECT '{t}', s.rowid, 'order_rejected(' || b.reasons || ')', s.order_id, 0
            FROM stg_{t} s JOIN _bad_orders b ON b.order_id = s.order_id
            WHERE NOT EXISTS (SELECT 1 FROM _q q WHERE q.src_table = '{t}' AND q.src_rowid = s.rowid)""")

    con.execute("DROP TABLE IF EXISTS etl_quarantine_index")
    con.execute("""CREATE TABLE etl_quarantine_index AS
        SELECT src_table, src_rowid, group_concat(DISTINCT reason) AS reason
        FROM _q GROUP BY src_table, src_rowid""")
    con.execute("CREATE INDEX idx_eqi ON etl_quarantine_index(src_table, src_rowid)")


def build(db_path):
    con = sqlite3.connect(db_path)
    con.execute("PRAGMA foreign_keys = ON")

    run_checks(db_path, "staging")          # rule 1: always fresh findings
    find_rows_to_quarantine(con)

    for t in QUARANTINE_TABLES:
        con.execute(f"DROP TABLE IF EXISTS quarantine_{t}")
        con.execute(f"""CREATE TABLE quarantine_{t} AS
            SELECT s.*, f.reason AS reject_reason
            FROM stg_{t} s JOIN etl_quarantine_index f
              ON f.src_table = '{t}' AND f.src_rowid = s.rowid""")

    for t in reversed(LOAD_ORDER):          # children first
        con.execute(f"DROP TABLE IF EXISTS tgt_{t}")
    for t in LOAD_ORDER:                    # parents first
        con.execute(DDL[t])
        where = ""
        if t in KEYS:
            where = (f"WHERE rowid NOT IN (SELECT src_rowid FROM etl_quarantine_index "
                     f"WHERE src_table = '{t}')")
        con.execute(f"INSERT INTO tgt_{t} SELECT {SELECT[t]} FROM stg_{t} {where}")
    con.execute("CREATE INDEX idx_tgt_reviews_order ON tgt_reviews(order_id)")

    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    con.execute("DROP TABLE IF EXISTS etl_run_log")
    con.execute("""CREATE TABLE etl_run_log (table_name TEXT, staging_rows INTEGER,
                   target_rows INTEGER, quarantined_rows INTEGER, run_at_utc TEXT)""")
    rows = []
    for t in LOAD_ORDER:
        s = con.execute(f"SELECT COUNT(*) FROM stg_{t}").fetchone()[0]
        g = con.execute(f"SELECT COUNT(*) FROM tgt_{t}").fetchone()[0]
        q = con.execute(f"SELECT COUNT(*) FROM quarantine_{t}").fetchone()[0] if t in KEYS else 0
        rows.append((t, s, g, q, now))
    con.executemany("INSERT INTO etl_run_log VALUES (?,?,?,?,?)", rows)
    reasons = con.execute("""SELECT src_table, reason, COUNT(*) FROM etl_quarantine_index
                             GROUP BY 1, 2 ORDER BY 3 DESC""").fetchall()
    con.commit()
    con.close()
    return rows, reasons


def main():
    cfg = load_config()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--db", default=cfg["paths"]["db"])
    a = ap.parse_args()

    rows, reasons = build(a.db)
    print(f"{'table':14}{'staging':>10}{'target':>10}{'quarantined':>13}   staging = target + quarantined ?")
    for t, s, g, q, _ in rows:
        print(f"{t:14}{s:>10}{g:>10}{q:>13}   {'OK' if s == g + q else 'MISMATCH'}")

    print("\nWHY rows were quarantined (top reasons):")
    for t, r, n in reasons[:15]:
        print(f"  {n:>5}  {t:12} {r[:90]}")

    summary = run_checks(a.db, "target")      # rule 7: same checks on target
    errs = sum(s["findings"] for s in summary if s["severity"] == "error")
    warns = sum(s["findings"] for s in summary if s["severity"] == "warning")
    print(f"\nRE-CHECK ON TARGET: {errs} error findings (must be 0), {warns} warnings (natural, kept)")
    sys.exit(0 if errs == 0 else 1)


if __name__ == "__main__":
    main()
