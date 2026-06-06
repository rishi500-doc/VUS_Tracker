from apscheduler.schedulers.background import BackgroundScheduler
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from database.models import (
    Variant,
    PopulationFrequency,
    EvidenceHistory,
    Alert,
    ACMGRule,
    MLPrediction,
    ACMGEvidence
)
import json
from datetime import datetime
from ai.rag_engine import rag_engine
import logging
import time
import random

# logging.basicConfig is enough, propagation will handle the rest
logger = logging.getLogger(__name__)




# Existing fetchers
from fetchers.clinvar import fetch_clinvar_classification, check_clinvar_ps1, fetch_clinvar_by_coords
from fetchers.gnomad import fetch_gnomad_frequency, fetch_gnomad_constraint



from fetchers.pubmed import fetch_pubmed_evidence
from fetchers.uniprot import fetch_uniprot_annotation

# ✅ New fetchers
from fetchers.ncbi import fetch_ncbi_gene_summary
from fetchers.lovd import fetch_lovd_variant_info
from fetchers.omim import fetch_omim_disease_info
from fetchers.clingen import fetch_clingen_evidence
from fetchers.google_scholar import fetch_google_scholar_feed
from fetchers.franklin import fetch_franklin_info
from fetchers.myvariant import fetch_variant_annotations, fetch_rsid

from acmg.rules import apply_acmg_rules
from acmg.gene_config import get_gene_validity
# NOTE: classify_variant() is DEPRECATED and MUST NOT be imported or called.
# Use apply_acmg_rules() exclusively (FIX 2 — single classification engine).

from ml.predictor import predict_variant


# ==================================================
# DATABASE CONNECTION (MATCH app.py)
# ==================================================
DATABASE_URL = "postgresql://postgres:rishi@localhost:5432/vus_tracker"

engine = create_engine(DATABASE_URL)
SessionLocal = sessionmaker(bind=engine)



# ✅ Global Status Tracking (for Dashboard Timer)
# Status: "idle" | "running"
FETCH_STATUS = {
    "status": "idle",
    "start_time": None,
    "target": "ALL",
    "message": "Idle"
}

def normalize_classification(c):
    """Normalize classifications to stay consistent (ClinVar uses long names, we use VUS)."""
    if not c: return "VUS"
    c_low = str(c).lower().strip()
    if c_low in ("vus", "uncertain significance", "uncertain", "uncertain_significance"):
        return "VUS"
    if c_low == "pathogenic": return "Pathogenic"
    if c_low == "likely pathogenic": return "Likely pathogenic"
    if c_low == "benign": return "Benign"
    if c_low == "likely benign": return "Likely benign"
    return c.title() # Default to Title Case

# ==================================================
# MAIN EVIDENCE FETCHER
# ==================================================
def run_evidence_fetchers(target_variant_id=None):
    FETCH_STATUS["status"] = "running"
    FETCH_STATUS["start_time"] = time.time()
    FETCH_STATUS["target"] = target_variant_id or "ALL"
    FETCH_STATUS["message"] = f"Initializing fetcher for {FETCH_STATUS['target']}..."

    logger.info(f"Thread started. Target ID: {target_variant_id or 'ALL'}")
    db = SessionLocal()

    try:
        if target_variant_id:
             variants = db.query(Variant).filter(Variant.variant_id == target_variant_id).all()
             logger.info(f"🔍 Running fetcher for specific variant ID: {target_variant_id}")
        else:
             variants = db.query(Variant).all()
        
        if not variants:
            logger.warning("No variants found in database")
            FETCH_STATUS["message"] = "No variants found. Exiting."
            FETCH_STATUS["status"] = "idle"
            return

        reclass_count = 0
        processed_count = 0

        for v in variants:
            processed_count += 1
            old_class = v.current_classification
            FETCH_STATUS["message"] = f"Processing Variant {v.variant_id} ({v.gene})..."
            logger.info(f"Processing variant {v.variant_id} - {v.gene}")
            
            # Normalize gene name for fetchers and logic (remove strand suffixes like '(+)')
            clean_gene = v.gene.split(' ')[0].split('(')[0].strip() if v.gene else None
            if clean_gene != v.gene:
                logger.info(f"  Normalized gene name: {v.gene} -> {clean_gene}")
            
            # Initialize fetcher variables to prevent UnboundLocalError
            franklin_data = None
            gs_data = None
            lovd_info = None
            clingen_status = None
            myvariant_data = None
            freq = None
            pubmed_count = 0
            new_class = None
            
            # Initialize Evidence Object EARLY
            evidence = db.query(ACMGEvidence).filter_by(variant_id=v.variant_id).first()
            if not evidence:
                evidence = ACMGEvidence(variant_id=v.variant_id)
                db.add(evidence)
            
            # Rate limit avoidance (Google Scholar & others)
            sleep_time = random.uniform(2, 5)
            time.sleep(sleep_time)

            # -----------------------------
            # 1️⃣ ClinVar Classification (STRUCTURED)
            # -----------------------------
            clinvar_data = None

            # Fetch from ClinVar using ID
            if v.clinvar_id:
                logger.info(f"  ClinVar: Fetching for ID {v.clinvar_id}...")
                FETCH_STATUS["message"] = f"({v.variant_id}) Fetching ClinVar..."
                clinvar_data = fetch_clinvar_classification(v.gene, v.cdna_change, v.clinvar_id)

            # Fallback: Coordinate-based lookup
            elif all([v.chromosome, v.position, v.ref, v.alt]):
                logger.info("  ClinVar: No direct ID, attempting coordinate resolution...")
                FETCH_STATUS["message"] = f"({v.variant_id}) ClinVar: Resolving coords..."
                clinvar_data = fetch_clinvar_by_coords(
                    v.chromosome,
                    v.position,
                    v.ref,
                    v.alt
                )

            # Handle structured ClinVar response
            if isinstance(clinvar_data, dict):
                raw_classification = clinvar_data.get("classification")
                classification = normalize_classification(raw_classification)
                stars = clinvar_data.get("stars", 0)
                has_conflict = clinvar_data.get("has_conflict", False)

                # Store in evidence model (for BP6 & engine use)
                evidence.clinvar_classification = classification
                evidence.clinvar_stars = stars
                evidence.clinvar_conflict = has_conflict

                logger.info(
                    f"  ClinVar: Classification={classification}, "
                    f"Stars={stars}, Conflict={has_conflict}"
                )

                # Update variant classification immediately if needed
                if classification and classification != v.current_classification:

                    logger.info(
                        f"  Classification changed "
                        f"{v.current_classification} -> {classification}"
                    )
                    FETCH_STATUS["message"] = f"({v.variant_id}) ClinVar Reclassified: {v.current_classification} ➔ {classification}"

                    db.add(EvidenceHistory(
                        variant_id=v.variant_id,
                        source="ClinVar",
                        evidence_type="classification",
                        old_value=v.current_classification,
                        new_value=classification
                    ))

                    significant_classes = [
                        "pathogenic",
                        "likely pathogenic",
                        "benign",
                        "likely benign"
                    ]

                    if str(classification).lower() in significant_classes:
                        db.add(Alert(
                            variant_id=v.variant_id,
                            alert_type="classification_change",
                            message=f"[{v.gene} {v.protein_change or ''}] ClinVar reclassified: {v.current_classification} → {classification}"
                        ))

                    v.current_classification = classification

            else:
                logger.info("  ℹ️ ClinVar: No structured classification found")



            # -----------------------------
            # 2️⃣ gnomAD Frequency
            # -----------------------------
            freq = None
            
            # ✅ Auto-Resolve Coordinates if missing
            if not all([v.chromosome, v.position, v.ref, v.alt]) and v.transcript_id and v.cdna_change:
                logger.info(f"  🔍 Resolving Coordinates for {v.transcript_id}:{v.cdna_change}...")
                try:
                    from fetchers.variant_mapper import resolve_genomic_coordinates
                    coords = resolve_genomic_coordinates(v.transcript_id, v.cdna_change)
                    if coords:
                        v.chromosome = coords['chrom']
                        v.position = coords['pos']
                        v.ref = coords['ref']
                        v.alt = coords['alt']
                        logger.info(f"      Resolved: Chr{v.chromosome}:{v.position} {v.ref}>{v.alt}")
                        db.add(v) # Update DB
                except Exception as e:
                    logger.error(f"     ❌ Resolution failed: {e}")

            if all([v.chromosome, v.position, v.ref, v.alt]):
                FETCH_STATUS["message"] = f"({v.variant_id}) Fetching gnomAD freq..."
                logger.info(f"  gnomAD: Fetching {v.chromosome}:{v.position} {v.ref}→{v.alt}")
                freq = fetch_gnomad_frequency(
                    chrom=v.chromosome,
                    pos=v.position,
                    ref=v.ref,
                    alt=v.alt
                )
                logger.info(f"  gnomAD: Frequency = {freq}")
                
            else:
                logger.info(f"  ℹ️ gnomAD: Skipped (Genomic coordinates not provided)")


            if freq is not None:
                db.add(PopulationFrequency(
                    variant_id=v.variant_id,
                    allele_frequency=freq
                ))

            # Fetch Constraint Scores for PP2
            constraint = None
            if clean_gene:
                constraint = fetch_gnomad_constraint(clean_gene)
                if constraint:
                   # Store new constraint fields
                   evidence.mis_z = constraint.get('mis_z')
                   logger.info(f"  gnomAD: Constraint mis_z={evidence.mis_z}")



            # -----------------------------
            # 3️⃣ PubMed Evidence
            # -----------------------------
            logger.info(f"  PubMed: Fetching publications for {clean_gene}...")
            pubmed_data = fetch_pubmed_evidence(clean_gene) if clean_gene else {"count": 0, "abstracts": []}
            pubmed_count = pubmed_data["count"]
            logger.info(f"  PubMed: {pubmed_count} publications for {clean_gene}")

            if pubmed_count > 0:
                db.add(EvidenceHistory(
                    variant_id=v.variant_id,
                    source="PubMed",
                    evidence_type="study",
                    old_value=None,
                    new_value=f"{pubmed_count} publications"
                ))
                
                # 🚀 Index in RAG (PubMed)
                for abstract in pubmed_data["abstracts"]:
                    try:
                        rag_engine.add_evidence(
                            collection_name="pubmed",
                            text=abstract,
                            metadata={
                                "source": "PubMed",
                                "gene": clean_gene,
                                "variant": str(v.variant_id),
                                "date": datetime.now().isoformat(),
                                "evidence_type": "literature"
                            }
                        )
                    except Exception as e:
                        logger.error(f"Failed to index PubMed abstract in RAG: {e}")


            # -----------------------------
            # 4️⃣ UniProt
            # -----------------------------
            if clean_gene:
                logger.info(f"  UniProt: Fetching annotation for {clean_gene}...")
                annotation = fetch_uniprot_annotation(clean_gene)
                if annotation:
                    logger.info(f"  UniProt: Found annotation (length: {len(annotation)} chars)")
                    db.add(EvidenceHistory(
                        variant_id=v.variant_id,
                        source="UniProt",
                        evidence_type="functional",
                        old_value=None,
                        new_value=annotation
                    ))
                    
                    # 🚀 Index in RAG (UniProt)
                    try:
                        rag_engine.add_evidence(
                            collection_name="uniprot",
                            text=annotation,
                            metadata={
                                "source": "UniProt",
                                "gene": clean_gene,
                                "variant": str(v.variant_id),
                                "date": datetime.now().isoformat(),
                                "evidence_type": "protein_function"
                            }
                        )
                    except Exception as e:
                        logger.error(f"Failed to index UniProt annotation in RAG: {e}")
                else:
                    logger.info(f"  UniProt: No annotation found")


            # =============================
            # ✅ NEW FETCHERS
            # =============================

            # 5️⃣ NCBI
            logger.info(f"  NCBI: Fetching gene summary for {clean_gene}...")
            ncbi_summary = fetch_ncbi_gene_summary(clean_gene)
            if ncbi_summary:
                logger.info(f"  NCBI: Found summary (length: {len(ncbi_summary)} chars)")
                db.add(EvidenceHistory(
                    variant_id=v.variant_id,
                    source="NCBI",
                    evidence_type="gene_summary",
                    old_value=None,
                    new_value=ncbi_summary
                ))
            else:
                logger.info(f"  NCBI: No summary found")


            # 6️⃣ LOVD
            logger.info(f"  LOVD: Fetching variant info for {clean_gene} {v.cdna_change}...")
            lovd_info = fetch_lovd_variant_info(clean_gene, v.cdna_change)
            if lovd_info:
                logger.info(f"  LOVD: Found variant info")
                db.add(EvidenceHistory(
                    variant_id=v.variant_id,
                    source="LOVD",
                    evidence_type="variant_database",
                    old_value=None,
                    new_value=json.dumps(lovd_info)
                ))
            else:
                logger.info(f"  LOVD: No variant info found")


            # 7️⃣ OMIM
            logger.info(f"  OMIM: Fetching disease info for {clean_gene}...")
            omim_info = fetch_omim_disease_info(clean_gene)
            if omim_info:
                logger.info(f"  OMIM: Found disease association")
                db.add(EvidenceHistory(
                    variant_id=v.variant_id,
                    source="OMIM",
                    evidence_type="disease_association",
                    old_value=None,
                    new_value=json.dumps(omim_info)
                ))
                
                # 🚀 Index in RAG (OMIM)
                try:
                    rag_text = f"Phenotype: {omim_info.get('phenotype')}\nInheritance: {omim_info.get('inheritance')}\nMIM#: {omim_info.get('mimNumber')}\nMechanism: {omim_info.get('mechanism', 'N/A')}"
                    rag_engine.add_evidence(
                        collection_name="omim",
                        text=rag_text,
                        metadata={
                            "source": "OMIM",
                            "gene": clean_gene,
                            "variant": str(v.variant_id),
                            "date": datetime.now().isoformat(),
                            "evidence_type": "phenotype"
                        }
                    )
                except Exception as e:
                    logger.error(f"Failed to index OMIM data in RAG: {e}")
            else:
                logger.info(f"  OMIM: No disease info found")


            # 8️⃣ ClinGen
            logger.info(f"  ClinGen: Fetching gene-disease validity for {clean_gene}...")
            clingen_status = fetch_clingen_evidence(clean_gene)
            if clingen_status:
                logger.info(f"  ClinGen: Found evidence - {clingen_status.get('classification', 'N/A')}")
                db.add(EvidenceHistory(
                    variant_id=v.variant_id,
                    source="ClinGen",
                    evidence_type="clinical_validity",
                    old_value=None,
                    new_value=json.dumps(clingen_status)
                ))
                
                # 🚀 Index in RAG (ClinGen)
                try:
                    rag_text = f"Classification: {clingen_status.get('classification')}\nDisease: {clingen_status.get('disease')}\nLOF Mechanism: {clingen_status.get('mechanism_suggests_lof')}"
                    rag_engine.add_evidence(
                        collection_name="clingen",
                        text=rag_text,
                        metadata={
                            "source": "ClinGen",
                            "gene": clean_gene,
                            "variant": str(v.variant_id),
                            "date": datetime.now().isoformat(),
                            "evidence_type": "clinical_validity"
                        }
                    )
                except Exception as e:
                    logger.error(f"Failed to index ClinGen data in RAG: {e}")
            else:
                logger.info(f"  ClinGen: No evidence found for {clean_gene}")


            # 9️⃣ Google Scholar
            if clean_gene:
                logger.info(f"  Google Scholar: Fetching for {clean_gene}...")
                gs_data = fetch_google_scholar_feed(clean_gene)
                if gs_data: # Store even if count is 0 if we have a link
                    logger.info(f"  Google Scholar: Found {gs_data.get('count', 0)} results")
                    db.add(EvidenceHistory(
                        variant_id=v.variant_id,
                        source="Google Scholar",
                        evidence_type="literature_search",
                        old_value=None,
                        new_value=json.dumps(gs_data)
                    ))
                else:
                    logger.info(f"  Google Scholar: No data returned")

            # 🔟 Franklin
            if all([v.chromosome, v.position, v.ref, v.alt]):
                logger.info(f"  Franklin: Fetching for {v.chromosome}:{v.position} {v.ref}→{v.alt}...")
                franklin_data = fetch_franklin_info(v.chromosome, v.position, v.ref, v.alt)
                if franklin_data:
                    logger.info(f"  Franklin: Found interpretation data")
                    db.add(EvidenceHistory(
                        variant_id=v.variant_id,
                        source="Franklin",
                        evidence_type="variant_interpretation",
                        old_value=None,
                        new_value=json.dumps(franklin_data)
                    ))
                else:
                    logger.info(f"  Franklin: No data found")
            else:
                logger.info(f"  ℹ️ Franklin: Skipped (Genomic coordinates not complete)")

            # 1️⃣1️⃣ MyVariant.info (Computational Predictions)
            myvariant_data = None
            myvariant_id = None  # To identify "self"
            
            # Try fetching predictions (uses Coords OR Transcript/cDNA)
            myvariant_data = fetch_variant_annotations(
                chrom=v.chromosome, 
                pos=v.position, 
                ref=v.ref, 
                alt=v.alt, 
                clinvar_id=v.clinvar_id,
                transcript_id=v.transcript_id,
                cdna_change=v.cdna_change
            )
            
            if myvariant_data:
                myvariant_id = myvariant_data.get("variant_id") # e.g. chr7:g.117123A>G
                logger.info(f"  MyVariant.info: SIFT={myvariant_data.get('sift_score')}, PolyPhen={myvariant_data.get('polyphen2_hvar_score')}, CADD={myvariant_data.get('cadd_phred')}")
                
                db.add(EvidenceHistory(
                    variant_id=v.variant_id,
                    source="MyVariant.info",
                    evidence_type="computational_predictions",
                    old_value=None,
                    new_value=json.dumps(myvariant_data)
                ))
            else:
                logger.info(f"  MyVariant.info: No predictions found")



            # -----------------------------
            # 9️⃣ NEW AUTOMATED ACMG ENGINE
            # -----------------------------
            
            # 1. Populate Evidence
            # Use REAL fetched data where available.
            
            # ✅ A. Population Frequency (BA1 / BS1 / PM2)
            if freq is not None:
                evidence.max_population_af = freq
                evidence.gnomad_af = freq
            else:
                evidence.max_population_af = None

            if v.variant_type:
                # Detect LoF types: nonsense, frameshift, canonical splice +/- 1, 2
                variant_type_lower = v.variant_type.lower()
                is_lof_type = any(x in variant_type_lower for x in ["nonsense", "stop_gained", "frameshift", "splice_donor", "splice_acceptor"])
                
                # Manual override for generic 'splice' if protein change shows canonical notation
                if not is_lof_type and "splice" in variant_type_lower:
                    if v.protein_change and any(x in str(v.protein_change).lower() for x in ["+1", "+2", "-1", "-2"]):
                        is_lof_type = True

                if is_lof_type:
                    evidence.is_lof = True
                    # Categorize for logic
                    if "nonsense" in variant_type_lower or "stop" in variant_type_lower: evidence.variant_effect = "stop_gained"
                    elif "frameshift" in variant_type_lower: evidence.variant_effect = "frameshift"
                    elif "splice" in variant_type_lower: evidence.variant_effect = "splice"
            
            # ✅ C. Gene Mechanism & Validity (SENIOR FIX 1)
            # ONLY trigger PVS1 if the gene is known for LOF disease mechanism (ClinGen/Curated)
            evidence.gene_lof_mechanism = False
            if clingen_status and clingen_status.get('mechanism_suggests_lof'):
                evidence.gene_lof_mechanism = True
                logger.info(f"  ClinGen confirms LOF mechanism for {clean_gene}")
            else:
                # Strict curated LOF Mechanism list
                lof_genes = ["BRCA1", "BRCA2", "TP53", "DMD", "CFTR", "ATP1A2", "SCN1A", "MECP2", "CDKL5"]
                if clean_gene and clean_gene.upper() in lof_genes:
                    evidence.gene_lof_mechanism = True

            # Senior Geneticist (FIX 1): Fetch Validity
            evidence.gene_disease_validity = get_gene_validity(clean_gene)
            logger.info(f"  Senior: Gene-Disease Validity for {clean_gene} = {evidence.gene_disease_validity}")

            # ✅ D. De Novo status (SENIOR FIX 2)
            # Map boolean is_denovo or Franklin/ClinVar text to structured denovo_status
            evidence.denovo_status = "unknown"
            raw_denovo = str(getattr(v, "is_denovo", "")).lower()
            if raw_denovo in ("true", "1", "yes"):
                # Without parental confirmation record, we assume but don't confirm
                evidence.denovo_status = "assumed"
            
            # Check Franklin for "confirmed" de novo
            if franklin_data and "de_novo" in str(franklin_data).lower():
                 if "confirmed" in str(franklin_data).lower():
                     evidence.denovo_status = "confirmed"
                 else:
                     evidence.denovo_status = "assumed"

            # ✅ E. PM1 Hotspot / Domain (SENIOR FIX 3)
            evidence.in_hotspot = False
            evidence.in_critical_domain = False
            evidence.domain_pathogenic_clustering = False

            if annotation:
                ann_low = annotation.lower()
                # Expanded keywords for critical domains (especially for ion channels/enzymes)
                critical_keywords = ["hotspot", "active site", "transmembrane", "pore-forming", "voltage-sensor", "repeat"]
                
                if any(kw in ann_low for kw in critical_keywords):
                    evidence.in_critical_domain = True
                    # Hotspots are more specific
                    if "hotspot" in ann_low or "active site" in ann_low:
                        evidence.in_hotspot = True
                    logger.info(f"  Senior: UniProt suggests critical domain/hotspot for {clean_gene}")

            # ✅ F. PM4 Protein Length Changes (SENIOR FIX 5)
            evidence.is_inframe_indel = False
            evidence.is_stoploss = False
            evidence.constrained_region_affected = False

            if v.variant_type:
                vt = v.variant_type.lower()
                if "inframe" in vt or "in-frame" in vt:
                    evidence.is_inframe_indel = True
                if "stoploss" in vt or "stop_lost" in vt:
                    evidence.is_stoploss = True
                
                # If length change and mis_z is high, assume constrained region
                if (evidence.is_inframe_indel or evidence.is_stoploss) and (evidence.mis_z or 0) > 3.0:
                    evidence.constrained_region_affected = True
                    logger.info("  Senior: Length change in constrained region (mis_z > 3)")

            # FIX 1 + FIX 4: Wire inheritance field
            # Normalize inheritance from variant record into the evidence object
            # so the PM2 inheritance-aware gate can read it.
            raw_inh = str(getattr(v, "inheritance_pattern", "") or "").lower()
            if "autosomal dominant" in raw_inh or raw_inh in ("ad", "dominant"):
                evidence.inheritance = "AD"
            elif "autosomal recessive" in raw_inh or raw_inh in ("ar", "recessive"):
                evidence.inheritance = "AR"
            elif "x-linked" in raw_inh or "x linked" in raw_inh:
                evidence.inheritance = "X-linked"
            else:
                evidence.inheritance = "unknown"

            # ✅ D. Computational Predictions (PP3/BP4 - Supporting Only)
            # CRITICAL SAFETY GATE (FIX 1):
            # Set computational_source on the evidence object BEFORE copying any scores.
            # If the data is fallback, DO NOT copy scores to evidence.
            # fallback data is display-only and must never trigger PP3/BP4.

            if myvariant_data:
                src = myvariant_data.get("computational_source", "fallback")
                evidence.computational_source = src  # "real" | "fallback"

                if src == "real":
                    # Only assign scores from REAL API data
                    for score_key, evidence_key in [
                        ('sift_score', 'sift_score'),
                        ('polyphen2_hvar_score', 'polyphen_score'),
                        ('cadd_phred', 'cadd_score'),
                        ('revel_score', 'revel_score')
                    ]:
                        if myvariant_data.get(score_key) is not None:
                            setattr(evidence, evidence_key, myvariant_data[score_key])
                    logger.info(f"  Computational scores applied (REAL data).")
                else:
                    # FALLBACK: Do NOT copy scores to evidence.
                    # Scores remain None so PP3/BP4 predicates fail safely.
                    logger.warning(
                        f"  SAFETY: MyVariant.info fallback data for variant "
                        f"{v.variant_id} — computational scores NOT applied "
                        f"to evidence (PP3/BP4 will NOT fire)."
                    )
            else:
                # No myvariant data at all — mark as unknown (blocked)
                evidence.computational_source = None
            
            # Fallback for Computational Scores from Franklin Data
            # SAFETY: Only apply Franklin scores if we have NO real MyVariant data.
            # Franklin scores are treated as "real" if they come from the Franklin API.
            if franklin_data and isinstance(franklin_data, dict) and evidence.computational_source != "real":
                f_scores = franklin_data.get('computational_scores', {})
                if f_scores:
                    # We only copy these if we don't already have real data
                    if not evidence.sift_score: evidence.sift_score = f_scores.get('sift')
                    if not evidence.polyphen_score: evidence.polyphen_score = f_scores.get('polyphen')
                    if not evidence.cadd_score: evidence.cadd_score = f_scores.get('cadd')
                    if not evidence.revel_score: evidence.revel_score = f_scores.get('revel')
                    # Mark as real (Franklin API response)
                    if any([evidence.sift_score, evidence.polyphen_score]):
                        evidence.computational_source = "real"
            evidence.same_aa_change_pathogenic = False
            evidence.clinvar_stars = 0

            if v.gene and v.protein_change:

                # 🔬 Primary Check: ClinVar (ClinGen-grade)
                ps1_valid, stars = check_clinvar_ps1(
                    v.gene,
                    v.protein_change,
                    v.clinvar_id,
                    v.cdna_change
                )

                if ps1_valid:
                    evidence.same_aa_change_pathogenic = True
                    evidence.clinvar_stars = stars
                    logger.info(f"  PS1 CONFIRMED via ClinVar with {stars} star(s)")

                # 🔬 Secondary fallback: LOVD (Supporting only — no stars)
                elif lovd_info and isinstance(lovd_info, dict):
                    lovd_class = str(lovd_info.get('clinical_relevance') or "").lower()

                    if lovd_class == "pathogenic":
                        evidence.same_aa_change_pathogenic = True
                        evidence.clinvar_stars = 1  # Conservative fallback
                        logger.info(
                            f"  PS1 (Supporting) via LOVD for {v.protein_change}"
                        )


            # ✅ F. Functional Evidence (PS3/BS3 - Strong)
            # Trigger PS3 ONLY if explicit 'damaging' (Strong) functional study result is found.
            # STRICT: Removed automatic inference from Franklin text/interpretations.
            # functional_assay_result must be set via manual curation or dedicated functional field.
            evidence.assay_supports_pathogenic = False
            evidence.assay_supports_benign = False
            
            # Note: We keep existing functional_assay_result if it was already set (e.g. manually)
            if evidence.functional_assay_result == "damaging":
                evidence.assay_supports_pathogenic = True
            elif evidence.functional_assay_result == "benign":
                evidence.assay_supports_benign = True
            else:
                evidence.functional_assay_result = "unknown"

            # ✅ G. Segregation (PP1) & Phenotype (PP4)
            # Ensure any data manually entered in the DB is honored
            # (Assuming user might upload phenotype match scores or segregation counts via LabRecord/Dashboard)
            
            logger.info(f"  Evidence Wired: LOF={evidence.is_lof}, Gene-LoF={evidence.gene_lof_mechanism}, AF={evidence.max_population_af}, PS1={evidence.same_aa_change_pathogenic}, Assay={evidence.functional_assay_result}")


        # 2. Run Engine (STRICT CLINICAL MODE)
        # Use the new comprehensive engine
        FETCH_STATUS["message"] = f"({v.variant_id}) Running ACMG Engine..."
        logger.info("  running ACMG Engine...")

        triggered_rules_display = []
        rules_data = []  # Initialize to avoid scoping errors
        final_classification = "VUS"
        reasoning = ""
        score = 0
        acmg_count = 0  # ✅ Always initialize before try

        try:
            # Calculate
            acmg_result = apply_acmg_rules(evidence, v)

            if acmg_result:
                final_classification = normalize_classification(acmg_result.get("classification", "VUS"))
                score = acmg_result.get("score", 0)

                rules_data = acmg_result.get("rules", [])
                triggered_rules_display = [
                    r.get('code') for r in rules_data if isinstance(r, dict)
                ]

                reasoning_list = acmg_result.get("reasoning", [])
                reasoning = "\n".join(reasoning_list) if isinstance(reasoning_list, list) else str(reasoning_list)

                acmg_count = len(triggered_rules_display)

            logger.info(
                f"  ACMG Engine: {final_classification} "
                f"(Score: {score}) | Rules: {triggered_rules_display}"
            )

            # 3. Check for Reclassification
            existing_lower = str(v.current_classification).lower() if v.current_classification else ""
            new_lower = str(final_classification).lower()

            # ── PERSISTENCE BLOCK (ALWAYS UPDATE EVIDENCE) ───────────────────
            # We always want to show the latest fetched evidence on the dashboard,
            # even if the final classification is protected by the safety gate.
            v.acmg_criteria = ", ".join(triggered_rules_display) if triggered_rules_display else None
            v.acmg_score = score

            # Clear and update rule history
            db.query(ACMGRule).filter_by(variant_id=v.variant_id).delete()
            for r in rules_data:
                db.add(ACMGRule(
                    variant_id=v.variant_id,
                    rule_code=r.get('code'),
                    strength=r.get('strength'),
                    points=r.get('points'),
                    explanation=r.get('explanation'),
                    source="ACMG Engine"
                ))
            # ───────────────────────────────────────────────────────────────


            if final_classification != v.current_classification:
                logger.info(f"  Reclassified! {v.current_classification} -> {final_classification}")
                FETCH_STATUS["message"] = f"({v.variant_id}) Engine Reclassified: {v.current_classification} ➔ {final_classification}"

                db.add(EvidenceHistory(
                    variant_id=v.variant_id,
                    source="ACMG Engine",
                    evidence_type="reclassification",
                    old_value=v.current_classification,
                    new_value=f"{final_classification}\nScore: {score}\n{reasoning}"
                ))

                significant_classes = ["pathogenic", "likely pathogenic", "benign", "likely benign"]
                if str(final_classification).lower() in significant_classes:
                    db.add(Alert(
                        variant_id=v.variant_id,
                        alert_type="acmg_reclassification",
                        message=f"[{v.gene} {v.protein_change or ''}] ACMG reclassified: {v.current_classification} → {final_classification} (Score: {score})",
                        status="unread"
                    ))

                v.current_classification = final_classification

            else:
                logger.info(f"  ℹ️ Classification unchanged (remains {v.current_classification}).")
                FETCH_STATUS["message"] = f"({v.variant_id}) Engine: Unchanged ({v.current_classification})"

        except Exception as e:
            logger.error(f"  ❌ ACMG Engine Failed: {e}", exc_info=True)

        # 1️⃣2️⃣ ML PREDICTION (Moved outside except so it always runs)
        try:
            ml_score, predicted_class = predict_variant(
                allele_frequency=freq or 0,
                acmg_rule_count=acmg_count,
                pubmed_count=pubmed_count,
                variant_type=v.variant_type,
                zygosity=v.zygosity
            )
            # Convert native types
            ml_score = float(ml_score)

            db.add(MLPrediction(
                variant_id=v.variant_id,
                pathogenicity_score=ml_score,
                predicted_class=predicted_class,
                model_version="RF_v1"
            ))
        except Exception as ml_err:
            logger.error(f"  ❌ ML Prediction failed for variant {v.variant_id}: {ml_err}")

        # ✅ Commit per variant to ensure progress is saved
        try:
            db.commit()
            if v.current_classification != old_class:
                reclass_count += 1
        except Exception as commit_err:
            db.rollback()
            logger.error(f"  ❌ Failed to commit variant {v.variant_id}: {commit_err}")

    except Exception as e:
        logger.error(f"Scheduler fatal error: {e}", exc_info=True)

    finally:
        FETCH_STATUS["status"] = "idle"
        FETCH_STATUS["start_time"] = None
        db.close()
        FETCH_STATUS["message"] = f"Finished. Processed: {processed_count}, Reclassified: {reclass_count}."
        logger.info("Evidence fetcher completed")


# ==================================================
# SCHEDULER START
# ==================================================
def start_scheduler(run_immediately=False):
    import threading
    
    # Prevent duplicate schedulers
    # APScheduler manages its own state, but we ensure we don't start multiple.
    
    scheduler = BackgroundScheduler()
    # Fixed Weekly Schedule: Every Sunday at 2:00 AM
    scheduler.add_job(run_evidence_fetchers, "cron", day_of_week="sun", hour=2, minute=0)
    scheduler.start()
    
    if run_immediately:
        # 🛑 Check if already running
        for t in threading.enumerate():
            if t.name == "GlobalFetcher":
                logger.warning("⚠️ GlobalFetcher thread already running. Skipping startup launch.")
                return

        thread = threading.Thread(target=run_evidence_fetchers, name="GlobalFetcher", daemon=True)
        thread.start()
        logger.info("Immediate evidence fetcher started on startup")
