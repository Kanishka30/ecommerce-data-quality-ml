"""ETL / source-to-target reconciliation (Component 3). One test per group of equations A-H."""
import pytest

TITLES = {"A": "source counts", "B": "injection counts", "C": "conservation",
          "D": "duplicates", "E": "order accounting", "F": "money totals",
          "G": "coverage", "H": "re-check"}


@pytest.mark.parametrize("group", list(TITLES), ids=lambda g: f"{g}-{TITLES[g]}")
def test_reconciliation_group(recon, group):
    items = [r for r in recon if r["group"].startswith(group)]
    assert items, f"no reconciliation checks found for group {group}"
    failed = [r for r in items if r["result"] != "PASS"]
    assert not failed, "\n" + "\n".join(
        f"  {r['check']}: expected {r['expected']}, got {r['actual']}" for r in failed)
