"""Runs every .sql file against a schema (stg_ or tgt_), writes findings
(check_name, table, row_key, reason) to a findings table + JSON.
Same code runs on staging (expect defects) and target (expect 0).
"""
