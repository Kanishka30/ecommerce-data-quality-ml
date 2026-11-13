"""Tests of the SQL checks themselves (Component 2 + 3).

For every one of the 30 checks:
  * the SQL runs on BOTH staging and target and returns the (row_key, detail) contract
  * error checks find 0 rows on the cleaned target
  * error checks that have no planted defect find 0 rows on staging
    (so every error finding on staging is explained by the manifest)
"""
import pytest

from src.checks.detection import DEFECT_TO_CHECK
from src.checks.run_checks import parse_checks

CHECKS = parse_checks()
ERROR_CHECKS = [c for c in CHECKS if c["severity"] == "error"]
UNPLANTED = [c for c in ERROR_CHECKS if c["name"] not in DEFECT_TO_CHECK.values()]


def test_check_catalogue_is_sane():
    names = [c["name"] for c in CHECKS]
    assert len(names) == len(set(names)), "duplicate check names"
    assert len(CHECKS) >= 30
    assert {c["severity"] for c in CHECKS} <= {"error", "warning"}


@pytest.mark.parametrize("check", CHECKS, ids=lambda c: c["name"])
@pytest.mark.parametrize("prefix", ["stg_", "tgt_"])
def test_check_sql_runs_and_returns_key_and_detail(live, check, prefix):
    n_columns, _ = live(check, prefix)
    assert n_columns == 2, "a check must return exactly (row_key, detail)"


@pytest.mark.parametrize("check", ERROR_CHECKS, ids=lambda c: c["name"])
def test_target_has_no_error_findings(live, check):
    """Runs the check LIVE on the target (not the stored findings), so later tampering is caught."""
    _, rows = live(check, "tgt_")
    n = len(rows)
    assert n == 0, f"{n} rows still violate '{check['name']}' in the target"


@pytest.mark.parametrize("check", UNPLANTED, ids=lambda c: c["name"])
def test_staging_has_no_unexplained_error_findings(live, check):
    _, rows = live(check, "stg_")
    n = len(rows)
    assert n == 0, (f"'{check['name']}' found {n} rows on staging but no defect of that kind was "
                    f"planted: a natural problem in the data (investigate, or downgrade to a warning)")
