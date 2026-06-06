from sqlalchemy import (
    Column,
    Integer,
    String,
    Float,
    Text,
    ForeignKey,
    TIMESTAMP,
     Boolean
)
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.sql import func
from sqlalchemy.orm import relationship


Base = declarative_base()



class Role(Base):
    __tablename__ = "roles"

    role_id = Column(Integer, primary_key=True)
    name = Column(String(50), unique=True, nullable=False)

    users = relationship("User", back_populates="role")


class User(Base):
    __tablename__ = "users"

    user_id = Column(Integer, primary_key=True)
    username = Column(String(100), unique=True, nullable=False)
    password_hash = Column(String(255), nullable=False)

    role_id = Column(Integer, ForeignKey("roles.role_id"), nullable=False)
    role = relationship("Role", back_populates="users")




# -----------------------------
# PATIENTS TABLE
# -----------------------------
class Patient(Base):
    __tablename__ = "patients"

    patient_id = Column(Integer, primary_key=True)
    uhid = Column(String(50), unique=True, nullable=False)
    patient_name = Column(String(150), nullable=False)
    created_at = Column(TIMESTAMP, server_default=func.now())

    variants = relationship("Variant", back_populates="patient", cascade="all, delete-orphan")



# -----------------------------
# VARIANTS TABLE
# -----------------------------
class Variant(Base):
    __tablename__ = "variants"

    variant_id = Column(Integer, primary_key=True)
    patient_id = Column(Integer, ForeignKey("patients.patient_id"))

    gene = Column(String(50), nullable=False)
    chromosome = Column(String(10))
    position = Column(Integer)

    ref = Column(String(10))   
    alt = Column(String(10))   

    transcript_id = Column(String(100))
    cdna_change = Column(String(50))
    protein_change = Column(String(50))

    variant_type = Column(String(50))          # Missense, Nonsense
    inheritance_pattern = Column(String(50))   # AD, AR, X-linked
    zygosity = Column(String(20))               # Het / Hom

    clinvar_id = Column(String(50))
    current_classification = Column(String(100), default="VUS")
    acmg_criteria = Column(String(255)) # PVS1, PM2, etc. (Calculated by Engine)
    uploaded_acmg_criteria = Column(String(255)) # PVS1, PM2, etc. (From original upload)
    
    # 🔴 TASK 9: Store calculated score
    acmg_score = Column(Float, default=0.0)

    created_at = Column(TIMESTAMP, server_default=func.now())

    # Relationships with cascading deletes
    patient = relationship("Patient", back_populates="variants")

    frequencies = relationship("PopulationFrequency", backref="variant", cascade="all, delete-orphan")
    evidence_history = relationship("EvidenceHistory", backref="variant", cascade="all, delete-orphan")
    alerts = relationship("Alert", back_populates="variant", cascade="all, delete-orphan", overlaps="variant")
    acmg_rules = relationship("ACMGRule", backref="variant", cascade="all, delete-orphan")
    ml_predictions = relationship("MLPrediction", backref="variant", cascade="all, delete-orphan")
    acmg_evidence = relationship("ACMGEvidence", backref="variant", uselist=False, cascade="all, delete-orphan")



# -----------------------------
# POPULATION FREQUENCY
# -----------------------------
class PopulationFrequency(Base):
    __tablename__ = "population_frequency"

    freq_id = Column(Integer, primary_key=True)
    variant_id = Column(Integer, ForeignKey("variants.variant_id"))

    source = Column(String(30), default="gnomAD")
    allele_frequency = Column(Float)
    date_checked = Column(TIMESTAMP, server_default=func.now())


# -----------------------------
# EVIDENCE HISTORY (TIMELINE)
# -----------------------------
class EvidenceHistory(Base):
    __tablename__ = "evidence_history"

    evidence_id = Column(Integer, primary_key=True)
    variant_id = Column(Integer, ForeignKey("variants.variant_id"))

    source = Column(String(50))            # ClinVar / PubMed / UniProt
    evidence_type = Column(String(50))     # classification / frequency / study
    old_value = Column(Text)
    new_value = Column(Text)

    date_checked = Column(TIMESTAMP, server_default=func.now())


# -----------------------------
# ALERTS
# -----------------------------
class Alert(Base):
    __tablename__ = "alerts"

    alert_id = Column(Integer, primary_key=True)
    variant_id = Column(Integer, ForeignKey("variants.variant_id"))

    alert_type = Column(String(50))         # classification_change, freq_change
    message = Column(Text)
    status = Column(String(20), default="unread")

    created_at = Column(TIMESTAMP, server_default=func.now())
    
    variant = relationship("Variant", back_populates="alerts")


# -----------------------------
# ACMG RULES (Updated for Strength)
# -----------------------------
class ACMGRule(Base):
    __tablename__ = "acmg_rules"

    rule_id = Column(Integer, primary_key=True)
    variant_id = Column(Integer, ForeignKey("variants.variant_id"))

    rule_code = Column(String(10))          # BA1, BS1, PP3, BP4
    
    # 🔴 TASK 9: Detailed Strength Storage
    strength = Column(String(20))           # Very Strong, Strong, Moderate, Supporting
    points = Column(Float)                  # 8.0, 4.0, 2.0, 1.0 (or negative)
    source = Column(String(50))             # Evidence Source (e.g., gnomAD, ClinVar)
    explanation = Column(Text)              # Reason for applying (e.g., PVS1 decision tree path)

    applied_at = Column(TIMESTAMP, server_default=func.now())


# -----------------------------
# ML PREDICTIONS
# -----------------------------
class MLPrediction(Base):
    __tablename__ = "ml_predictions"

    prediction_id = Column(Integer, primary_key=True)
    variant_id = Column(Integer, ForeignKey("variants.variant_id"))

    pathogenicity_score = Column(Float)     # 0.0 – 1.0
    predicted_class = Column(String(30))    # Likely Pathogenic / Benign
    model_version = Column(String(20))

    created_at = Column(TIMESTAMP, server_default=func.now())


# -----------------------------
# AUTOMATED ACMG ENGINE EVIDENCE
# -----------------------------
class ACMGEvidence(Base):
    __tablename__ = "acmg_evidence"

    evidence_id = Column(Integer, primary_key=True)
    variant_id = Column(Integer, ForeignKey("variants.variant_id"), unique=True)

    # ── CLINICAL SAFETY FIELDS (Safety Refactor) ──────────────────────────

    # FIX 1: Tracks whether computational scores came from a real API or fallback.
    # Values: "real" | "fallback" | None (treated as unknown → blocked)
    # The ACMG engine checks this before applying PP3 or BP4.
    # FALLBACK DATA MUST NEVER TRIGGER ACMG RULES.
    computational_source = Column(String(10))   # "real" | "fallback"

    # FIX 4: Inheritance mode — required for inheritance-aware PM2 thresholds.
    # Values: "AD" | "AR" | "X-linked" | "unknown"
    # If unknown → PM2 is NOT applied.
    inheritance = Column(String(20))   # "AD" | "AR" | "X-linked" | "unknown"

    # FIX 5: Whether the gene has a curated missense disease mechanism.
    # True only if confirmed by ClinGen/curated source.
    # Controls PP2 eligibility.
    gene_missense_mechanism = Column(Boolean, default=False)

    # 📜 FIX 1 (SENIOR): Gene-Disease Validity
    # "Definitive" | "Strong" | "Moderate" | "Limited" | "No Known Relationship"
    gene_disease_validity = Column(String(50))

    # 🧬 FIX 2 (SENIOR): De Novo Confirmation Status
    # "confirmed" | "assumed" | "unknown"
    denovo_status = Column(String(20), default="unknown")

    # 🎯 FIX 3 (SENIOR): PM1 Hotspot / Functional Domain
    in_hotspot = Column(Boolean, default=False)
    in_critical_domain = Column(Boolean, default=False)
    domain_pathogenic_clustering = Column(Boolean, default=False)

    # ── 1️⃣ Population Data ────────────────────────────────────────────────
    gnomad_af = Column(Float)
    exac_af = Column(Float)
    thousand_genomes_af = Column(Float)
    max_population_af = Column(Float)
    is_common_variant = Column(Boolean, default=False)

    # ── 2️⃣ Computational Predictions (Tier 3 — supporting only) ──────────
    sift_score = Column(Float)
    polyphen_score = Column(Float)
    cadd_score = Column(Float)
    revel_score = Column(Float)
    splice_ai_score = Column(Float)

    # ── 3️⃣ Functional Evidence (Tier 1) ─────────────────────────────────
    functional_assay_result = Column(String(50))  # "damaging" | "neutral" | "unknown"
    assay_supports_pathogenic = Column(Boolean, default=False)
    assay_supports_benign = Column(Boolean, default=False)

    # 🧪 FIX 4 (SENIOR): Structured Assay Metadata
    # assay_type: "patient-derived" | "animal" | "cell-line" | "in-vitro"
    assay_type = Column(String(50))
    # replication: "single" | "multiple"
    assay_replication = Column(String(50))

    # ── 4️⃣ Gene & Variant Effect (for PVS1) ─────────────────────────────
    variant_effect = Column(String(50))           # "missense" | "frameshift" | "stop_gained"
    is_lof = Column(Boolean, default=False)       # PVS1 prerequisite
    gene_lof_mechanism = Column(Boolean, default=False)  # Curated LOF mechanism

    # PVS1 decision tree prereqs
    is_last_exon = Column(Boolean, default=False)
    percent_transcript_affected = Column(Float)
    region_critical = Column(Boolean, default=False) # SVI 2020 PVS1 branch

    # 📏 FIX 5 (SENIOR): PM4 Protein Length Changes
    is_inframe_indel = Column(Boolean, default=False)
    is_stoploss = Column(Boolean, default=False)
    constrained_region_affected = Column(Boolean, default=False)

    # ── 🧬 gnomAD Constraint Scores ───────────────────────────────────────
    oe_lof = Column(Float)       # Observed/Expected LOF (lower = more intolerant)
    mis_z = Column(Float)        # Missense Z-Score (higher = more constrained)

    # ── 5️⃣ Clinical Databases (Tier 1) ──────────────────────────────────
    clinvar_significance = Column(String(150))
    clinvar_review_status = Column(String(100))
    clinvar_stars = Column(Integer, default=0)       # Stars from ClinVar review
    same_aa_change_pathogenic = Column(Boolean, default=False)  # PS1

    # ClinVar classification text (used for BP6)
    clinvar_classification = Column(String(100))     # e.g. "Benign", "Pathogenic"
    clinvar_conflict = Column(Boolean, default=False) # True if conflicting submissions

    # ── 6️⃣ Family / Segregation Data (Tier 1) ───────────────────────────
    # is_denovo is replaced by denovo_status (FIX 2)
    parents_unaffected = Column(Boolean, default=False)
    segregation_count = Column(Integer, default=0)

    # ── 7️⃣ Phenotype (Tier 4 — context only) ────────────────────────────
    phenotype_match_score = Column(Float)  # PP4

    updated_at = Column(TIMESTAMP, server_default=func.now())
