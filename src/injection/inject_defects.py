"""Step 1 of the pipeline: raw Olist CSVs -> injected CSVs + injection manifest.

  * data/raw/ is NEVER modified (read-only source of truth).
  * Defects are placed on random rows every run. The seed is logged in the
    manifest, so any run can be replayed with --seed.
  * Output:  data/injected/*.csv   (all 9 files; only orders + order_items change)
             reports/output/injection_manifest.json

Run from the project root:
    python -m src.injection.inject_defects              # random every time
    python -m src.injection.inject_defects --seed 42    # replay a run
    python -m src.injection.inject_defects --rate 0.005 # more defects
"""
import argparse
import json
import secrets
import shutil
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from src.config import load_config
from src.injection.defects import DEFECTS

FILES = {
    "customers":   "olist_customers_dataset.csv",
    "geolocation": "olist_geolocation_dataset.csv",
    "order_items": "olist_order_items_dataset.csv",
    "payments":    "olist_order_payments_dataset.csv",
    "reviews":     "olist_order_reviews_dataset.csv",
    "orders":      "olist_orders_dataset.csv",
    "products":    "olist_products_dataset.csv",
    "sellers":     "olist_sellers_dataset.csv",
    "translation": "product_category_name_translation.csv",
}
CHANGED = ("orders", "order_items")  # only these two are rewritten


def _read(path):
    # dtype=str + keep_default_na=False -> values stay EXACTLY as in the file
    return pd.read_csv(path, dtype=str, keep_default_na=False, encoding="utf-8")


def inject(raw_dir, out_dir, manifest_path, seed=None, rate=0.001):
    raw_dir, out_dir, manifest_path = Path(raw_dir), Path(out_dir), Path(manifest_path)
    missing = [f for f in FILES.values() if not (raw_dir / f).exists()]
    if missing:
        raise FileNotFoundError(f"Missing in {raw_dir}: {missing}")

    seed = seed if seed is not None else secrets.randbelow(2**32)
    rng = np.random.default_rng(seed)

    tables = {t: _read(raw_dir / FILES[t]) for t in ("orders", "order_items", "customers")}
    raw_counts = {t: len(tables[t]) for t in CHANGED}
    used = {t: set() for t in tables}

    entries = []
    for name, func, table in DEFECTS:
        base = max(1, round(rate * raw_counts[table]))
        n = int(rng.integers(max(1, base // 2), base * 3 // 2 + 1))  # random count too
        entries += func(tables, rng, n, used)

    out_dir.mkdir(parents=True, exist_ok=True)
    for t, fname in FILES.items():
        if t in CHANGED:
            tables[t].to_csv(out_dir / fname, index=False, encoding="utf-8")
        else:
            shutil.copy2(raw_dir / fname, out_dir / fname)  # byte-for-byte copy

    manifest = {
        "seed": seed,
        "created_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "rate": rate,
        "defect_counts": dict(Counter(e["defect"] for e in entries)),
        "row_counts": {t: {"raw": raw_counts[t], "injected": len(tables[t])} for t in CHANGED},
        "entries": entries,
    }
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


def main():
    cfg = load_config()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--seed", type=int, default=cfg["injection"]["seed"])
    ap.add_argument("--rate", type=float, default=cfg["injection"]["rate"])
    ap.add_argument("--raw", default=cfg["paths"]["raw"])
    ap.add_argument("--out", default=cfg["paths"]["injected"])
    ap.add_argument("--manifest", default=cfg["paths"]["reports"] / "injection_manifest.json")
    a = ap.parse_args()

    m = inject(a.raw, a.out, a.manifest, a.seed, a.rate)
    print(f"seed = {m['seed']}   (replay with --seed {m['seed']})")
    print(f"{'defect':28}{'injected':>9}")
    for d, c in m["defect_counts"].items():
        print(f"{d:28}{c:>9}")
    for t, c in m["row_counts"].items():
        print(f"rows {t}: raw {c['raw']} -> injected {c['injected']}")
    print(f"manifest -> {a.manifest}")


if __name__ == "__main__":
    main()
