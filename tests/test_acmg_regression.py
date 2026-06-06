"""
ACMG Clinical Safety Regression Tests
======================================

These tests validate the core clinical safety requirements:
  1. BRCA1 nonsense → Pathogenic
  2. SCN3A missense  → VUS (PP2 blocked; missense not confirmed mechanism)
  3. CFTR common variant → Benign (BA1 via high AF)
  4. Fallback-only evidence → VUS (PP3/BP4 blocked)
  5. PP3 + PM2 only → VUS (insufficient to reclassify VUS)

If ANY test fails, stop processing and investigate before deploying.

Run with: python -m pytest tests/test_acmg_regression.py -v
"""

import sys
from unittest.mock import MagicMock


# ── Import the engine under test ─────────────────────────────────────────────
from acmg.rules import ACMGEngine, apply_acmg_rules


# ══════════════════════════════════════════════════════════════════════════════
# Test Fixture Factory
# ══════════════════════════════════════════════════════════════════════════════

def make_evidence(**kwargs):
    """Build a minimal mock ACMGEvidence object preset to safe/neutral defaults."""
    e = MagicMock()
    # Safe defaults — all conditions OFF
    e.is_lof = False
    e.gene_lof_mechanism = False
    e.nmd_predicted = False
    e.in_last_exon = False
    e.region_critical = False
    e.same_aa_change_pathogenic = False
    e.clinvar_stars = 0
    e.assay_supports_pathogenic = False
    e.assay_supports_benign = False
    e.functional_assay_result = "unknown"
    e.max_population_af = None
    e.sift_score = None
    e.polyphen_score = None
    e.revel_score = None
    e.cadd_score = None
    e.mis_z = None
    e.clinvar_classification = None
    e.clinvar_conflict = False
    e.computational_source = None   # Unknown → blocked by default
    e.inheritance = "unknown"
    e.gene_missense_mechanism = False
    
    # SENIOR DEFAULTS
    e.gene_disease_validity = "Definitive" # Default to Definitive for existing tests
    e.denovo_status = "unknown"
    e.in_hotspot = False
    e.in_critical_domain = False
    e.domain_pathogenic_clustering = False
    e.assay_type = "cell-line"
    e.assay_replication = "multiple"
    e.is_inframe_indel = False
    e.is_stoploss = False
    e.constrained_region_affected = False
    # Override with test-specific values
    for k, v in kwargs.items():
        setattr(e, k, v)
    return e


def make_variant(**kwargs):
    """Build a minimal mock Variant object."""
    v = MagicMock()
    v.gene = "UNKNOWN"
    v.variant_type = "missense"
    v.inheritance_pattern = "unknown"
    v.current_classification = "VUS"
    for k, val in kwargs.items():
        setattr(v, k, val)
    return v


# ══════════════════════════════════════════════════════════════════════════════
# TEST 1: BRCA1 nonsense → Pathogenic
# Scenario: Nonsense variant in BRCA1 with NMD predicted.
# Expected: PVS1 VeryStrong → Pathogenic (confirmed LOF mechanism)
# ══════════════════════════════════════════════════════════════════════════════

class TestBRCA1NonsensePathogenic:

    def setup_method(self):
        self.evidence = make_evidence(
            is_lof=True,
            gene_lof_mechanism=True,   # BRCA1 is confirmed LOF gene
            nmd_predicted=True,        # Standard exon → NMD expected
        )
        self.variant = make_variant(
            gene="BRCA1",
            variant_type="nonsense",
            current_classification="VUS",
        )

    def test_classification_is_likely_pathogenic_or_pathogenic(self):
        """
        PVS1 alone = Likely Pathogenic per ACMG 2015 Table 4 note A
        (conservative interpretation used by ClinGen-approved labs).
        With corroborating PS1, it would reach Pathogenic.
        """
        result = apply_acmg_rules(self.evidence, self.variant)
        assert result["classification"] in ("Likely Pathogenic", "Pathogenic"), (
            f"BRCA1 nonsense with NMD should be LP or P. "
            f"Got: {result['classification']}"
        )

    def test_pvs1_is_triggered(self):
        result = apply_acmg_rules(self.evidence, self.variant)
        codes = [r["code"] for r in result["rules"]]
        assert "PVS1" in codes, (
            f"PVS1 must be triggered for confirmed LOF in BRCA1. Triggered: {codes}"
        )

    def test_pvs1_is_very_strong(self):
        result = apply_acmg_rules(self.evidence, self.variant)
        pvs1_rule = next(r for r in result["rules"] if r["code"] == "PVS1")
        assert pvs1_rule["strength"] == "VeryStrong", (
            f"PVS1 should be VeryStrong with NMD predicted. Got: {pvs1_rule['strength']}"
        )

    def test_brca1_pvs1_plus_ps1_is_pathogenic(self):
        """
        PVS1 (VeryStrong) + PS1 (Strong) → Pathogenic per ACMG 2015.
        """
        evidence = make_evidence(
            is_lof=True,
            gene_lof_mechanism=True,
            nmd_predicted=True,
            same_aa_change_pathogenic=True,
            clinvar_stars=2,   # Expert panel confirmed
        )
        variant = make_variant(
            gene="BRCA1",
            variant_type="nonsense",
            current_classification="VUS",
        )
        result = apply_acmg_rules(evidence, variant)
        assert result["classification"] == "Pathogenic", (
            f"BRCA1 PVS1 + PS1 should be Pathogenic. Got: {result['classification']}"
        )


# ══════════════════════════════════════════════════════════════════════════════
# TEST 2: SCN3A missense → VUS
# Scenario: Missense in SCN3A with high mis_z.
# Expected: PP2 BLOCKED (SCN3A not in curated missense-mechanism list) → VUS
# ══════════════════════════════════════════════════════════════════════════════

class TestSCN3AMissenseVUS:

    def setup_method(self):
        self.evidence = make_evidence(
            is_lof=False,
            mis_z=4.5,   # Above threshold but shouldn't matter
            # No computational source — no PP3
        )
        self.variant = make_variant(
            gene="SCN3A",
            variant_type="missense",
            current_classification="VUS",
        )

    def test_classification_is_vus(self):
        result = apply_acmg_rules(self.evidence, self.variant)
        assert result["classification"] == "VUS", (
            f"SCN3A missense should remain VUS (PP2 blocked). "
            f"Got: {result['classification']}"
        )

    def test_pp2_is_blocked(self):
        result = apply_acmg_rules(self.evidence, self.variant)
        triggered_codes = [r["code"] for r in result["rules"]]
        assert "PP2" not in triggered_codes, (
            f"PP2 MUST NOT be triggered for SCN3A (no curated missense mechanism). "
            f"Triggered rules: {triggered_codes}"
        )

    def test_pp2_appears_in_blocked_list(self):
        result = apply_acmg_rules(self.evidence, self.variant)
        blocked_codes = [b["rule"] for b in result.get("blocked_rules", [])]
        assert "PP2" in blocked_codes, (
            f"PP2 should appear in blocked_rules for SCN3A. "
            f"Blocked: {blocked_codes}"
        )


# ══════════════════════════════════════════════════════════════════════════════
# TEST 3: CFTR common variant → Benign
# Scenario: High allele frequency (> 5%) → BA1 standalone benign.
# ══════════════════════════════════════════════════════════════════════════════

class TestCFTRCommonVariantBenign:

    def setup_method(self):
        self.evidence = make_evidence(
            max_population_af=0.08,   # 8% — above BA1 threshold of 5%
        )
        self.variant = make_variant(
            gene="CFTR",
            variant_type="missense",
            current_classification="VUS",
        )

    def test_classification_is_benign(self):
        result = apply_acmg_rules(self.evidence, self.variant)
        assert result["classification"] == "Benign", (
            f"CFTR with AF=0.08 should be Benign (BA1). Got: {result['classification']}"
        )

    def test_ba1_is_triggered(self):
        result = apply_acmg_rules(self.evidence, self.variant)
        codes = [r["code"] for r in result["rules"]]
        assert "BA1" in codes, (
            f"BA1 must be triggered for AF > 0.05. Triggered: {codes}"
        )


# ══════════════════════════════════════════════════════════════════════════════
# TEST 4: Fallback-only evidence → VUS
# Scenario: MyVariant.info returns fallback data. PP3 and BP4 must NOT fire.
# ══════════════════════════════════════════════════════════════════════════════

class TestFallbackEvidenceVUS:

    def setup_method(self):
        # Simulate what the scheduler sets when myvariant returns fallback:
        # computational_source = "fallback", scores are populated but BLOCKED
        self.evidence = make_evidence(
            computational_source="fallback",  # KEY: marks data as fallback
            sift_score=0.03,         # Would normally trigger PP3...
            polyphen_score=0.90,     # Would normally trigger PP3...
            revel_score=0.75,        # Would normally trigger PP3...
            max_population_af=None,  # No population data
        )
        self.variant = make_variant(
            gene="UNKNOWN_GENE",
            variant_type="missense",
            current_classification="VUS",
        )

    def test_classification_is_vus(self):
        result = apply_acmg_rules(self.evidence, self.variant)
        assert result["classification"] == "VUS", (
            f"Fallback-only data must NOT reclassify a VUS. "
            f"Got: {result['classification']}"
        )

    def test_pp3_not_triggered(self):
        result = apply_acmg_rules(self.evidence, self.variant)
        codes = [r["code"] for r in result["rules"]]
        assert "PP3" not in codes, (
            f"PP3 MUST NOT fire on fallback data. Triggered: {codes}"
        )

    def test_bp4_not_triggered(self):
        result = apply_acmg_rules(self.evidence, self.variant)
        codes = [r["code"] for r in result["rules"]]
        assert "BP4" not in codes, (
            f"BP4 MUST NOT fire on fallback data. Triggered: {codes}"
        )

    def test_pp3_appears_in_blocked_list(self):
        result = apply_acmg_rules(self.evidence, self.variant)
        blocked_codes = [b["rule"] for b in result.get("blocked_rules", [])]
        assert "PP3" in blocked_codes, (
            f"PP3 should be in blocked_rules list. Blocked: {blocked_codes}"
        )


# ══════════════════════════════════════════════════════════════════════════════
# TEST 5: PP3 + PM2 only → VUS
# Scenario: Only Tier 3 (PP3) + population (PM2) evidence. No PS/PM Tier 1.
# A VUS MUST NOT be reclassified to LP on supporting-only evidence.
# ══════════════════════════════════════════════════════════════════════════════

class TestPP3PM2OnlyStaysVUS:

    def setup_method(self):
        # Real computational data, rare variant  (AD inheritance for PM2)
        # This combination would naively score as LP but MUST NOT per safety gate
        self.evidence = make_evidence(
            computational_source="real",
            sift_score=0.02,         # Triggers PP3 (damaging)
            polyphen_score=0.92,     # Triggers PP3 (damaging)
            revel_score=0.65,        # Triggers PP3 (damaging)
            max_population_af=0.000005,  # Very rare → PM2 for AD
            inheritance="AD",        # Triggers PM2 Moderate
        )
        self.variant = make_variant(
            gene="UNKNOWN_GENE",
            variant_type="missense",
            inheritance_pattern="autosomal dominant",
            current_classification="VUS",
        )

    def test_classification_stays_vus(self):
        result = apply_acmg_rules(self.evidence, self.variant)
        assert result["classification"] == "VUS", (
            f"PM2 + PP3 should NOT reclassify a VUS to LP. "
            f"Got: {result['classification']}. "
            f"Rules: {[r['code'] for r in result['rules']]}"
        )

    def test_override_reason_present(self):
        result = apply_acmg_rules(self.evidence, self.variant)
        # Either override_reason or why_not_reclassified should explain the block
        has_explanation = (
            result.get("override_reason") is not None
            or len(result.get("why_not_reclassified", [])) > 0
        )
        assert has_explanation, (
            "Result must contain an explanation for why VUS was not reclassified."
        )


# ══════════════════════════════════════════════════════════════════════════════
# TEST 6: Explainability output is always present (FIX 7)
# ══════════════════════════════════════════════════════════════════════════════

class TestExplainabilityAlwaysPresent:

    def test_empty_evidence_has_explainability(self):
        evidence = make_evidence()
        variant = make_variant()
        result = apply_acmg_rules(evidence, variant)

        assert "why_not_reclassified" in result, (
            "why_not_reclassified must always be present in result"
        )
        assert "what_would_change_classification" in result, (
            "what_would_change_classification must always be present in result"
        )
        assert isinstance(result["why_not_reclassified"], list), (
            "why_not_reclassified must be a list"
        )
        assert isinstance(result["what_would_change_classification"], list), (
            "what_would_change_classification must be a list"
        )

    def test_suggestions_are_actionable(self):
        evidence = make_evidence()
        variant = make_variant()
        result = apply_acmg_rules(evidence, variant)

        suggestions = result["what_would_change_classification"]
        assert len(suggestions) > 0, (
            "At least one actionable suggestion must be present"
        )


# ══════════════════════════════════════════════════════════════════════════════
# TEST 7: PM2 inheritance-aware thresholds (FIX 4)
# ══════════════════════════════════════════════════════════════════════════════

class TestPM2InheritanceAware:

    def test_pm2_not_applied_for_unknown_inheritance(self):
        """PM2 must NOT be applied when inheritance is unknown."""
        evidence = make_evidence(
            max_population_af=0.000001,   # Very rare
            inheritance="unknown",
        )
        variant = make_variant(
            inheritance_pattern="unknown",
            current_classification="VUS"
        )
        result = apply_acmg_rules(evidence, variant)
        codes = [r["code"] for r in result["rules"]]
        assert "PM2" not in codes, (
            f"PM2 must NOT be applied for unknown inheritance. "
            f"Got rules: {codes}"
        )

    def test_pm2_applied_for_ad_rare(self):
        """PM2 should be applied for AD inheritance with AF < 0.00001."""
        evidence = make_evidence(
            max_population_af=0.000005,
            inheritance="AD",
        )
        variant = make_variant(
            gene="SCN1A",
            inheritance_pattern="autosomal dominant",
            current_classification="VUS",
        )
        result = apply_acmg_rules(evidence, variant)
        codes = [r["code"] for r in result["rules"]]
        assert "PM2" in codes, (
            f"PM2 should be triggered for AD + AF < 0.00001. Got: {codes}"
        )

    def test_pm2_supporting_for_ar(self):
        """For AR, AF < 0.001 should give PM2_Supporting, not full PM2."""
        evidence = make_evidence(
            max_population_af=0.0005,   # < 0.001 but > 0.00001
            inheritance="AR",
        )
        variant = make_variant(
            inheritance_pattern="autosomal recessive",
            current_classification="VUS"
        )
        result = apply_acmg_rules(evidence, variant)
        codes = [r["code"] for r in result["rules"]]
        assert "PM2_Supporting" in codes, (
            f"PM2_Supporting should be triggered for AR + AF < 0.001. Got: {codes}"
        )
        assert "PM2" not in codes, (
            f"Full PM2 (Moderate) must NOT be applied for AR. Got: {codes}"
        )


# ══════════════════════════════════════════════════════════════════════════════
# TEST 8: PP2 gene-level gate (FIX 5)
# ══════════════════════════════════════════════════════════════════════════════

class TestPP2GeneLevelGate:

    def test_pp2_applied_for_scn1a(self):
        """SCN1A is a curated missense-mechanism gene — PP2 should apply."""
        evidence = make_evidence(mis_z=4.2)
        variant = make_variant(
            gene="SCN1A",
            variant_type="missense",
            current_classification="VUS",
        )
        result = apply_acmg_rules(evidence, variant)
        codes = [r["code"] for r in result["rules"]]
        assert "PP2" in codes, (
            f"PP2 should be triggered for SCN1A missense (confirmed mechanism). "
            f"Got: {codes}"
        )

    def test_pp2_blocked_for_unknown_gene(self):
        """Unknown genes must NOT trigger PP2 even with high mis_z."""
        evidence = make_evidence(mis_z=5.0)
        variant = make_variant(
            gene="NOVEL_GENE_XYZ",
            variant_type="missense",
            current_classification="VUS",
        )
        result = apply_acmg_rules(evidence, variant)
        codes = [r["code"] for r in result["rules"]]
        assert "PP2" not in codes, (
            f"PP2 must NOT fire for unknown genes. Got: {codes}"
        )

    def test_pp2_blocked_for_brca1_missense(self):
        """BRCA1 missense mechanism is False — PP2 should NOT apply."""
        evidence = make_evidence(mis_z=3.5)
        variant = make_variant(
            gene="BRCA1",
            variant_type="missense",
            current_classification="VUS",
        )
        result = apply_acmg_rules(evidence, variant)
        codes = [r["code"] for r in result["rules"]]
        assert "PP2" not in codes, (
            f"PP2 must NOT fire for BRCA1 (not a missense mechanism gene). "
            f"Got: {codes}"
        )


# ══════════════════════════════════════════════════════════════════════════════
# TEST 9: SENIOR FIX 1 — Gene Validity Downgrade/Block
# ══════════════════════════════════════════════════════════════════════════════

class TestSeniorGeneValidity:

    def test_limited_validity_downgrades_strong_to_moderate(self):
        """If validity is 'Limited', PS rules should downgrade to PM."""
        evidence = make_evidence(
            gene_disease_validity="Limited",
            same_aa_change_pathogenic=True,
            clinvar_stars=2, # Normally PS1 String
        )
        variant = make_variant(gene="SAMPLE")
        result = apply_acmg_rules(evidence, variant)
        
        ps1_rule = next(r for r in result["rules"] if r["code"] == "PS1")
        assert ps1_rule["strength"] == "Moderate", f"Should be downgraded to Moderate. Got: {ps1_rule['strength']}"
        assert result["counts"]["M"] == 1
        assert len(result["downgraded_rules"]) == 1

    def test_no_relationship_blocks_all_pathogenic(self):
        """If validity is 'No Known Relationship', all pathogenic rules are blocked."""
        evidence = make_evidence(
            gene_disease_validity="No Known Relationship",
            max_population_af=0.000001, # Normally PM2
            inheritance="AD"
        )
        variant = make_variant(gene="SAMPLE")
        result = apply_acmg_rules(evidence, variant)
        
        assert len(result["rules"]) == 0
        assert any(b["rule"] == "PM2" for b in result["blocked_rules"])

# ══════════════════════════════════════════════════════════════════════════════
# TEST 10: SENIOR FIX 2 — De Novo Nuance
# ══════════════════════════════════════════════════════════════════════════════

class TestSeniorDeNovo:

    def test_confirmed_denovo_is_ps2(self):
        evidence = make_evidence(denovo_status="confirmed")
        result = apply_acmg_rules(evidence, make_variant())
        assert any(r["code"] == "PS2" for r in result["rules"])
        assert result["counts"]["S"] == 1

    def test_assumed_denovo_is_pm6(self):
        evidence = make_evidence(denovo_status="assumed")
        result = apply_acmg_rules(evidence, make_variant())
        assert any(r["code"] == "PM6" for r in result["rules"])
        assert result["counts"]["M"] == 1

# ══════════════════════════════════════════════════════════════════════════════
# TEST 11: SENIOR FIX 4 — Functional Assay Weighting
# ══════════════════════════════════════════════════════════════════════════════

class TestSeniorFunctionalAssay:

    def test_replicated_cell_line_is_ps3_strong(self):
        evidence = make_evidence(
            assay_supports_pathogenic=True,
            assay_type="cell-line",
            assay_replication="multiple"
        )
        result = apply_acmg_rules(evidence, make_variant())
        assert any(r["code"] == "PS3" and r["strength"] == "Strong" for r in result["rules"])

    def test_single_cell_line_is_supporting(self):
        evidence = make_evidence(
            assay_supports_pathogenic=True,
            assay_type="cell-line",
            assay_replication="single"
        )
        result = apply_acmg_rules(evidence, make_variant())
        assert any(r["code"] == "PS3_Supporting" and r["strength"] == "Supporting" for r in result["rules"])


# ══════════════════════════════════════════════════════════════════════════════
# Run summary
# ══════════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    import sys
    # Quick self-test without pytest for environments without pytest installed
    tests = [
        TestBRCA1NonsensePathogenic,
        TestSCN3AMissenseVUS,
        TestCFTRCommonVariantBenign,
        TestFallbackEvidenceVUS,
        TestPP3PM2OnlyStaysVUS,
        TestExplainabilityAlwaysPresent,
        TestPM2InheritanceAware,
        TestPP2GeneLevelGate,
        TestSeniorGeneValidity,
        TestSeniorDeNovo,
        TestSeniorFunctionalAssay,
    ]
    passed = 0
    failed = 0
    for cls in tests:
        instance = cls()
        methods = [m for m in dir(instance) if m.startswith("test_")]
        for method in methods:
            try:
                if hasattr(instance, "setup_method"):
                    instance.setup_method()
                getattr(instance, method)()
                print(f"  ✅ {cls.__name__}.{method}")
                passed += 1
            except AssertionError as ae:
                print(f"  ❌ FAIL: {cls.__name__}.{method}")
                print(f"     {ae}")
                failed += 1
            except Exception as ex:
                print(f"  ❌ ERROR: {cls.__name__}.{method}: {ex}")
                failed += 1

    print(f"\n{'='*60}")
    print(f"Results: {passed} passed, {failed} failed")
    if failed:
        print("❌ REGRESSION FAILURES — DO NOT DEPLOY")
        sys.exit(1)
    else:
        print("✅ All clinical safety regression tests passed")
