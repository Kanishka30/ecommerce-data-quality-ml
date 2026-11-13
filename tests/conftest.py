"""Shared pytest setup.

Two ways to run:
    pytest                      test the outputs of the LAST pipeline run (fast, read-only)
    pytest --fresh              run the whole pipeline first with NEW random defects, then test
    pytest --fresh --seed 42    same, but replayable (same defects every time)

For an HTML test report:
    pytest --html=reports/output/pytest_report.html --self-contained-html
"""
import json
import sqlite3
from pathlib import Path

import pytest

from src.config import load_config


def pytest_addoption(parser):
    parser.addoption("--fresh", action="store_true",
                     help="run the whole pipeline (new random defects) before testing")
    parser.addoption("--seed", type=int, default=None, help="seed for --fresh (default: random)")
    parser.addoption("--rate", type=float, default=None, help="defect rate for --fresh")


@pytest.fixture(scope="session")
def cfg():
    return load_config()


@pytest.fixture(scope="session", autouse=True)
def pipeline(request, cfg):
    """With --fresh: inject -> staging -> checks -> target -> re-check. Always: verify outputs exist."""
    paths = cfg["paths"]
    manifest_path = paths["reports"] / "injection_manifest.json"
    if request.config.getoption("--fresh"):
        from src.checks.run_checks import run as run_checks
        from src.etl.build_target import build
        from src.injection.inject_defects import inject
        from src.staging.load_staging import load_all

        seed = request.config.getoption("--seed")
        rate = request.config.getoption("--rate") or cfg["injection"]["rate"]
        inject(paths["raw"], paths["injected"], manifest_path, seed=seed, rate=rate)
        load_all(paths["injected"], paths["db"])
        build(paths["db"])
        run_checks(paths["db"], "target")
    if not Path(paths["db"]).exists() or not manifest_path.exists():
        pytest.exit("No pipeline output found. Run the pipeline first, or use: pytest --fresh", returncode=2)


@pytest.fixture(scope="session")
def db(cfg, pipeline):
    con = sqlite3.connect(f"file:{cfg['paths']['db']}?mode=ro", uri=True)
    con.execute("PRAGMA cache_size = -262144")   # keep up to 256 MB of pages in memory between tests
    yield con
    con.close()


@pytest.fixture(scope="session")
def live(db):
    """Runs a check's SQL LIVE on a stage prefix ('stg_' or 'tgt_'). The database is read-only
    during the session, so each (check, stage) pair is executed once and shared by all tests."""
    cache = {}

    def run(check, prefix):
        key = (check["name"], prefix)
        if key not in cache:
            cur = db.execute(check["sql"].replace("{p}", prefix))
            cache[key] = (len(cur.description), cur.fetchall())
        return cache[key]
    return run


@pytest.fixture(scope="session")
def manifest(cfg, pipeline):
    return json.load(open(cfg["paths"]["reports"] / "injection_manifest.json", encoding="utf-8"))


@pytest.fixture(scope="session")
def detection(cfg, pipeline):
    from src.checks.detection import evaluate
    rows = evaluate(cfg["paths"]["db"], cfg["paths"]["reports"] / "injection_manifest.json")
    return {r["defect"]: r for r in rows}


@pytest.fixture(scope="session")
def recon(cfg, pipeline):
    from src.etl.reconcile import reconcile
    return reconcile(cfg["paths"]["db"], cfg["paths"]["reports"] / "injection_manifest.json")
