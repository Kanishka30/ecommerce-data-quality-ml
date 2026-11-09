"""Loads config.yaml and gives absolute paths.

Usage:
    from src.config import load_config
    cfg = load_config()
    cfg["paths"]["raw"]     # <project>/data/raw
    cfg["injection"]["rate"]
"""
from pathlib import Path

import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def load_config():
    with open(PROJECT_ROOT / "config.yaml", encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    paths = {k: PROJECT_ROOT / v for k, v in cfg["paths"].items()}
    return {"paths": paths, "injection": cfg["injection"]}
