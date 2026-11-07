"""Equations that must hold:
 raw_rows + injected_dups == staging_rows
 staging_rows == target_rows + quarantined_rows + removed_dups
 SUM(price) staging(valid) == SUM(price) target
"""
