"""
Defect-injection test for your Data Quality framework (SQLite version).

Idea:
  1. Copy the CLEAN db -> DIRTY db (real data is never touched).
  2. Inject a known number of defects into DIRTY.
  3. Run the same SQL checks on both.
  4. (found in dirty) - (found in clean) must equal (injected). Else the check is broken.

Run:   python dq_defect_injection.py --db olist.db
Pytest: pytest dq_defect_injection.py --db-path olist.db   (or set env DQ_DB=olist.db)
Exit code is 1 if any check fails to catch what was injected, so GitHub Actions turns red.

NOTE: tables must be loaded WITHOUT primary/foreign key constraints (pandas to_sql does this),
otherwise the database itself will refuse the bad rows. That is expected for a staging layer.
"""
import argparse
import json
import os
import random
import shutil
import sqlite3
import sys

N = 5          # how many rows to corrupt per defect type
SEED = 42      # same seed -> same rows every run (repeatable). Change it for a different pick.

# ---------- the SQL checks (each returns ONE number: how many bad rows/keys) ----------
CHECKS = {
    "duplicate_orders": """
        SELECT COUNT(*) FROM (SELECT order_id FROM orders GROUP BY order_id HAVING COUNT(*) > 1)""",
    "null_customer_id": """
        SELECT COUNT(*) FROM orders WHERE customer_id IS NULL OR TRIM(customer_id) = ''""",
    "orphan_customer_id": """
        SELECT COUNT(*) FROM orders o LEFT JOIN customers c ON o.customer_id = c.customer_id
        WHERE o.customer_id IS NOT NULL AND TRIM(o.customer_id) <> '' AND c.customer_id IS NULL""",
    "negative_price": """
        SELECT COUNT(*) FROM order_items WHERE typeof(price) IN ('real','integer') AND price < 0""",
    "text_in_price": """
        SELECT COUNT(*) FROM order_items WHERE typeof(price) = 'text'""",
    "delivery_before_purchase": """
        SELECT COUNT(*) FROM orders
        WHERE order_delivered_customer_date IS NOT NULL
          AND order_delivered_customer_date < order_purchase_timestamp""",
}


def run_checks(db):
    con = sqlite3.connect(db)
    out = {name: con.execute(sql).fetchone()[0] for name, sql in CHECKS.items()}
    con.close()
    return out


def pick(con, sql, n, rng, used):
    """Pick n rowids from a query, skipping rowids already used by another defect."""
    ids = [r[0] for r in con.execute(sql) if r[0] not in used]
    chosen = rng.sample(ids, n)
    used.update(chosen)
    return chosen


def inject(dirty_db):
    rng = random.Random(SEED)
    con = sqlite3.connect(dirty_db)
    used_o, used_i = set(), set()
    ph = lambda ids: ",".join("?" * len(ids))

    # 1. NULL customer_id
    ids = pick(con, "SELECT rowid FROM orders", N, rng, used_o)
    con.execute(f"UPDATE orders SET customer_id = NULL WHERE rowid IN ({ph(ids)})", ids)

    # 2. Random customer_id that does not exist in customers (broken foreign key)
    ids = pick(con, "SELECT rowid FROM orders", N, rng, used_o)
    for i, rid in enumerate(ids):
        con.execute("UPDATE orders SET customer_id = ? WHERE rowid = ?", (f"FAKE_CUSTOMER_{i}", rid))

    # 3. Delivered one day BEFORE purchase (business-rule violation)
    ids = pick(con, """SELECT rowid FROM orders WHERE order_delivered_customer_date IS NOT NULL
                       AND order_purchase_timestamp IS NOT NULL""", N, rng, used_o)
    con.execute(f"""UPDATE orders SET order_delivered_customer_date =
                    datetime(order_purchase_timestamp, '-1 day') WHERE rowid IN ({ph(ids)})""", ids)

    # 4. Negative price
    ids = pick(con, "SELECT rowid FROM order_items WHERE typeof(price) IN ('real','integer')", N, rng, used_i)
    con.execute(f"UPDATE order_items SET price = -ABS(price) - 1 WHERE rowid IN ({ph(ids)})", ids)

    # 5. Text in price
    ids = pick(con, "SELECT rowid FROM order_items WHERE typeof(price) IN ('real','integer')", N, rng, used_i)
    con.execute(f"UPDATE order_items SET price = 'abc' WHERE rowid IN ({ph(ids)})", ids)

    # 6. Duplicate orders (copy rows we did not touch above, so defects never overlap)
    ids = pick(con, "SELECT rowid FROM orders", N, rng, used_o)
    con.execute(f"INSERT INTO orders SELECT * FROM orders WHERE rowid IN ({ph(ids)})", ids)

    con.commit()
    con.close()
    return {
        "duplicate_orders": N, "null_customer_id": N, "orphan_customer_id": N,
        "negative_price": N, "text_in_price": N, "delivery_before_purchase": N,
    }


def evaluate(clean_db, dirty_db=None):
    dirty_db = dirty_db or clean_db.replace(".db", "_dirty.db")
    shutil.copyfile(clean_db, dirty_db)
    injected = inject(dirty_db)
    base, after = run_checks(clean_db), run_checks(dirty_db)
    rows = []
    for name in CHECKS:
        found = after[name] - base[name]
        rows.append({"check": name, "baseline_clean": base[name], "injected": injected[name],
                     "found_extra": found, "result": "PASS" if found == injected[name] else "FAIL"})
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=os.environ.get("DQ_DB", "olist.db"))
    a = ap.parse_args()
    rows = evaluate(a.db)
    print(f"{'check':28}{'clean':>8}{'injected':>10}{'caught':>8}  result")
    for r in rows:
        print(f"{r['check']:28}{r['baseline_clean']:>8}{r['injected']:>10}{r['found_extra']:>8}  {r['result']}")
    os.makedirs("reports", exist_ok=True)
    with open("reports/defect_injection_report.json", "w") as f:
        json.dump(rows, f, indent=2)
    sys.exit(0 if all(r["result"] == "PASS" for r in rows) else 1)


# ---------- pytest hook: one test per check ----------
try:
    import pytest

    @pytest.fixture(scope="module")
    def results():
        return {r["check"]: r for r in evaluate(os.environ.get("DQ_DB", "olist.db"))}

    @pytest.mark.parametrize("name", list(CHECKS))
    def test_check_catches_injected_defect(results, name):
        r = results[name]
        assert r["found_extra"] == r["injected"], r
except ImportError:
    pass

if __name__ == "__main__":
    main()
