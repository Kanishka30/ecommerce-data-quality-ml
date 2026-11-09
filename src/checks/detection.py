"""Compares what the checks FOUND with what the injector PLANTED (the manifest).

This is the evidence for: "Can the framework detect problems automatically?"
  injected      = rows the injector corrupted (ground truth)
  caught        = injected rows that the matching check flagged
  missed        = injected rows the check did NOT flag   (should be 0)
  extra         = rows flagged that were NOT injected    (natural Olist problems)
  detection_rate = caught / injected
"""
import json
import sqlite3

# injected defect type -> the check that should catch it
DEFECT_TO_CHECK = {
    "null_customer_id":         "missing_customer_id",
    "orphan_customer_id":       "orders_orphan_customer",
    "delivery_before_purchase": "delivery_before_purchase",
    "negative_price":           "negative_price",
    "text_in_price":            "non_numeric_price",
    "duplicate_orders":         "duplicate_order_id",
}


def evaluate(db_path, manifest_path, stage="staging"):
    manifest = json.load(open(manifest_path, encoding="utf-8"))
    injected = {}
    for e in manifest["entries"]:
        injected.setdefault(e["defect"], set()).add(e["key"])
    con = sqlite3.connect(db_path)
    rows = []
    for defect, check in DEFECT_TO_CHECK.items():
        found = {r[0] for r in con.execute(
            "SELECT row_key FROM dq_findings WHERE stage=? AND check_name=?", (stage, check))}
        inj = injected.get(defect, set())
        caught = inj & found
        rows.append({"defect": defect, "check": check, "injected": len(inj),
                     "caught": len(caught), "missed": len(inj - found),
                     "extra": len(found - inj),
                     "detection_rate": round(len(caught) / len(inj), 4) if inj else None})
    con.close()
    return rows


def print_report(rows):
    print("\nDETECTION vs INJECTION MANIFEST")
    print(f"{'defect':26}{'injected':>9}{'caught':>8}{'missed':>8}{'extra':>7}{'rate':>8}")
    for r in rows:
        rate = f"{r['detection_rate']:.0%}" if r["detection_rate"] is not None else "n/a"
        print(f"{r['defect']:26}{r['injected']:>9}{r['caught']:>8}{r['missed']:>8}{r['extra']:>7}{rate:>8}")
