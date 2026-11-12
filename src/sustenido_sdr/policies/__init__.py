"""Policies manual and vector index (F03).

Importing this package registers nothing and loads neither `pypdf` nor the vector store: the
`check` command imports it just to register the startup checks, inside the 10 s of the F01.
"""

from sustenido_sdr.policies.checks import (
    PolicyResources,
    policy_startup_checks,
    register_policy_checks,
)
from sustenido_sdr.policies.extraction import PolicyManualError, extract_pdf_pages
from sustenido_sdr.policies.index import (
    EmbeddingError,
    EmbeddingKeyRejectedError,
    EmbeddingModelError,
    EmbeddingUnavailableError,
    PolicyIndex,
    PolicyPassage,
    build_policy_index,
)
from sustenido_sdr.policies.manual import (
    PolicyChunk,
    PolicyManual,
    load_policy_manual,
    parse_policy_manual,
)
from sustenido_sdr.policies.tables import (
    BusinessHoursRow,
    CompanyData,
    PaymentMethodRow,
    ShippingOptionRow,
)

__all__ = [
    "BusinessHoursRow",
    "CompanyData",
    "EmbeddingError",
    "EmbeddingKeyRejectedError",
    "EmbeddingModelError",
    "EmbeddingUnavailableError",
    "PaymentMethodRow",
    "PolicyChunk",
    "PolicyIndex",
    "PolicyManual",
    "PolicyManualError",
    "PolicyPassage",
    "PolicyResources",
    "ShippingOptionRow",
    "build_policy_index",
    "extract_pdf_pages",
    "load_policy_manual",
    "parse_policy_manual",
    "policy_startup_checks",
    "register_policy_checks",
]
