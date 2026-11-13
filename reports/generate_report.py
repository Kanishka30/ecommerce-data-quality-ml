"""Step 6 of the pipeline: build the HTML report from the database.

Reads (never modifies) db/olist.db and reports/output/injection_manifest.json,
writes ONE self-contained file: reports/output/report.html
(no internet needed; works offline, in light and dark mode, and prints to PDF).

Run from the project root:
    python -m reports.generate_report
"""
import argparse
import base64
import json
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from jinja2 import Environment, FileSystemLoader, select_autoescape  # noqa: E402

from src.checks.detection import DEFECT_TO_CHECK, evaluate  # noqa: E402
from src.checks.run_checks import parse_checks  # noqa: E402
from src.config import load_config  # noqa: E402
from src.etl.reconcile import reconcile  # noqa: E402

DEFECT_LABEL = {
    "null_customer_id": "Empty customer_id",
    "orphan_customer_id": "customer_id not in customers",
    "delivery_before_purchase": "Delivered before purchased",
    "negative_price": "Negative price",
    "text_in_price": "Text in price",
    "duplicate_orders": "Duplicate orders",
}
CAUSE_LABEL = {
    "missing_customer_id": "Empty customer_id",
    "orders_orphan_customer": "customer_id not in customers",
    "delivery_before_purchase": "Delivered before purchased",
    "negative_price": "Negative price (in an item)",
    "non_numeric_price": "Text in price (in an item)",
    "duplicate_order_id": "Duplicate order (extra copy removed)",
}
CATEGORY = {
    "01_missing_values.sql": "Missing values",
    "02_duplicates.sql": "Duplicates",
    "03_data_types.sql": "Data types",
    "04_business_rules.sql": "Business rules",
    "05_referential_integrity.sql": "Referential integrity",
}
WARNING_NOTE = {
    "missing_product_category": "Products with no category name",
    "duplicate_review_id": "Same review_id used on more than one row",
    "delivered_without_delivery_date": "Status is delivered but the delivery date is empty",
    "non_positive_payment_value": "Payment value is 0 or negative",
    "orders_without_items": "Orders that have no order_items",
    "category_not_in_translation": "Product category has no English translation",
}
GROUP_TITLE = {
    "A": "Source counts", "B": "Injection counts", "C": "Conservation",
    "D": "Duplicates", "E": "Order accounting", "F": "Money totals",
    "G": "Coverage", "H": "Re-check",
}


def _causes(reason):
    if reason.startswith("order_rejected("):
        reason = reason[len("order_rejected("):-1]
    return [r.strip() for r in reason.split(",")]


def load_analytics(analytics_dir):
    """Results of the EDA / model steps, or None if they have not been run yet."""
    d = Path(analytics_dir)
    if not (d / "metrics.json").exists():
        return None

    def img(name):
        f = d / name
        return "data:image/png;base64," + base64.b64encode(f.read_bytes()).decode() if f.exists() else None

    def js(name):
        f = d / name
        return json.load(open(f, encoding="utf-8")) if f.exists() else None

    m, eda, dvc = js("metrics.json"), js("eda_summary.json"), js("dirty_vs_clean.json")
    figs = []
    if eda:
        figs = [{"src": img(f), "caption": cap} for f, cap in eda["figures"] if img(f)]
    return {"m": m, "dvc": dvc, "eda": eda, "figs": figs,
            "roc_pr": img("roc_pr.png"), "importance": img("importance.png"),
            "best": next(r for r in m["models"] if r["name"] == m["best"])}


def collect(db_path, manifest_path, analytics_dir=None):
    manifest = json.load(open(manifest_path, encoding="utf-8"))
    con = sqlite3.connect(db_path)
    q = lambda sql, *a: con.execute(sql, a).fetchall()

    # ---- detection (injected vs found)
    det = evaluate(db_path, manifest_path)
    for r in det:
        r["label"] = DEFECT_LABEL[r["defect"]]
    injected = sum(r["injected"] for r in det)
    caught = sum(r["caught"] for r in det)

    # ---- all checks, with counts per stage
    counts = {(s, c): n for s, c, n in q(
        "SELECT stage, check_name, COUNT(*) FROM dq_findings GROUP BY 1, 2")}
    checks = []
    for c in parse_checks():
        checks.append({"name": c["name"], "severity": c["severity"], "table": c["table"],
                       "category": CATEGORY.get(c["file"], c["file"]),
                       "staging": counts.get(("staging", c["name"]), 0),
                       "target": counts.get(("target", c["name"]), 0)})
    err_staging = sum(c["staging"] for c in checks if c["severity"] == "error")
    err_target = sum(c["target"] for c in checks if c["severity"] == "error")
    warnings = [dict(c, note=WARNING_NOTE.get(c["name"], "")) for c in checks
                if c["severity"] == "warning" and (c["staging"] or c["target"])]

    # ---- flow per table
    flow = []
    for t, s, g, qu in q("SELECT table_name, staging_rows, target_rows, quarantined_rows FROM etl_run_log"):
        flow.append({"table": t, "staging": s, "target": g, "quarantined": qu,
                     "pct": (100 * qu / s) if s else 0})

    # ---- why orders were rejected (root cause)
    cause_orders = {}
    for oid, reason in q("SELECT order_id, reject_reason FROM quarantine_orders"):
        for c in _causes(reason):
            cause_orders.setdefault(c, set()).add(oid)
    causes = sorted(({"label": CAUSE_LABEL.get(c, c), "n": len(s), "is_dup": c == "duplicate_order_id"}
                     for c, s in cause_orders.items()), key=lambda x: -x["n"])
    rejected_orders = len({o for c, s in cause_orders.items() if c != "duplicate_order_id" for o in s})
    dup_removed = len(cause_orders.get("duplicate_order_id", set()))

    # ---- reconciliation, grouped A..H
    rec = reconcile(db_path, manifest_path)
    groups = {}
    for r in rec:
        letter = r["group"][0]
        g = groups.setdefault(letter, {"letter": letter, "title": GROUP_TITLE.get(letter, r["group"]), "items": []})
        g["items"].append(r)
    for g in groups.values():
        g["passed"] = sum(1 for i in g["items"] if i["result"] == "PASS")
        g["total"] = len(g["items"])
    rec_pass = sum(1 for r in rec if r["result"] == "PASS")

    # ---- example findings per defect type
    examples = []
    for defect, check in DEFECT_TO_CHECK.items():
        rows = q("SELECT row_key, detail FROM dq_findings WHERE stage='staging' AND check_name=? LIMIT 3", check)
        examples.append({"label": DEFECT_LABEL[defect], "check": check,
                         "rows": [{"key": (k if len(k) <= 40 else k[:37] + "..."), "detail": d} for k, d in rows]})

    con.close()
    all_ok = (caught == injected and err_target == 0 and rec_pass == len(rec)
              and sum(r["extra"] for r in det) == 0)
    return {
        "seed": manifest["seed"], "rate": manifest["rate"],
        "injected_at": manifest["created_at_utc"].replace("T", " ").replace("+00:00", " UTC"),
        "generated_at": datetime.now().strftime("%d %b %Y, %H:%M"),
        "det": det, "injected": injected, "caught": caught,
        "missed": sum(r["missed"] for r in det), "extra": sum(r["extra"] for r in det),
        "rate_pct": (100 * caught / injected) if injected else 0,
        "n_checks": len(checks), "n_error_checks": sum(1 for c in checks if c["severity"] == "error"),
        "checks": checks, "warnings": warnings,
        "err_staging": err_staging, "err_target": err_target,
        "flow": flow, "quarantined_rows": sum(f["quarantined"] for f in flow),
        "causes": causes, "cause_max": max([c["n"] for c in causes] or [1]),
        "rejected_orders": rejected_orders, "dup_removed": dup_removed,
        "groups": list(groups.values()), "rec": rec, "rec_pass": rec_pass, "rec_total": len(rec),
        "rec_fail": [r for r in rec if r["result"] == "FAIL"],
        "examples": examples, "all_ok": all_ok,
        "ml": load_analytics(analytics_dir) if analytics_dir else None,
    }


def render(ctx, out_path):
    env = Environment(loader=FileSystemLoader(ROOT / "reports" / "templates"),
                      autoescape=select_autoescape(["html", "j2"]))
    env.filters["n"] = lambda v: f"{v:,}"
    env.filters["pct"] = lambda v, d=1: f"{v:.{d}f}%"
    env.filters["pctf"] = lambda v, d=1: f"{v * 100:.{d}f}%"
    html = env.get_template("report.html.j2").render(**ctx)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(html, encoding="utf-8")


def main():
    cfg = load_config()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--db", default=cfg["paths"]["db"])
    ap.add_argument("--manifest", default=cfg["paths"]["reports"] / "injection_manifest.json")
    ap.add_argument("--out", default=cfg["paths"]["reports"] / "report.html")
    ap.add_argument("--analytics", default=cfg["paths"]["reports"] / "analytics")
    a = ap.parse_args()
    ctx = collect(a.db, a.manifest, a.analytics)
    render(ctx, Path(a.out))
    print(f"Report written -> {a.out}")
    print(f"  injected {ctx['injected']}, caught {ctx['caught']} ({ctx['rate_pct']:.1f}%), "
          f"reconciliation {ctx['rec_pass']}/{ctx['rec_total']}, target errors {ctx['err_target']}, "
          f"model results {'included' if ctx['ml'] else 'not found yet'}")
    sys.exit(0 if ctx["all_ok"] else 1)


if __name__ == "__main__":
    main()
