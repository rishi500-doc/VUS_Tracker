"""
ACMG Rules Engine — Clinical Safety Refactor
=============================================

CLINICAL SAFETY PRINCIPLES (DO NOT REMOVE):
  1. Fallback / mock computational data NEVER triggers PP3 or BP4.
  2. A VUS can only be reclassified if PS (Strong) or PM (Moderate) evidence is present.
  3. PP3 alone, PM2 alone, or PM2+PP3 is INSUFFICIENT to move a VUS.
  4. PP2 is gene-level and requires curated missense-mechanism confirmation.
  5. PM2 thresholds are inheritance-aware (AD vs AR vs unknown).
  6. When in doubt → VUS (false negative preferred over false positive).
  7. Every result contains full explainability output.

EVIDENCE TIERS (for VUS reclassification gate):
  Tier 1: Functional assay, segregation, ClinVar Expert Panel (can move a VUS)
  Tier 2: Population frequency, gnomAD (can move a VUS)
  Tier 3: Computational predictions (supporting ONLY — cannot move a VUS alone)
  Tier 4: Literature, UniProt text context (cannot move a VUS)
"""

import logging
from acmg.gene_config import gene_has_missense_mechanism

logger = logging.getLogger(__name__)


class ACMGEngine:
    """
    Single, authoritative ACMG classification engine.

    INPUT : ACMGEvidence ORM object + Variant ORM object
    OUTPUT: dict with classification, rules, counts, why_not_reclassified,
            what_would_change_classification
    """

    def __init__(self, evidence, variant):
        self.evidence = evidence
        self.variant = variant

        self.triggered_rules = []

        # Strength counters (ACMG 2015 nomenclature)
        self.counts = {
            "VS": 0,   # Very Strong  (PVS1)
            "S":  0,   # Strong       (PS)
            "M":  0,   # Moderate     (PM)
            "P":  0,   # Supporting   (PP)
            "BS": 0,   # Strong Benign (BS)
            "BP": 0,   # Supporting Benign (BP)
        }

        # Audit trail for explainability output
        self._blocked_rules = []    # Rules that were considered but blocked
        self._downgraded_rules = [] # Senior Geneticist (FIX 1): Rules whose strength was reduced
        self._why_notes = []        # Human-readable reasons for no reclassification

        # 📜 SENIOR FIX 1: Gene-Disease Validity Gating
        # We fetch this once to decide if we need to block/downgrade all pathogenic rules.
        self._gene_validity = getattr(self.evidence, "gene_disease_validity", "unknown")

    # ══════════════════════════════════════════════════════════
    # Helpers
    # ══════════════════════════════════════════════════════════

    def _is_real_computational_data(self) -> bool:
        """
        CLINICAL SAFETY GATE (FIX 1):
        Returns True only if computational scores come from a real API response.
        Fallback / mock data must NEVER score PP3 or BP4.
        """
        source = getattr(self.evidence, "computational_source", None)
        if source == "fallback":
            return False
        # If source is explicitly "real" → allow
        if source == "real":
            return True
        # If field is absent (legacy records) and any score is set → be permissive
        # but only if scores look like they came from real data (non-round numbers).
        # For safety: if unknown origin → BLOCK computational rules.
        return False

    def _get_inheritance(self) -> str:
        """
        Return inheritance mode from variant, normalised to AD / AR / X-linked / unknown.
        """
        raw = ""
        if self.variant:
            raw = str(getattr(self.variant, "inheritance_pattern", "") or "").lower()
        if "autosomal dominant" in raw or raw in ("ad", "dominant"):
            return "AD"
        if "autosomal recessive" in raw or raw in ("ar", "recessive"):
            return "AR"
        if "x-linked" in raw or "x linked" in raw:
            return "X-linked"
        return "unknown"

    def _add_rule(self, code: str, strength: str, explanation: str, original_strength: str = None):
        """
        Modified for Senior Reasoning (FIX 1):
        Automatically downgrades strength if gene-disease validity is "Limited".
        original_strength is provided if a downgrade already happened.
        """
        final_strength = strength

        # Gating Pathogenic Rules based on ClinGen Validity (FIX 1)
        is_pathogenic = code.startswith(("PVS", "PS", "PM", "PP"))
        
        if is_pathogenic:
            if self._gene_validity == "No Known Relationship":
                self._block_rule(code, f"Gene-disease validity is '{self._gene_validity}'. All pathogenic rules blocked.")
                return
            
            if self._gene_validity == "Limited":
                strength_tiers = ["VeryStrong", "Strong", "Moderate", "Supporting"]
                if final_strength in strength_tiers:
                    idx = strength_tiers.index(final_strength)
                    if idx < len(strength_tiers) - 1:
                        final_strength = strength_tiers[idx + 1]
                        self._downgraded_rules.append({
                            "rule": code,
                            "from": strength,
                            "to": final_strength,
                            "reason": f"Gene-disease validity is 'Limited' (ClinGen guideline)."
                        })

        self.triggered_rules.append({
            "code": code,
            "strength": final_strength,
            "explanation": explanation,
            "original_strength": strength if final_strength != strength else None
        })

        if final_strength == "VeryStrong":
            self.counts["VS"] += 1
        elif final_strength == "Strong":
            self.counts["S"] += 1
        elif final_strength == "Moderate":
            self.counts["M"] += 1
        elif final_strength == "Supporting":
            self.counts["P"] += 1
        elif final_strength == "BenignStrong":
            self.counts["BS"] += 1
        elif final_strength == "BenignSupporting":
            self.counts["BP"] += 1

    def _block_rule(self, code: str, reason: str):
        """Record a rule that was considered but blocked for auditing."""
        self._blocked_rules.append({"rule": code, "reason": reason})
        logger.info(f"  BLOCKED {code}: {reason}")

    # ══════════════════════════════════════════════════════════
    # PVS1 — Full SVI 2020 Decision Tree
    # ══════════════════════════════════════════════════════════

    def _evaluate_pvs1(self):
        """
        PVS1: Loss-of-function variant in a gene where LOF is a known disease mechanism.
        TIER 1 evidence.
        """
        if not getattr(self.evidence, "is_lof", False):
            return

        if not getattr(self.evidence, "gene_lof_mechanism", False):
            self._block_rule(
                "PVS1",
                "Gene LOF mechanism not confirmed in curated gene list."
            )
            return

        # NMD predicted → Very Strong
        if getattr(self.evidence, "nmd_predicted", False):
            self._add_rule(
                "PVS1",
                "VeryStrong",
                "Predicted null variant with NMD in LOF disease gene."
            )
            return

        # Last exon / no NMD
        if getattr(self.evidence, "in_last_exon", False):
            if getattr(self.evidence, "region_critical", False):
                self._add_rule(
                    "PVS1",
                    "Strong",
                    "LOF variant in critical last-exon region without NMD."
                )
            else:
                self._add_rule(
                    "PVS1",
                    "Moderate",
                    "LOF variant near transcript end; truncated protein likely."
                )
            return

        # Standard: LOF + NMD gene but NMD not explicitly confirmed
        self._add_rule(
            "PVS1",
            "VeryStrong",
            "Null variant in gene where LOF is established disease mechanism."
        )

    # ══════════════════════════════════════════════════════════
    # PS Rules (Strong Pathogenic)
    # ══════════════════════════════════════════════════════════

    def _evaluate_ps_rules(self):
        """
        PS1: Same amino acid change previously reported as pathogenic.
        PS2: De Novo (confirmed).
        PS3: Functional Assay (quality-weighted).
        """
        # PS1: Identical AA change
        if (
            getattr(self.evidence, "same_aa_change_pathogenic", False)
            and getattr(self.evidence, "clinvar_stars", 0) >= 2
        ):
            self._add_rule(
                "PS1",
                "Strong",
                "Identical amino acid change previously classified as Pathogenic "
                f"in ClinVar (≥2 stars, {self.evidence.clinvar_stars} star(s))."
            )

        # 🧬 PS2 (SENIOR FIX 2): De Novo Confirmed
        denovo = getattr(self.evidence, "denovo_status", "unknown")
        if denovo == "confirmed":
            self._add_rule(
                "PS2",
                "Strong",
                "De novo inheritance confirmed via parental testing."
            )

        # 🧪 PS3 (SENIOR FIX 4): Functional Assay Quality Weighting
        if getattr(self.evidence, "assay_supports_pathogenic", False):
            assay_type = getattr(self.evidence, "assay_type", "")
            replication = getattr(self.evidence, "assay_replication", "")
            
            # Senior Mapping: Replicated high-quality assay -> PS3
            if replication == "multiple" and assay_type in ["patient-derived", "animal", "cell-line"]:
                self._add_rule(
                    "PS3",
                    "Strong",
                    f"Replicated {assay_type} functional assay shows damaging effect."
                )
            # Single or non-validated -> downgrade to Supporting
            elif assay_type != "":
                self._add_rule(
                    "PS3_Supporting",
                    "Supporting",
                    f"Single {assay_type or 'in-vitro'} assay shows damaging effect (weighted supporting per senior review)."
                )
            else:
                self._block_rule("PS3", "Assay details unclear; evidence blocked per quality standards.")

    # ══════════════════════════════════════════════════════════
    # PM Rules (Moderate Pathogenic)
    # ══════════════════════════════════════════════════════════

    def _evaluate_pm_rules(self):
        """
        PM1: Hotspot / Critical Domain (FIX 3).
        PM2: Population frequency (inheritance-aware).
        PM4: Protein length changes (FIX 5).
        PM6: De Novo (assumed).
        """
        # 🎯 PM1 (SENIOR FIX 3): Hotspot / Functional Domain
        in_hotspot = getattr(self.evidence, "in_hotspot", False)
        in_domain = getattr(self.evidence, "in_critical_domain", False)
        clustering = getattr(self.evidence, "domain_pathogenic_clustering", False)
        variant_type = ""
        if self.variant:
            variant_type = str(getattr(self.variant, "variant_type", "") or "").lower()

        is_missense_or_indel = any(t in variant_type for t in ["missense", "inframe", "indel"])

        if is_missense_or_indel:
            if in_hotspot or (in_domain and clustering):
                self._add_rule(
                    "PM1",
                    "Moderate",
                    "Variant in a mutational hotspot or biologically critical domain with pathogenic clustering."
                )
            elif in_domain:
                self._block_rule("PM1", "Variant in critical domain but pathogenic clustering/hotspot not confirmed.")

        # PM2: Allele Frequency (Inheritance-aware)
        af = getattr(self.evidence, "max_population_af", None)
        inheritance = _get_inheritance_from_evidence(self.evidence, self.variant)

        # CLINICAL FIX (Safety Gate): Only apply PM2 if we have a confirmed 0.0 frequency.
        # If af is None, it means the fetcher failed or data is missing — do NOT apply PM2.
        if af == 0:
            if inheritance == "AD":
                self._add_rule("PM2", "Moderate", "Absent from population controls (gnomAD) in gene with dominant mechanism.")
            elif inheritance == "AR":
                self._add_rule("PM2_Supporting", "Supporting", "Absent from population controls (gnomAD) in gene with recessive mechanism.")
            else:
                self._block_rule("PM2", "Absent from controls but inheritance unknown — PM2 NOT applied (Safety Gate).")
        elif af is not None:
            if inheritance == "AD":
                if af < 0.00001:
                    self._add_rule("PM2", "Moderate", f"Rare in population (AF={af:.2e}) for AD.")
            elif inheritance == "AR":
                if af < 0.001:
                    self._add_rule("PM2_Supporting", "Supporting", f"Rare in population (AF={af:.2e}) for AR.")
            else:
                if af < 0.00001:
                    self._block_rule("PM2", f"Inheritance unknown — PM2 NOT applied (Safety Gate).")
        else:
            # af is None — Fetcher error or missing data
            self._block_rule("PM2", "gnomAD data unavailable or fetch error; PM2/BS1 cannot be determined.")

        # 📏 PM4 (SENIOR FIX 5): Protein Length Changes
        is_length_change = (
            getattr(self.evidence, "is_inframe_indel", False) or 
            getattr(self.evidence, "is_stoploss", False)
        )
        if is_length_change:
            if getattr(self.evidence, "constrained_region_affected", False):
                self._add_rule(
                    "PM4",
                    "Moderate",
                    "In-frame indel or stop-loss in a constrained protein region."
                )
            else:
                self._block_rule("PM4", "Length change detected but region importance/constraint unclear.")

        # 🧬 PM6 (SENIOR FIX 2): De Novo Assumed
        denovo = getattr(self.evidence, "denovo_status", "unknown")
        if denovo == "assumed":
            self._add_rule(
                "PM6",
                "Moderate",
                "De novo inheritance strongly suspected but not confirmed via parental testing."
            )

    # ══════════════════════════════════════════════════════════
    # PP Rules (Supporting Pathogenic)
    # ══════════════════════════════════════════════════════════

    def _evaluate_pp_rules(self):
        """
        PP2: Missense in gene where missense IS an established disease mechanism.
        CLINICAL FIX (FIX 5): Only applies if gene is in curated list.
        TIER 3 evidence (supporting only).

        PP3: Multiple computational tools predict deleterious.
        CLINICAL FIX (FIX 1): BLOCKED if data source = fallback.
        TIER 3 evidence (supporting only).
        """
        # ── PP2 ─────────────────────────────────────────────────────────────
        gene = ""
        if self.variant:
            gene = str(getattr(self.variant, "gene", "") or "")

        mis_z = getattr(self.evidence, "mis_z", None)
        variant_type = ""
        if self.variant:
            variant_type = str(getattr(self.variant, "variant_type", "") or "").lower()

        is_missense = "missense" in variant_type

        if is_missense and mis_z is not None and mis_z > 2.0:
            if gene_has_missense_mechanism(gene):
                self._add_rule(
                    "PP2",
                    "Supporting",
                    f"Missense in constrained gene {gene} where missense is a "
                    f"confirmed disease mechanism (mis_z={mis_z:.2f})."
                )
            else:
                self._block_rule(
                    "PP2",
                    f"Gene '{gene}' is not in the curated missense-mechanism list. "
                    "PP2 NOT applied per clinical safety policy."
                )
        elif is_missense and mis_z is None:
            pass  # No constraint data — silently skip

        # ── PP3 ─────────────────────────────────────────────────────────────
        # CRITICAL SAFETY GATE: Blocked for fallback data
        if not self._is_real_computational_data():
            self._block_rule(
                "PP3",
                "Computational data source is 'fallback' or unknown. "
                "PP3 NOT applied per clinical safety policy (FIX 1)."
            )
            return   # Also skip BP4 below

        # ── BP6 (ClinVar Consensus - Supporting) ──────────────────────────
        cv_class = str(getattr(self.evidence, "clinvar_classification", "")).lower()
        if "benign" in cv_class:
            stars = getattr(self.evidence, "clinvar_stars", 0)
            if stars < 2:
                self._add_rule(
                    "BP6",
                    "BenignSupporting",
                    f"Reported as {cv_class} in ClinVar ({stars} stars)."
                )

        damaging_tools = 0
        tool_details = []

        sift = getattr(self.evidence, "sift_score", None)
        if sift is not None and sift < 0.05:
            damaging_tools += 1
            tool_details.append(f"SIFT={sift:.3f}")

        pp2_score = getattr(self.evidence, "polyphen_score", None)
        if pp2_score is not None and pp2_score > 0.85:
            damaging_tools += 1
            tool_details.append(f"PolyPhen={pp2_score:.3f}")

        revel = getattr(self.evidence, "revel_score", None)
        if revel is not None and revel > 0.5:
            damaging_tools += 1
            tool_details.append(f"REVEL={revel:.3f}")

        if damaging_tools >= 2:
            self._add_rule(
                "PP3",
                "Supporting",
                f"≥2 computational tools predict deleterious effect "
                f"({', '.join(tool_details)}) — real API data confirmed."
            )

        # ── PP5 (ClinVar Consensus - Supporting) ──────────────────────────
        # TIER 3: ClinVar classifies as Pathogenic/Likely Pathogenic but stars < 2.
        # This aligns the engine with the ClinVar fetcher results.
        cv_class = str(getattr(self.evidence, "clinvar_classification", "")).lower()
        if "pathogenic" in cv_class:
            stars = getattr(self.evidence, "clinvar_stars", 0)
            if stars < 2: # ≥2 is already PS1 or standard strong
                self._add_rule(
                    "PP5",
                    "Supporting",
                    f"Reported as {cv_class} in ClinVar ({stars} stars)."
                )

    # ══════════════════════════════════════════════════════════
    # Benign Rules
    # ══════════════════════════════════════════════════════════

    def _evaluate_benign_rules(self):
        """
        BA1: Allele frequency > 5% — standalone Benign.
        BS1: Allele frequency > 1% — Strong Benign.
        BP4: Computational tools predict benign (BLOCKED for fallback data).
        BP6: ClinVar expert panel classifies as Benign with ≥2 stars.
        """
        af = getattr(self.evidence, "max_population_af", None)

        # ── BA1 ─────────────────────────────────────────────────────────────
        if af is not None and af > 0.05:
            self._add_rule(
                "BA1",
                "BenignStrong",
                f"Allele frequency {af:.3f} exceeds 5% threshold. "
                "Standalone benign evidence."
            )
            return  # BA1 is definitive; no need for other rules

        # ── BS1 ─────────────────────────────────────────────────────────────
        if af is not None and af > 0.01:
            self._add_rule(
                "BS1",
                "BenignStrong",
                f"Allele frequency {af:.4f} exceeds 1% threshold."
            )

        # ── BP4 ─────────────────────────────────────────────────────────────
        # CRITICAL SAFETY GATE: Blocked for fallback data
        if not self._is_real_computational_data():
            self._block_rule(
                "BP4",
                "Computational data source is 'fallback' or unknown. "
                "BP4 NOT applied per clinical safety policy (FIX 1)."
            )
        else:
            benign_tools = 0
            tool_details = []

            sift = getattr(self.evidence, "sift_score", None)
            if sift is not None and sift > 0.05:
                benign_tools += 1
                tool_details.append(f"SIFT={sift:.3f}")

            pp_score = getattr(self.evidence, "polyphen_score", None)
            if pp_score is not None and pp_score < 0.15:
                benign_tools += 1
                tool_details.append(f"PolyPhen={pp_score:.3f}")

            if benign_tools >= 2:
                self._add_rule(
                    "BP4",
                    "BenignSupporting",
                    f"≥2 computational tools predict benign effect "
                    f"({', '.join(tool_details)}) — real API data confirmed."
                )

        # ── BP6 ─────────────────────────────────────────────────────────────
        clinvar_class = getattr(self.evidence, "clinvar_classification", None) or ""
        clinvar_stars = getattr(self.evidence, "clinvar_stars", 0) or 0
        clinvar_conflict = getattr(self.evidence, "clinvar_conflict", False)

        if (
            clinvar_class.lower() in ["benign", "likely benign"]
            and clinvar_stars >= 2
            and not clinvar_conflict
        ):
            self._add_rule(
                "BP6",
                "BenignSupporting",
                f"ClinVar expert panel ({clinvar_stars} stars) classifies as "
                f"'{clinvar_class}' without conflicts."
            )

        # 🧪 BS3 (SENIOR FIX 4): Functional Assay Quality Weighting (Benign)
        if getattr(self.evidence, "assay_supports_benign", False):
            assay_type = getattr(self.evidence, "assay_type", "")
            replication = getattr(self.evidence, "assay_replication", "")
            
            # Senior Mapping: Replicated high-quality assay -> BS3
            if replication == "multiple" and assay_type in ["patient-derived", "animal", "cell-line"]:
                self._add_rule(
                    "BS3",
                    "BenignStrong",
                    f"Replicated {assay_type} functional assay shows benign effect."
                )
            # Single or non-validated -> downgrade to Supporting
            elif assay_type != "":
                self._add_rule(
                    "BS3_Supporting",
                    "BenignSupporting",
                    f"Single {assay_type or 'in-vitro'} assay shows benign effect (weighted supporting per senior review)."
                )

    # ══════════════════════════════════════════════════════════
    # Conflict Resolution
    # ══════════════════════════════════════════════════════════

    def _conflict_gate(self):
        """
        If both pathogenic and benign strong criteria are met → VUS.
        This is standard ACMG conflict resolution.
        """
        if self.counts["S"] >= 1 and self.counts["BS"] >= 1:
            return "VUS"
        if self.counts["VS"] >= 1 and self.counts["BS"] >= 1:
            return "VUS"
        return None

    # ══════════════════════════════════════════════════════════
    # Final Classification
    # ══════════════════════════════════════════════════════════

    def _score_classification(self):
        """
        ACMG 2015 + Richards 2015 classification rules.
        These are ADDITIVE combinations of evidence strength.

        CLINICAL NOTE — BA1:
          BA1 is a STANDALONE benign rule. Its code is stored in self.triggered_rules.
          We check for it explicitly before the BS counter-based logic.

        CLINICAL NOTE — PVS1 alone:
          Per ACMG 2015 Table 4 note A, PVS1 alone without additional evidence is
          classified as Likely Pathogenic (not Pathogenic). This is the conservative
          approach used by ClinGen-approved labs.
        """
        c = self.counts

        # ── BA1 Standalone: check triggered rules directly ───────────────────
        # BA1 registers in counts["BS"] but should supersede the BS≥2 requirement.
        triggered_codes = {r["code"] for r in self.triggered_rules}
        if "BA1" in triggered_codes:
            return "Benign"

        # ── Benign ──────────────────────────────────────────────────────────
        if c["BS"] >= 2:
            return "Benign"
        if c["BS"] >= 1 and c["BP"] >= 1:
            return "Likely Benign"
        if c["BP"] >= 2:
            return "Likely Benign"

        # ── Pathogenic ──────────────────────────────────────────────────────
        if c["VS"] >= 1 and c["S"] >= 1:
            return "Pathogenic"
        if c["S"] >= 2:
            return "Pathogenic"
        if c["S"] >= 1 and c["M"] >= 3:
            return "Pathogenic"
        if c["VS"] >= 1 and c["M"] >= 2:
            return "Pathogenic"

        # ── Likely Pathogenic ────────────────────────────────────────────────
        if c["VS"] >= 1 and c["M"] >= 1:
            return "Likely Pathogenic"
        if c["S"] >= 1 and c["M"] >= 1:
            return "Likely Pathogenic"
        if c["S"] >= 1 and c["P"] >= 2:
            return "Likely Pathogenic"
        if c["M"] >= 3:
            return "Likely Pathogenic"
        if c["M"] >= 2 and c["P"] >= 2:
            return "Likely Pathogenic"
        if c["M"] >= 1 and c["P"] >= 4:
            return "Likely Pathogenic"

        # PVS1 alone (no additional strong/moderate evidence) → Likely Pathogenic
        # Per ACMG 2015 Table 4 note A: PVS1 alone is not sufficient for Pathogenic.
        # Conservative interpretation → LP (not P), requires at least one corroborating rule.
        if c["VS"] >= 1:
            return "Likely Pathogenic"

        return "VUS"

    # ══════════════════════════════════════════════════════════
    # VUS Reclassification Safety Gate (FIX 3 — MANDATORY)
    # ══════════════════════════════════════════════════════════

    def _vus_reclassification_gate(self, proposed_class: str) -> tuple:
        """
        CLINICAL SAFETY GATE (FIX 3):
        A variant currently classified as VUS MUST NOT be moved to a different
        classification unless Strong (PS) or Moderate (PM) pathogenic evidence
        was actually triggered — NOT just computed from PP3/PM2 alone.

        Disallowed VUS→LP/P triggers:
          - PP3 alone
          - PM2 + PP3 (Tier 3 only)
          - Literature count (PubMed)
          - AI summaries or Franklin text
          - Any Tier 3/4 evidence in isolation

        Returns: (final_class, override_reason_or_None)
        """
        current = str(
            getattr(self.variant, "current_classification", "") or ""
        ).lower()

        is_currently_vus = (
            "vus" in current
            or "uncertain" in current
            or current == ""
        )

        if not is_currently_vus:
            # Not a VUS — no gate needed
            return proposed_class, None

        # Variant IS currently a VUS.
        # Check: is there any STRONG (S/VS) or MODERATE (M) pathogenic rule?
        has_strong = self.counts["VS"] >= 1 or self.counts["S"] >= 1
        has_moderate = self.counts["M"] >= 1
        has_benign_standalone = any(
            r["code"] == "BA1" for r in self.triggered_rules
        )
        has_benign_strong = self.counts["BS"] >= 1

        proposed_lower = proposed_class.lower()
        is_pathogenic_proposal = (
            "pathogenic" in proposed_lower and "benign" not in proposed_lower
        )

        # If proposed classification would INCREASE pathogenicity but evidence
        # is only Supporting (PP) or less → block it
        if is_pathogenic_proposal and not (has_strong or has_moderate):
            self._why_notes.append(
                "VUS reclassification blocked: no PS (Strong) or PM (Moderate) "
                "pathogenic evidence was triggered. Only Supporting-level (PP) "
                "evidence is present."
            )
            return "VUS", "No new strong or moderate evidence to reclassify VUS"

        # If proposed = LP/P but evidence is ONLY Tier 3 (PP3/BP4) + PM2
        # and no real Tier 1 or Tier 2 evidence — block it
        triggered_codes = {r["code"] for r in self.triggered_rules}
        tier1_tier2_pathogenic = {
            c for c in triggered_codes
            if c.startswith(("PVS", "PS", "PM"))
        }
        tier3_only = triggered_codes - tier1_tier2_pathogenic - {
            c for c in triggered_codes if c.startswith("B")
        }

        # PM2 alone + PP3 is not enough — no Tier 1 functional / PS evidence
        if is_pathogenic_proposal and tier1_tier2_pathogenic == {"PM2"} and len(tier3_only) > 0:
            self._why_notes.append(
                "VUS reclassification blocked: PM2 + PP3 (Tier 3 supporting) "
                "is insufficient to reclassify a VUS. No Tier 1 (functional/ClinVar Expert "
                "Panel) or Tier 2 (population) primary evidence present."
            )
            return "VUS", "PM2 + PP3 only (Tier 3) — VUS retained"

        # If BENIGN reclassification from VUS:
        # BA1 is a standalone rule — always allow it (high AF is definitive).
        # BP-only route without BS is insufficient.
        is_benign_proposal = "benign" in proposed_lower
        if is_benign_proposal:
            if has_benign_standalone:
                # BA1 → standalone Benign: allow regardless of other evidence
                return proposed_class, None
            if not has_benign_strong:
                # BP-only without BA1 or BS is insufficient to reclassify VUS
                if self.counts["BP"] >= 2 and self.counts["BS"] == 0:
                    self._why_notes.append(
                        "VUS reclassification to Likely Benign blocked: only "
                        "Supporting-level (BP) benign evidence without BS1/BA1."
                    )
                    return "VUS", "Insufficient benign evidence to reclassify VUS"

        return proposed_class, None

    # ══════════════════════════════════════════════════════════
    # Explainability Output (FIX 7)
    # ══════════════════════════════════════════════════════════

    def _build_explainability(self, final_class: str, override_reason) -> dict:
        """
        Build the mandatory explainability output block.
        Every classification result must include:
          - why_not_reclassified: reasons VUS was not moved
          - what_would_change_classification: actionable suggestions
        """
        why_not = list(self._why_notes)
        if override_reason:
            why_not.append(f"Override applied: {override_reason}")

        # Suggestions based on missing evidence
        suggestions = []
        triggered_codes = {r["code"] for r in self.triggered_rules}

        if "PVS1" not in triggered_codes and getattr(self.evidence, "is_lof", False):
            suggestions.append(
                "PVS1 could be triggered if the gene LOF mechanism is confirmed "
                "by ClinGen curation."
            )
        if "PS1" not in triggered_codes:
            suggestions.append(
                "PS1 could be triggered if an identical amino acid change is "
                "found in ClinVar with ≥2 expert-reviewed stars."
            )
        if "PS3" not in triggered_codes:
            suggestions.append(
                "PS3 could be triggered by a validated functional assay demonstrating "
                "damaging effect on protein function."
            )
        if "PM2" not in triggered_codes and "PM2_Supporting" not in triggered_codes:
            suggestions.append(
                "PM2 could be triggered if gnomAD allele frequency data is available "
                "and below threshold for the disease inheritance pattern."
            )

        if not suggestions:
            suggestions.append(
                "No immediately actionable evidence gaps identified. "
                "Review segregation data or functional assay results."
            )

        return {
            "why_not_reclassified": why_not or ["No blocking factors — classification is evidence-based"],
            "what_would_change_classification": suggestions,
            "blocked_rules": self._blocked_rules,
            "downgraded_rules": self._downgraded_rules, # SENIOR FIX 1: Auditable downgrades
        }

    # ══════════════════════════════════════════════════════════
    # Main Entry
    # ══════════════════════════════════════════════════════════

    def calculate(self) -> dict:
        """
        Run the full ACMG evaluation pipeline.

        Returns a clinically auditable result dict.
        """
        # Step 1: Evaluate all rule categories
        self._evaluate_pvs1()
        self._evaluate_ps_rules()
        self._evaluate_pm_rules()
        self._evaluate_pp_rules()
        self._evaluate_benign_rules()

        # Step 2: Conflict gate
        conflict = self._conflict_gate()
        if conflict:
            proposed = conflict
        else:
            proposed = self._score_classification()

        # Step 3: VUS reclassification safety gate (MANDATORY — FIX 3)
        final, override_reason = self._vus_reclassification_gate(proposed)

        # Step 4: Build explainability block (FIX 7)
        explain = self._build_explainability(final, override_reason)

        logger.info(
            f"ACMG Result: proposed={proposed}, final={final}, "
            f"counts={self.counts}, override='{override_reason}'"
        )

        return {
            # ── Core output ────────────────────────────────────────────
            "classification": final,
            "rules": self.triggered_rules,
            "counts": self.counts,
            # ── Explainability (FIX 7 — MANDATORY) ────────────────────
            "why_not_reclassified": explain["why_not_reclassified"],
            "what_would_change_classification": explain["what_would_change_classification"],
            "blocked_rules": explain["blocked_rules"],
            "downgraded_rules": explain["downgraded_rules"],  # SENIOR FIX 1
            # ── Audit fields ───────────────────────────────────────────
            "proposed_before_gate": proposed,
            "override_reason": override_reason,
            "gene_validity": self._gene_validity,             # SENIOR FIX 1
        }


# ══════════════════════════════════════════════════════════════════════════════
# Module-level helper (used by both engine and scheduler)
# ══════════════════════════════════════════════════════════════════════════════

def _get_inheritance_from_evidence(evidence, variant) -> str:
    """
    Determine inheritance mode from the variant record.
    Safety-first: returns 'unknown' if not determinable.
    """
    # Check evidence object first (may have been explicitly set)
    inh = getattr(evidence, "inheritance", None)
    if inh and inh in ("AD", "AR", "X-linked"):
        return inh

    # Fall back to variant record
    raw = ""
    if variant:
        raw = str(getattr(variant, "inheritance_pattern", "") or "").lower()

    if "autosomal dominant" in raw or raw in ("ad", "dominant"):
        return "AD"
    if "autosomal recessive" in raw or raw in ("ar", "recessive"):
        return "AR"
    if "x-linked" in raw or "x linked" in raw:
        return "X-linked"
    return "unknown"


# ══════════════════════════════════════════════════════════════════════════════
# Public Entry Wrapper
# ══════════════════════════════════════════════════════════════════════════════

def apply_acmg_rules(evidence, variant) -> dict:
    """
    Primary public entry point used by the scheduler and engine.
    Returns the full ACMG result dict including explainability.

    DO NOT call classify_variant() — that function is deprecated.
    Use ONLY this function as the single source of truth (FIX 2).
    """
    engine = ACMGEngine(evidence, variant)
    return engine.calculate()
