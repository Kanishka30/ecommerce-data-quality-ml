"""Step 8c: does validation actually help?  Same model, two training sets, ONE honest test set.

  clean model : trained on the validated target tables (tgt_)
  dirty model : trained on the raw staging tables (stg_), i.e. with the planted defects still in
  Both are scored on the SAME test set: the newest 20% of orders from the clean target.

Repeated with 3 random seeds, so a difference can be told apart from noise.
The effect grows with the share of defective rows: re-run the pipeline with a higher
`--rate` (e.g. 0.05) to see it clearly.

Output: reports/output/analytics/dirty_vs_clean.json

Run from the project root:
    python -m analytics.compare_dirty_vs_clean
"""
import argparse
import json

import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import average_precision_score, roc_auc_score

from analytics.features import FEATURES, TARGET, build_features
from analytics.train_model import pipeline, time_split
from src.config import load_config

SEEDS = [0, 1, 2]


def fit_score(train, test, seed):
    model = HistGradientBoostingClassifier(max_iter=300, learning_rate=0.08, early_stopping=True,
                                           n_iter_no_change=20, random_state=seed)
    pipe = pipeline(model).fit(train[FEATURES], train[TARGET])
    p = pipe.predict_proba(test[FEATURES])[:, 1]
    return roc_auc_score(test[TARGET], p), average_precision_score(test[TARGET], p)


def main():
    cfg = load_config()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--db", default=cfg["paths"]["db"])
    ap.add_argument("--manifest", default=cfg["paths"]["reports"] / "injection_manifest.json")
    ap.add_argument("--out", default=cfg["paths"]["reports"] / "analytics")
    a = ap.parse_args()

    clean = build_features(a.db, "tgt_")
    dirty = build_features(a.db, "stg_")
    clean_train, _, test = time_split(clean)
    cutoff = clean_train.purchase_ts.max()
    train_clean = clean[clean.purchase_ts <= cutoff]
    train_dirty = dirty[dirty.purchase_ts <= cutoff]          # same time window, defects included

    planted = {e["key"].split("|")[0] for e in json.load(open(a.manifest, encoding="utf-8"))["entries"]}
    bad_rows = int(train_dirty.order_id.isin(planted).sum())
    dup_rows = int(train_dirty.order_id.duplicated().sum())

    res = {"clean": [], "dirty": []}
    for seed in SEEDS:
        res["clean"].append(fit_score(train_clean, test, seed))
        res["dirty"].append(fit_score(train_dirty, test, seed))
        print(f"seed {seed}: clean PR-AUC {res['clean'][-1][1]:.4f} | dirty PR-AUC {res['dirty'][-1][1]:.4f}")

    def summary(rows, label, n):
        arr = np.array(rows)
        return {"label": label, "train_rows": n,
                "roc_auc": float(arr[:, 0].mean()), "roc_auc_std": float(arr[:, 0].std()),
                "pr_auc": float(arr[:, 1].mean()), "pr_auc_std": float(arr[:, 1].std())}

    c = summary(res["clean"], "Validated target data", len(train_clean))
    d = summary(res["dirty"], "Raw staging data (defects left in)", len(train_dirty))
    delta = c["pr_auc"] - d["pr_auc"]
    noise = 2 * max(c["pr_auc_std"], d["pr_auc_std"], 0.001)
    out = {"clean": c, "dirty": d, "seeds": SEEDS, "test_rows": len(test),
           "dirty_defective_rows": bad_rows, "dirty_duplicate_rows": dup_rows,
           "dirty_defective_share": bad_rows / max(len(train_dirty), 1),
           "delta_pr_auc": delta, "delta_roc_auc": c["roc_auc"] - d["roc_auc"],
           "within_noise": abs(delta) <= noise}
    from pathlib import Path
    Path(a.out).mkdir(parents=True, exist_ok=True)
    (Path(a.out) / "dirty_vs_clean.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(f"\nPR-AUC clean {c['pr_auc']:.4f} vs dirty {d['pr_auc']:.4f} (difference {delta:+.4f}, "
          f"{'within noise' if out['within_noise'] else 'larger than noise'}); "
          f"{out['dirty_defective_share']:.2%} of dirty training rows were planted defects")


if __name__ == "__main__":
    main()
