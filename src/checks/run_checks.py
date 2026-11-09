"""Step 3 of the pipeline: run every SQL check and store the findings.

The SAME sql files run on both stages:
    staging  (stg_ tables) -> expected to FIND the defects
    target   (tgt_ tables) -> expected to find 0 errors

Findings are written to table dq_findings (one row per bad record) and a small
summary to reports/output/checks_<stage>.json.

Run from the project root:
    python -m src.checks.run_checks                  # staging
    python -m src.checks.run_checks --stage target
"""
import argparse
import json
import re
import sqlite3
from pathlib import Path

from src.config import load_config

SQL_DIR = Path(__file__).parent
PREFIX = {"staging": "stg_", "target": "tgt_"}
HEADER = re.compile(r"^--\s*check:\s*(\w+)\s*\|\s*(error|warning)\s*\|\s*(\w+)\s*$")


def parse_checks():
    """Return [{name, severity, table, sql, file}] from all NN_*.sql files, in order."""
    checks = []
    for f in sorted(SQL_DIR.glob("[0-9][0-9]_*.sql")):
        current = None
        for line in f.read_text(encoding="utf-8").splitlines():
            m = HEADER.match(line.strip())
            if m:
                current = {"name": m[1], "severity": m[2], "table": m[3], "sql": "", "file": f.name}
                checks.append(current)
            elif current is not None:
                current["sql"] += line + "\n"
    for c in checks:
        c["sql"] = c["sql"].strip().rstrip(";")
    return checks


def run(db_path, stage="staging"):
    prefix = PREFIX[stage]
    con = sqlite3.connect(db_path)
    con.execute("""CREATE TABLE IF NOT EXISTS dq_findings (
        stage TEXT, check_name TEXT, severity TEXT, table_name TEXT,
        row_key TEXT, detail TEXT)""")
    con.execute("DELETE FROM dq_findings WHERE stage = ?", (stage,))
    summary = []
    for c in parse_checks():
        rows = con.execute(c["sql"].replace("{p}", prefix)).fetchall()
        con.executemany(
            "INSERT INTO dq_findings VALUES (?,?,?,?,?,?)",
            [(stage, c["name"], c["severity"], c["table"], str(k), d) for k, d in rows])
        summary.append({"check": c["name"], "severity": c["severity"],
                        "table": c["table"], "file": c["file"], "findings": len(rows)})
    con.commit()
    con.close()
    return summary


def main():
    cfg = load_config()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--stage", choices=PREFIX, default="staging")
    ap.add_argument("--db", default=cfg["paths"]["db"])
    ap.add_argument("--manifest", default=cfg["paths"]["reports"] / "injection_manifest.json")
    a = ap.parse_args()

    summary = run(a.db, a.stage)
    out = cfg["paths"]["reports"] / f"checks_{a.stage}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(summary, indent=2), encoding="utf-8")

    print(f"STAGE: {a.stage}")
    print(f"{'check':34}{'severity':>9}{'table':>13}{'findings':>10}")
    for s in summary:
        print(f"{s['check']:34}{s['severity']:>9}{s['table']:>13}{s['findings']:>10}")
    errors = sum(s["findings"] for s in summary if s["severity"] == "error")
    warns = sum(s["findings"] for s in summary if s["severity"] == "warning")
    print(f"\nTotal: {errors} error findings, {warns} warning findings")

    if a.stage == "staging" and Path(a.manifest).exists():
        from src.checks.detection import evaluate, print_report
        print_report(evaluate(a.db, a.manifest))


if __name__ == "__main__":
    main()
