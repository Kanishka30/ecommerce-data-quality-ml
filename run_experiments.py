import argparse, shutil, subprocess, sys
from pathlib import Path

OUT = Path("reports/output")
STEPS = [
    ["-m", "src.injection.inject_defects", "--seed", "{seed}", "--rate", "{rate}"],
    ["-m", "src.staging.load_staging"],
    ["-m", "src.checks.run_checks", "--stage", "staging"],
    ["-m", "src.etl.build_target"],
    ["-m", "src.checks.run_checks", "--stage", "target"],
    ["-m", "src.etl.reconcile"],
]
MODEL = [["-m", "analytics.compare_dirty_vs_clean"]]
REPORT = [["-m", "reports.generate_report"]]
KEEP = ["injection_manifest.json", "checks_staging.json", "checks_target.json",
        "reconciliation.json", "report.html", "analytics/dirty_vs_clean.json"]


def run(args, **fmt):
    cmd = [sys.executable] + [a.format(**fmt) for a in args]
    print(">>", " ".join(cmd), flush=True)
    subprocess.run(cmd, check=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rates", nargs="+", default=["0.001", "0.01", "0.05", "0.10"])
    ap.add_argument("--seeds", nargs="+", default=["1", "2", "3", "4", "5"])
    ap.add_argument("--no-model", action="store_true")
    a = ap.parse_args()
    for rate in a.rates:
        for seed in a.seeds:
            dest = Path("runs") / f"seed{seed}_rate{rate}"
            if (dest / "report.html").exists():
                print("skip (already done):", dest); continue
            steps = STEPS + ([] if a.no_model else MODEL) + REPORT
            for s in steps:
                run(s, seed=seed, rate=rate)
            dest.mkdir(parents=True, exist_ok=True)
            for f in KEEP:
                src = OUT / f
                if src.exists():
                    shutil.copy(src, dest / Path(f).name)
                else:
                    print("   (missing, not copied):", src)
            print("saved", dest, flush=True)


if __name__ == "__main__":
    main()
