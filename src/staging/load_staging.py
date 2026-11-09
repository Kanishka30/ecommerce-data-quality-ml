"""Step 2 of the pipeline: data/injected/*.csv -> SQLite staging tables (stg_*).

Staging rules (this is how real ETL staging works):
  * EVERY column is TEXT. No casting here, so bad values (e.g. 'abc' in price)
    load fine and are caught later by the checks, not rejected by the loader.
  * Empty CSV cells become NULL.
  * Tables are dropped and recreated, so re-running is always safe.
  * Plain (non-unique) indexes on key columns, only to make the join checks fast.
    They do NOT block duplicates.
  * Every table is reconciled: rows in CSV (counted independently with the csv
    module) must equal rows loaded. A mismatch stops the pipeline.
  * Results are saved in table stg_load_log.

Run from the project root:
    python -m src.staging.load_staging
"""
import argparse
import csv
import sqlite3
from datetime import datetime, timezone

import pandas as pd

from src.config import load_config
from src.injection.inject_defects import FILES

INDEXES = {
    "orders":      ["order_id", "customer_id"],
    "customers":   ["customer_id"],
    "order_items": ["order_id", "product_id", "seller_id"],
    "payments":    ["order_id"],
    "reviews":     ["order_id"],
    "products":    ["product_id"],
    "sellers":     ["seller_id"],
}
CHUNK = 50_000


def count_csv_rows(path):
    """Independent row count (handles multi-line quoted fields), header excluded."""
    with open(path, newline="", encoding="utf-8") as f:
        return sum(1 for _ in csv.reader(f)) - 1


def load_table(con, key, csv_path):
    table = f"stg_{key}"
    con.execute(f"DROP TABLE IF EXISTS {table}")
    loaded = 0
    for chunk in pd.read_csv(csv_path, dtype=str, keep_default_na=False,
                             encoding="utf-8", chunksize=CHUNK):
        chunk = chunk.replace("", None)  # empty cell -> NULL
        chunk.to_sql(table, con, if_exists="append", index=False,
                     dtype={c: "TEXT" for c in chunk.columns})
        loaded += len(chunk)
    for col in INDEXES.get(key, []):
        con.execute(f"CREATE INDEX idx_{table}_{col} ON {table}({col})")
    return table, loaded


def load_all(injected_dir, db_path):
    db_path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(db_path)
    log = []
    for key, fname in FILES.items():
        src = injected_dir / fname
        expected = count_csv_rows(src)
        table, loaded = load_table(con, key, src)
        log.append({"table": table, "source_file": fname, "csv_rows": expected,
                    "loaded_rows": loaded, "status": "OK" if expected == loaded else "MISMATCH",
                    "loaded_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds")})
    con.execute("DROP TABLE IF EXISTS stg_load_log")
    pd.DataFrame(log).to_sql("stg_load_log", con, index=False)
    con.commit()
    con.close()
    return log


def main():
    cfg = load_config()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--injected", default=cfg["paths"]["injected"])
    ap.add_argument("--db", default=cfg["paths"]["db"])
    a = ap.parse_args()

    from pathlib import Path
    log = load_all(Path(a.injected), Path(a.db))
    print(f"{'table':26}{'csv_rows':>10}{'loaded':>10}  status")
    for r in log:
        print(f"{r['table']:26}{r['csv_rows']:>10}{r['loaded_rows']:>10}  {r['status']}")
    bad = [r for r in log if r["status"] != "OK"]
    if bad:
        raise SystemExit(f"Row count mismatch in: {[r['table'] for r in bad]}")
    print(f"\nAll tables loaded -> {a.db}")


if __name__ == "__main__":
    main()
