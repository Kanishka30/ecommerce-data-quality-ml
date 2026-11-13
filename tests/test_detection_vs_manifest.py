"""Can the framework detect problems automatically? (the thesis question)

Compares what the checks FOUND with what the injector PLANTED (injection_manifest.json).
"""
import pytest

from src.checks.detection import DEFECT_TO_CHECK


def test_manifest_has_every_defect_type(manifest):
    assert manifest["seed"] is not None
    assert set(manifest["defect_counts"]) == set(DEFECT_TO_CHECK), "a defect type was not injected"
    assert all(n > 0 for n in manifest["defect_counts"].values())


@pytest.mark.parametrize("defect", list(DEFECT_TO_CHECK))
def test_every_planted_defect_is_detected(detection, defect):
    r = detection[defect]
    assert r["missed"] == 0, (f"{defect}: {r['missed']} of {r['injected']} planted rows were NOT flagged "
                              f"by '{r['check']}'")


@pytest.mark.parametrize("defect", list(DEFECT_TO_CHECK))
def test_no_false_alarms(detection, defect):
    r = detection[defect]
    assert r["extra"] == 0, (f"{defect}: '{r['check']}' also flagged {r['extra']} rows that were not "
                             f"planted (natural problems or false alarms)")


def test_overall_detection_rate_is_100_percent(detection):
    injected = sum(r["injected"] for r in detection.values())
    caught = sum(r["caught"] for r in detection.values())
    assert injected > 0
    assert caught == injected, f"detection rate {caught}/{injected}"
