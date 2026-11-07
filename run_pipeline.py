"""Orchestrator. Runs every step in order. One command = whole project.

Steps:
 1 inject_defects      raw CSV -> data/injected + injection_manifest.json
 2 load_staging        injected CSV -> staging tables (all TEXT)
 3 run_checks          SQL checks on staging -> defect_findings table
 4 build_target        quarantine bad rows, dedupe, cast types -> target tables
 5 recheck_target      same checks on target (must be 0)
 6 reconcile           row-count / sum equations
 7 pytest              pass/fail results
 8 generate_report     HTML report
Args: --seed N (replay a run)
"""
