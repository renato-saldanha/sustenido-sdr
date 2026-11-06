"""Catalog handler (PRD §6 F06): product, price, promotion and availability facts.

Nothing is imported here on purpose: the `check` command imports `sustenido_sdr.catalog.checks`
only to register the start-up check, and pandas and the vector store must stay out of that
import. Each module is imported by whoever needs it (`sustenido_sdr.catalog.service`, ...).
"""
