"""Is the target really clean? These tests use their OWN plain SQL, independent of the
framework's checks, so a bug in a check cannot hide a bug in the target.
"""
import pytest

ZERO = {
    "orders: no empty order_id or customer_id":
        "SELECT COUNT(*) FROM tgt_orders WHERE order_id IS NULL OR TRIM(order_id)='' "
        "OR customer_id IS NULL OR TRIM(customer_id)=''",
    "orders: order_id is unique":
        "SELECT COUNT(*) - COUNT(DISTINCT order_id) FROM tgt_orders",
    "customers: customer_id is unique":
        "SELECT COUNT(*) - COUNT(DISTINCT customer_id) FROM tgt_customers",
    "order_items: (order_id, item) is unique":
        "SELECT COUNT(*) - COUNT(DISTINCT order_id || '|' || order_item_id) FROM tgt_order_items",
    "order_items: price is stored as a number":
        "SELECT COUNT(*) FROM tgt_order_items WHERE typeof(price) NOT IN ('real','integer')",
    "order_items: freight is stored as a number":
        "SELECT COUNT(*) FROM tgt_order_items WHERE typeof(freight_value) NOT IN ('real','integer')",
    "payments: value is stored as a number":
        "SELECT COUNT(*) FROM tgt_payments WHERE typeof(payment_value) NOT IN ('real','integer')",
    "order_items: no negative price":
        "SELECT COUNT(*) FROM tgt_order_items WHERE price < 0",
    "order_items: no negative freight":
        "SELECT COUNT(*) FROM tgt_order_items WHERE freight_value < 0",
    "payments: no negative value":
        "SELECT COUNT(*) FROM tgt_payments WHERE payment_value < 0",
    "orders: delivered never before purchased":
        "SELECT COUNT(*) FROM tgt_orders "
        "WHERE datetime(order_delivered_customer_date) < datetime(order_purchase_timestamp)",
    "reviews: score between 1 and 5":
        "SELECT COUNT(*) FROM tgt_reviews WHERE review_score IS NULL OR review_score NOT BETWEEN 1 AND 5",
    "orders -> customers: no orphans":
        "SELECT COUNT(*) FROM tgt_orders o LEFT JOIN tgt_customers c ON c.customer_id=o.customer_id "
        "WHERE c.customer_id IS NULL",
    "order_items -> orders: no orphans":
        "SELECT COUNT(*) FROM tgt_order_items i LEFT JOIN tgt_orders o ON o.order_id=i.order_id "
        "WHERE o.order_id IS NULL",
    "order_items -> products: no orphans":
        "SELECT COUNT(*) FROM tgt_order_items i LEFT JOIN tgt_products p ON p.product_id=i.product_id "
        "WHERE p.product_id IS NULL",
    "order_items -> sellers: no orphans":
        "SELECT COUNT(*) FROM tgt_order_items i LEFT JOIN tgt_sellers s ON s.seller_id=i.seller_id "
        "WHERE s.seller_id IS NULL",
    "payments -> orders: no orphans":
        "SELECT COUNT(*) FROM tgt_payments p LEFT JOIN tgt_orders o ON o.order_id=p.order_id "
        "WHERE o.order_id IS NULL",
    "reviews -> orders: no orphans":
        "SELECT COUNT(*) FROM tgt_reviews r LEFT JOIN tgt_orders o ON o.order_id=r.order_id "
        "WHERE o.order_id IS NULL",
}


@pytest.mark.parametrize("name", list(ZERO))
def test_target_rule(db, name):
    n = db.execute(ZERO[name]).fetchone()[0]
    assert n == 0, f"{n} violations"


def test_sqlite_foreign_key_check_is_clean(db):
    assert db.execute("PRAGMA foreign_key_check").fetchall() == []


def test_target_is_not_empty(db):
    for t in ("orders", "order_items", "payments", "reviews", "customers"):
        assert db.execute(f"SELECT COUNT(*) FROM tgt_{t}").fetchone()[0] > 0, f"tgt_{t} is empty"


@pytest.mark.parametrize("table", ["orders", "order_items", "payments", "reviews",
                                   "customers", "products", "sellers"])
def test_every_quarantined_row_has_a_reason(db, table):
    n = db.execute(f"SELECT COUNT(*) FROM quarantine_{table} "
                   f"WHERE reject_reason IS NULL OR TRIM(reject_reason) = ''").fetchone()[0]
    assert n == 0


def test_planted_bad_orders_are_not_in_target(db, manifest):
    bad = {e["key"].split("|")[0] for e in manifest["entries"] if e["defect"] != "duplicate_orders"}
    in_target = {r[0] for r in db.execute("SELECT order_id FROM tgt_orders")}
    assert not (bad & in_target), f"{len(bad & in_target)} planted bad orders reached the target"


def test_duplicate_orders_appear_at_most_once(db, manifest):
    dups = {e["key"] for e in manifest["entries"] if e["defect"] == "duplicate_orders"}
    for oid in dups:
        n = db.execute("SELECT COUNT(*) FROM tgt_orders WHERE order_id=?", (oid,)).fetchone()[0]
        assert n <= 1, f"{oid} appears {n} times in target"


def test_no_good_order_was_rejected(db, manifest):
    """Precision of the ETL: every rejected order was planted (nothing legitimate thrown away)."""
    planted = {e["key"].split("|")[0] for e in manifest["entries"]}
    rejected = {r[0] for r in db.execute(
        "SELECT DISTINCT order_id FROM quarantine_orders WHERE reject_reason <> 'duplicate_order_id'")}
    wrongly = rejected - planted
    assert not wrongly, f"{len(wrongly)} rejected orders were not planted defects"
