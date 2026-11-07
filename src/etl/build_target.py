"""Staging -> target.
 - duplicates removed
 - rows with findings go to quarantine_* with reject_reason
 - remaining rows cast to proper types -> tgt_* tables
"""
