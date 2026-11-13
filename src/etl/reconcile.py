"""Step 5 of the pipeline: source-to-target reconciliation.

Every line is an equation that must hold. Any FAIL exits with code 1.

  A. Source counts       CSV rows == staging rows (from stg_load_log)
  B. Injection counts    raw rows + injected duplicates == staging rows (from manifest)
  C. Conservation        staging == target + quarantined, for every table
  D. Duplicates          extra copies quarantined == duplicates injected
  E. Order accounting    raw orders - rejected original orders == target orders
  F. Money               SUM(price / freight / payment) of accepted staging rows == target
  G. Coverage            every injected defect was quarantined, none leaked into target
  H. Re-check            0 error findings on target

Run from the project root:
    python -m src.etl.reconcile
"""
import argparse
import json
import sqlite3
import sys

from src.config import load_config
from src.etl.build_target import KEYS, LOAD_ORDER


def reconcile(db_path, manifest_path):
    m = json.load(open(manifest_path, encoding="utf-8"))
    con = sqlite3.connect(db_path)
    q1 = lambda sql: con.execute(sql).fetchone()[0]
    res = []

    def add(group, name, expected, actual, tol=0.0):
        ok = abs(expected - actual) <= tol if tol else expected == actual
        res.append({"group": group, "check": name, "expected": expected, "actual": actual,
                    "result": "PASS" if ok else "FAIL"})

    # A
    for table, csv_rows, loaded in con.execute("SELECT table_name_, csv_rows, loaded_rows FROM "
            "(SELECT \"table\" AS table_name_, csv_rows, loaded_rows FROM stg_load_log)"):
        add("A source", f"{table}: CSV rows == staging rows", csv_rows, q1(f"SELECT COUNT(*) FROM {table}"))
    # B
    rc = m["row_counts"]
    dups = m["defect_counts"].get("duplicate_orders", 0)
    add("B injection", "orders: raw + injected duplicates == staging", rc["orders"]["raw"] + dups,
        q1("SELECT COUNT(*) FROM stg_orders"))
    add("B injection", "order_items: raw == staging", rc["order_items"]["raw"],
        q1("SELECT COUNT(*) FROM stg_order_items"))
    # C
    for t in LOAD_ORDER:
        staging = q1(f"SELECT COUNT(*) FROM stg_{t}")
        quar = q1(f"SELECT COUNT(*) FROM quarantine_{t}") if t in KEYS else 0
        add("C conservation", f"{t}: staging == target + quarantined",
            staging, q1(f"SELECT COUNT(*) FROM tgt_{t}") + quar)
    # D
    add("D duplicates", "extra order copies quarantined == duplicates injected", dups,
        q1("SELECT COUNT(*) FROM quarantine_orders WHERE reject_reason = 'duplicate_order_id'"))
    # E
    rejected_orders = q1("""SELECT COUNT(DISTINCT order_id) FROM quarantine_orders
                            WHERE reject_reason <> 'duplicate_order_id'""")
    add("E orders", "raw orders - rejected orders == target orders",
        rc["orders"]["raw"] - rejected_orders, q1("SELECT COUNT(*) FROM tgt_orders"))
    # F
    for tbl, col in [("order_items", "price"), ("order_items", "freight_value"), ("payments", "payment_value")]:
        stg = q1(f"""SELECT COALESCE(SUM(CAST({col} AS REAL)), 0) FROM stg_{tbl}
                     WHERE rowid NOT IN (SELECT src_rowid FROM etl_quarantine_index
                                         WHERE src_table = '{tbl}')""")
        tgt = q1(f"SELECT COALESCE(SUM({col}), 0) FROM tgt_{tbl}")
        add("F money", f"SUM({tbl}.{col}) accepted staging == target", round(stg, 2), round(tgt, 2), tol=0.01)
    # G
    rejected_ids = {r[0] for r in con.execute("SELECT DISTINCT order_id FROM quarantine_orders")}
    target_ids = {r[0] for r in con.execute("SELECT order_id FROM tgt_orders")}
    by_defect = {}
    for e in m["entries"]:
        if e["defect"] != "duplicate_orders":
            by_defect.setdefault(e["defect"], set()).add(e["key"].split("|")[0])
    for defect, ids in by_defect.items():
        add("G coverage", f"{defect}: injected rows NOT quarantined", 0, len(ids - rejected_ids))
        add("G coverage", f"{defect}: injected rows that leaked into target", 0, len(ids & target_ids))
    # H
    add("H re-check", "error findings on target", 0, q1(
        "SELECT COUNT(*) FROM dq_findings WHERE stage = 'target' AND severity = 'error'"))
    con.close()
    return res


def main():
    cfg = load_config()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--db", default=cfg["paths"]["db"])
    ap.add_argument("--manifest", default=cfg["paths"]["reports"] / "injection_manifest.json")
    a = ap.parse_args()

    res = reconcile(a.db, a.manifest)
    for r in res:
        print(f"{r['result']}  [{r['group']:14}] {r['check']:62} expected={r['expected']:<12} actual={r['actual']}")
    fails = [r for r in res if r["result"] == "FAIL"]
    out = cfg["paths"]["reports"] / "reconciliation.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(res, indent=2), encoding="utf-8")
    print(f"\n{len(res) - len(fails)}/{len(res)} reconciliation checks passed")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
