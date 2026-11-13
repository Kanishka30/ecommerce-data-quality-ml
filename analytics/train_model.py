"""Step 8b: train and evaluate models that predict LATE DELIVERY from validated (target) data.

Split by TIME (never random): oldest 65% of orders train, next 15% validate, newest 20% test.
The decision threshold is chosen on the validation set only; the test set is touched once.

Metrics (late orders are the minority class, so accuracy would be misleading):
  ROC-AUC  how well late orders are ranked above on-time ones (0.5 = guessing)
  PR-AUC   precision-recall area (a guessing model scores the late rate)
  precision / recall / F1 at the chosen threshold, plus the confusion matrix

Output: reports/output/analytics/metrics.json, roc_pr.png, importance.png, model.joblib

Run from the project root:
    python -m analytics.train_model
"""
import argparse
import json
import time

import joblib
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.dummy import DummyClassifier
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.inspection import permutation_importance
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (average_precision_score, precision_recall_curve, roc_auc_score,
                             roc_curve)
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from analytics import plotstyle
from analytics.features import CATEGORICAL, FEATURES, NUMERIC, TARGET, build_features
from src.config import load_config

SEED = 42


def make_preprocessor():
    num = Pipeline([("impute", SimpleImputer(strategy="median")), ("scale", StandardScaler())])
    cat = Pipeline([("impute", SimpleImputer(strategy="constant", fill_value="missing")),
                    ("onehot", OneHotEncoder(handle_unknown="infrequent_if_exist",
                                             min_frequency=100, sparse_output=False))])
    return ColumnTransformer([("num", num, NUMERIC), ("cat", cat, CATEGORICAL)])


def make_models(seed=SEED):
    return {
        "Baseline (always the base rate)": DummyClassifier(strategy="prior"),
        "Logistic regression": LogisticRegression(max_iter=2000, class_weight="balanced"),
        "Random forest": RandomForestClassifier(n_estimators=200, min_samples_leaf=20, max_features="sqrt",
                                                class_weight="balanced_subsample", n_jobs=-1, random_state=seed),
        "Gradient boosting": HistGradientBoostingClassifier(max_iter=300, learning_rate=0.08, early_stopping=True,
                                                            n_iter_no_change=20, random_state=seed),
    }


def pipeline(model):
    return Pipeline([("prep", make_preprocessor()), ("model", model)])


def time_split(df, val_frac=0.15, test_frac=0.20):
    n = len(df)
    i_val, i_test = int(n * (1 - val_frac - test_frac)), int(n * (1 - test_frac))
    return df.iloc[:i_val], df.iloc[i_val:i_test], df.iloc[i_test:]   # df is sorted by purchase time


def best_threshold(y, p):
    prec, rec, thr = precision_recall_curve(y, p)
    f1 = 2 * prec[:-1] * rec[:-1] / np.clip(prec[:-1] + rec[:-1], 1e-12, None)
    return float(thr[int(np.argmax(f1))]) if len(thr) else 0.5


def score(y, p, thr):
    pred = (p >= thr).astype(int)
    tp, fp = int(((pred == 1) & (y == 1)).sum()), int(((pred == 1) & (y == 0)).sum())
    fn, tn = int(((pred == 0) & (y == 1)).sum()), int(((pred == 0) & (y == 0)).sum())
    prec = tp / (tp + fp) if tp + fp else 0.0
    rec = tp / (tp + fn) if tp + fn else 0.0
    return {"roc_auc": float(roc_auc_score(y, p)), "pr_auc": float(average_precision_score(y, p)),
            "threshold": thr, "precision": prec, "recall": rec,
            "f1": 2 * prec * rec / (prec + rec) if prec + rec else 0.0,
            "tp": tp, "fp": fp, "fn": fn, "tn": tn}


def main():
    cfg = load_config()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--db", default=cfg["paths"]["db"])
    ap.add_argument("--out", default=cfg["paths"]["reports"] / "analytics")
    a = ap.parse_args()
    out = __import__("pathlib").Path(a.out)
    out.mkdir(parents=True, exist_ok=True)

    df = build_features(a.db, "tgt_")
    tr, va, te = time_split(df)
    print(f"{len(df):,} delivered orders | late rate {df[TARGET].mean():.2%}")
    print(f"train {len(tr):,} (to {tr.purchase_ts.max():%Y-%m-%d}) | validation {len(va):,} | "
          f"test {len(te):,} (from {te.purchase_ts.min():%Y-%m-%d})")

    results, fitted, test_proba = [], {}, {}
    for name, model in make_models().items():
        t0 = time.time()
        pipe = pipeline(model).fit(tr[FEATURES], tr[TARGET])
        secs = time.time() - t0
        thr = best_threshold(va[TARGET].to_numpy(), pipe.predict_proba(va[FEATURES])[:, 1])
        p_test = pipe.predict_proba(te[FEATURES])[:, 1]
        r = {"name": name, "fit_seconds": round(secs, 1), **score(te[TARGET].to_numpy(), p_test, thr)}
        # validation score used to pick the winner (the test set is never used for choosing)
        r["val_pr_auc"] = float(average_precision_score(va[TARGET], pipe.predict_proba(va[FEATURES])[:, 1]))
        results.append(r); fitted[name] = pipe; test_proba[name] = p_test
        print(f"  {name:34} ROC-AUC {r['roc_auc']:.3f}  PR-AUC {r['pr_auc']:.3f}  "
              f"P {r['precision']:.2f}  R {r['recall']:.2f}  F1 {r['f1']:.2f}  ({secs:.0f}s)")

    best = max((r for r in results if not r["name"].startswith("Baseline")), key=lambda r: r["val_pr_auc"])["name"]
    print(f"\nbest model (by validation PR-AUC): {best}")

    # ---- which inputs matter most (permutation importance on a test sample, scored by PR-AUC)
    sample = te.sample(min(20000, len(te)), random_state=SEED)
    imp = permutation_importance(fitted[best], sample[FEATURES], sample[TARGET], scoring="average_precision",
                                 n_repeats=3, random_state=SEED, n_jobs=1)
    importance = sorted(({"feature": f, "drop": float(m)} for f, m in zip(FEATURES, imp.importances_mean)),
                        key=lambda d: -d["drop"])

    # ---- charts
    plotstyle.apply()
    import matplotlib.pyplot as plt
    y = te[TARGET].to_numpy()
    fig, axes = plt.subplots(1, 2, figsize=(10.5, 4.2))
    for i, (name, p) in enumerate(test_proba.items()):
        base = name.startswith("Baseline")
        col = plotstyle.GRAY if base else plotstyle.SERIES[(i - 1) % 3]
        fpr, tpr, _ = roc_curve(y, p); pr, rc, _ = precision_recall_curve(y, p)
        axes[0].plot(fpr, tpr, color=col, ls="--" if base else "-", lw=1.5 if base else 2, label=name)
        if not base:
            axes[1].plot(rc, pr, color=col, label=name)
    axes[1].axhline(y.mean(), color=plotstyle.GRAY, ls="--", lw=1.5, label="Baseline (late rate)")
    axes[0].set(title="ROC curve (test set)", xlabel="False positive rate", ylabel="True positive rate")
    axes[1].set(title="Precision-recall (test set)", xlabel="Recall", ylabel="Precision", ylim=(0, 1.02))
    axes[0].legend(loc="lower right", fontsize=8); axes[1].legend(loc="upper right", fontsize=8)
    plotstyle.save(fig, out / "roc_pr.png")

    top = importance[:10][::-1]
    fig, ax = plt.subplots(figsize=(7.5, 4.2))
    ax.barh([d["feature"] for d in top], [d["drop"] for d in top], color=plotstyle.BLUE, height=0.55)
    ax.set(title=f"What drives late-delivery predictions ({best})", xlabel="Drop in PR-AUC when the feature is shuffled")
    ax.grid(axis="y", visible=False)
    plotstyle.save(fig, out / "importance.png")

    joblib.dump(fitted[best], out / "model.joblib")
    metrics = {"target": "late = delivered on a later date than promised", "best": best,
               "n_orders": len(df), "late_rate": float(df[TARGET].mean()),
               "split": {"train": len(tr), "validation": len(va), "test": len(te),
                         "train_until": f"{tr.purchase_ts.max():%Y-%m-%d}",
                         "test_from": f"{te.purchase_ts.min():%Y-%m-%d}",
                         "test_late_rate": float(te[TARGET].mean())},
               "features": FEATURES, "models": results, "importance": importance[:10]}
    (out / "metrics.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    print(f"saved -> {out}")


if __name__ == "__main__":
    main()
