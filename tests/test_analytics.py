"""Tests for the analytics code (Component 4): no leakage, honest splitting, clean inputs."""
import json

import pandas as pd
import pytest

from analytics.features import CATEGORICAL, FEATURES, LEAKY, NUMERIC, TARGET, build_features
from analytics.train_model import best_threshold, time_split


@pytest.fixture(scope="module")
def features(cfg, pipeline):
    return build_features(cfg["paths"]["db"], "tgt_")


def test_features_contain_no_leaky_columns():
    assert not set(FEATURES) & LEAKY, "a column that is only known after delivery is used as an input"
    assert TARGET not in FEATURES
    assert not any(word in f for f in FEATURES for word in ("review", "delivered", "carrier"))


def test_feature_lists_are_consistent():
    assert FEATURES == NUMERIC + CATEGORICAL
    assert len(FEATURES) == len(set(FEATURES))


def test_time_split_is_ordered_and_does_not_overlap():
    df = pd.DataFrame({"purchase_ts": pd.date_range("2017-01-01", periods=1000, freq="h")})
    tr, va, te = time_split(df)
    assert len(tr) + len(va) + len(te) == len(df)
    assert tr.purchase_ts.max() < va.purchase_ts.min() <= va.purchase_ts.max() < te.purchase_ts.min()
    assert 0.15 <= len(te) / len(df) <= 0.25


def test_best_threshold_separates_a_perfect_ranking():
    import numpy as np
    y = np.array([0, 0, 0, 0, 1, 1]); p = np.array([.1, .2, .15, .3, .8, .9])
    thr = best_threshold(y, p)
    assert ((p >= thr).astype(int) == y).all()


def test_model_table_comes_from_validated_data(features):
    assert features.order_id.is_unique, "duplicate orders reached the modelling table"
    assert set(features[TARGET].unique()) <= {0, 1}
    assert (features.price.dropna() >= 0).all() and (features.freight.dropna() >= 0).all()
    assert (features.delivery_days > 0).all(), "delivered before purchase reached the modelling table"


def test_best_model_beats_guessing_if_trained(cfg):
    path = cfg["paths"]["reports"] / "analytics" / "metrics.json"
    if not path.exists():
        pytest.skip("model not trained yet (python -m analytics.train_model)")
    m = json.load(open(path, encoding="utf-8"))
    best = next(r for r in m["models"] if r["name"] == m["best"])
    assert best["roc_auc"] > 0.5, "the best model is no better than guessing"
    assert best["pr_auc"] > m["split"]["test_late_rate"], "PR-AUC does not beat the late rate"
