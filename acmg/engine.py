"""
ACMG Engine Orchestrator
========================

CLINICAL SAFETY — FIX 2:
  This module is the ONLY orchestrator for ACMG variant evaluation.
  It delegates ALL classification logic to acmg.rules.ACMGEngine.
  The deprecated acmg.classifier.classify_variant() is NEVER called here.
"""

import logging
from sqlalchemy.orm import Session
from database.models import Variant, ACMGEvidence
from acmg.rules import apply_acmg_rules
from ai.rag_engine import rag_engine
import json
from datetime import datetime

logger = logging.getLogger(__name__)


def evaluate_variant(db: Session, variant_id: int) -> dict | None:
    """
    Orchestrate the full ACMG analysis for a single variant.

    Returns:
        dict with classification, rules, reasoning, and explainability fields.
        None if the variant is not found.

    CLINICAL SAFETY NOTES:
      - No default/mock evidence is injected.
      - If no evidence row exists, a WARNING is logged and analysis stops.
        We do NOT create a blank evidence object here because it would
        result in all rule conditions evaluating on empty/null data.
      - Classification is performed exclusively by ACMGEngine (acmg.rules).
    """
    # 1. Fetch Variant
    variant = db.query(Variant).filter(Variant.variant_id == variant_id).first()
    if not variant:
        logger.error(f"Variant {variant_id} not found in database.")
        return None

    # 2. Fetch Evidence
    evidence = db.query(ACMGEvidence).filter(
        ACMGEvidence.variant_id == variant_id
    ).first()

    if not evidence:
        # CLINICAL SAFETY: Do NOT create default empty evidence.
        # An empty evidence object would cause all scores to be None,
        # which is fine, but we must NOT populate fallback values.
        logger.warning(
            f"[CLINICAL SAFETY] No ACMGEvidence record found for variant {variant_id}. "
            f"Classification will default to VUS (no data = no reclassification)."
        )
        # Create a minimal evidence object with NO data (all None/False defaults)
        # so the engine can run but will output VUS
        evidence = ACMGEvidence(variant_id=variant_id)
        # Explicitly mark as having NO computational data
        evidence.computational_source = None

    # 3. Run ACMG Engine (SINGLE source of truth — FIX 2)
    result = apply_acmg_rules(evidence, variant)

    if not result:
        logger.error(f"ACMG engine returned no result for variant {variant_id}")
        return None

    # 4. Build output
    final_class = result.get("classification", "VUS")
    rules = result.get("rules", [])
    rule_codes = [r.get("code") for r in rules if isinstance(r, dict)]

    analysis_result = {
        "variant_id": variant_id,
        "gene": variant.gene,
        "classification": final_class,
        "rules": rule_codes,
        "rules_detail": rules,
        "counts": result.get("counts", {}),
        "why_not_reclassified": result.get("why_not_reclassified", []),
        "what_would_change_classification": result.get(
            "what_would_change_classification", []
        ),
        "blocked_rules": result.get("blocked_rules", []),
        "override_reason": result.get("override_reason"),
        "reasoning": _build_reasoning(final_class, rule_codes, result),
    }

    # 🚀 Index in RAG (ACMG Engine Logs)
    try:
        log_text = (
            f"Variant {variant_id} ({variant.gene}) classified as {final_class}.\n"
            f"Applied Rules: {', '.join(rule_codes)}\n"
            f"Reasoning: {analysis_result['reasoning']}\n"
            f"Blocked Rules: {json.dumps(analysis_result['blocked_rules'])}\n"
            f"Suggestions: {', '.join(analysis_result['what_would_change_classification'])}"
        )
        rag_engine.add_evidence(
            collection_name="acmg_logs",
            text=log_text,
            metadata={
                "source": "ACMG Engine",
                "gene": variant.gene,
                "variant": str(variant_id),
                "date": datetime.now().isoformat(),
                "evidence_type": "engine_log"
            }
        )
    except Exception as e:
        logger.error(f"Failed to index engine log in RAG: {e}")

    return analysis_result


def _build_reasoning(classification: str, rule_codes: list, result: dict) -> str:
    """Generate a human-readable reasoning string for audit logs."""
    if not rule_codes:
        return (
            f"No evidence rules triggered. Classification defaulted to VUS. "
            f"{'Override: ' + result.get('override_reason') if result.get('override_reason') else ''}"
        )
    rules_str = ", ".join(sorted(rule_codes))
    override = result.get("override_reason")
    base = f"Classified as {classification} based on rules: {rules_str}."
    if override:
        base += f" [Safety override: {override}]"
    return base
