"""Loads data/injected/*.csv into stg_* tables. ALL columns TEXT (no casting here),
so bad values like text-in-price actually load. Logs row counts per table.
"""
