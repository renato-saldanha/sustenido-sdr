"""Data layer (PRD §6 F02): load, clean and query the 6 CSVs with exact lookups.

Nothing is imported here on purpose: pandas is heavy and the CLI only registers the start-up
check, so each module is imported by whoever needs it (`sustenido_sdr.data.store`, ...).
"""
