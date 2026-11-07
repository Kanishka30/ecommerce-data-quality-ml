"""Reads data/raw/*.csv, applies defects randomly (seeded), writes data/injected/*.csv
and reports/output/injection_manifest.json  (seed, defect type, table, row key).
The manifest is the ground truth used later to measure detection rate.
"""
