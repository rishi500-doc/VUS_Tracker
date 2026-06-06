"""
DEPRECATED — classify_variant() is no longer supported.

CLINICAL SAFETY — FIX 2:
  There must be ONE classification engine only.
  This module previously contained a legacy counter-based classifier that
  could produce results inconsistent with ACMGEngine.

  ALL classification must go through:
    acmg.rules.apply_acmg_rules(evidence, variant)

  Calling classify_variant() will raise a RuntimeError to prevent
  silent divergence between classification paths.
"""

import logging

logger = logging.getLogger(__name__)


def classify_variant(*args, **kwargs):
    """
    DEPRECATED — DO NOT CALL.

    This function was the legacy classification path. It has been removed
    to prevent dual-engine divergence which is clinically unsafe.

    Use: acmg.rules.apply_acmg_rules(evidence, variant)
    """
    raise RuntimeError(
        "[CLINICAL SAFETY] classify_variant() is deprecated and must not be called. "
        "Use acmg.rules.apply_acmg_rules(evidence, variant) exclusively. "
        "Having two classification engines can produce conflicting results, "
        "which violates ACMG/ClinGen standards."
    )
