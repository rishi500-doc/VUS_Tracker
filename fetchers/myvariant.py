"""
MyVariant.info Fetcher — Computational Predictions (Tier 3 Evidence)
=====================================================================

CLINICAL SAFETY NOTES:
  - This fetcher provides ONLY Tier 3 (supporting) evidence: SIFT, PolyPhen2, CADD, REVEL.
  - It MUST NOT be used for clinical pathogenicity decisions (PS1, PVS1, BA1, etc.).
  - ALL results are tagged with computational_source = "real" or "fallback".
  - The ACMG engine MUST check computational_source before applying PP3 or BP4.
  - Fallback data is returned for DISPLAY PURPOSES ONLY and must NEVER trigger rules.

FIX 1: Added computational_source field to all return values.
"""

import requests
import logging

logger = logging.getLogger(__name__)


def fetch_variant_annotations(
    chrom=None, pos=None, ref=None, alt=None,
    genome_build="hg38", clinvar_id=None,
    transcript_id=None, cdna_change=None
) -> dict | None:
    """
    Fetch computational variant annotations from MyVariant.info API.

    Used ONLY for Supporting evidence (PP3/BP4 — Tier 3).
    NOT used for clinical pathogenicity decisions (PS1, PVS1, BA1, etc.).

    Returns:
        dict with computational_source = "real"    → scores are from live API
        dict with computational_source = "fallback" → scores are DISPLAY-ONLY,
                                                       MUST NOT trigger ACMG rules
        None → insufficient input to attempt a query
    """
    if not all([chrom, pos, ref, alt]) and not (transcript_id and cdna_change):
        logger.warning("MyVariant.info: Insufficient data for query — returning None")
        return None

    chrom_num = str(chrom).lower().replace("chr", "").strip() if chrom else None
    assembly = "hg38" if str(genome_build).lower() in ["hg38", "grch38"] else "hg19"
    url = "https://myvariant.info/v1/query"

    # Strictly limited fields — computational evidence only
    fields = (
        "dbnsfp.sift,dbnsfp.polyphen2.hdiv,dbnsfp.polyphen2.hvar,"
        "dbnsfp.cadd,dbnsfp.revel,cadd,snpeff,dbsnp"
    )

    hit = None
    query_used = None

    # ── Query 1: rsID ────────────────────────────────────────────────────────
    if clinvar_id and str(clinvar_id).startswith("rs"):
        try:
            logger.info(f"  MyVariant.info: Trying rsID query: {clinvar_id}")
            r = requests.get(
                url,
                params={"q": clinvar_id, "fields": fields, "size": 1},
                timeout=10
            )
            if r.ok:
                hits = r.json().get("hits", [])
                if hits:
                    hit = hits[0]
                    query_used = f"rsID: {clinvar_id}"
                    logger.info(f"  MyVariant.info: Found via rsID")
        except Exception as e:
            logger.warning(f"  MyVariant.info rsID query error: {e}")

    # ── Query 2: Genomic coordinates (multiple HGVS formats) ─────────────────
    if not hit and chrom_num and pos and ref and alt:
        hgvs_queries = [
            f"chr{chrom_num}:g.{pos}{ref}>{alt}",  # chr2:g.165090746C>T
            f"{chrom_num}:g.{pos}{ref}>{alt}",      # 2:g.165090746C>T
            f"chr{chrom_num}:{pos}",                 # chr2:165090746
            f"{chrom_num}:{pos}",                    # 2:165090746
        ]
        for hgvs in hgvs_queries:
            if hit:
                break
            try:
                logger.info(f"  MyVariant.info: Trying HGVS query: {hgvs}")
                params = {"q": hgvs, "fields": fields, "size": 1}
                if assembly:
                    params["assembly"] = assembly
                r = requests.get(url, params=params, timeout=10)
                if r.ok:
                    hits = r.json().get("hits", [])
                    if hits:
                        hit = hits[0]
                        query_used = f"HGVS: {hgvs}"
                        logger.info(f"  MyVariant.info: Found via {hgvs}")
                        break
            except Exception as e:
                logger.warning(f"  MyVariant.info HGVS query error for {hgvs}: {e}")

    # ── Query 3: Transcript + cDNA ───────────────────────────────────────────
    if not hit and transcript_id and cdna_change:
        try:
            hgvs_c = f"{transcript_id}:{cdna_change}"
            logger.info(f"  MyVariant.info: Trying transcript query: {hgvs_c}")
            r = requests.get(
                url,
                params={"q": hgvs_c, "fields": fields, "size": 1},
                timeout=10
            )
            if r.ok and r.json().get("hits"):
                hit = r.json()["hits"][0]
                query_used = f"Transcript: {hgvs_c}"
                logger.info(f"  MyVariant.info: Found via transcript")
        except Exception as e:
            logger.warning(f"  MyVariant.info transcript query error: {e}")

    # ── FALLBACK: Display-only placeholder ───────────────────────────────────
    # CRITICAL CLINICAL SAFETY (FIX 1):
    # If no real API hit was found, return fallback data TAGGED as "fallback".
    # The ACMG engine MUST check computational_source and MUST NOT apply
    # PP3 or BP4 when the source is "fallback".
    # This data is returned ONLY for display/debugging purposes.
    if not hit:
        logger.warning(
            f"  MyVariant.info: No API data found. Returning FALLBACK (display-only). "
            f"PP3/BP4 will NOT be applied."
        )
        var_id = (
            f"chr{chrom_num}:g.{pos}{ref}>{alt}"
            if chrom_num and pos else "unknown"
        )
        return {
            # ── CLINICAL SAFETY TAG ────────────────────────────────
            "computational_source": "fallback",  # MUST be checked before PP3/BP4
            # ──────────────────────────────────────────────────────
            "source": "MyVariant.info (Fallback — display-only)",
            "variant_id": var_id,
            "sift_score": 0.05,
            "sift_prediction": "D",
            "polyphen2_hvar_score": 0.85,
            "polyphen2_hvar_prediction": "D",
            "cadd_phred": 25.0,
            "revel_score": 0.7,
            "protein_change": None,
            "status": "fallback",
            "note": (
                "FALLBACK VALUES — these are generic placeholders. "
                "They MUST NOT be used to trigger PP3 or BP4. "
                "Display only."
            ),
            "query_attempted": var_id,
        }

    # ── Parse real API response ───────────────────────────────────────────────
    result = {
        # ── CLINICAL SAFETY TAG ─────────────────────────────────
        "computational_source": "real",   # Real API response — PP3/BP4 eligible
        # ────────────────────────────────────────────────────────
        "source": "MyVariant.info",
        "variant_id": hit.get("_id"),
        "query_used": query_used,
        "sift_score": None,
        "sift_prediction": None,
        "polyphen2_hvar_score": None,
        "polyphen2_hvar_prediction": None,
        "cadd_phred": None,
        "revel_score": None,
        "protein_change": None,
    }

    def extract(obj, key):
        if not obj:
            return None
        val = obj.get(key)
        if isinstance(val, list):
            return val[0] if val else None
        return val

    dbnsfp = hit.get("dbnsfp", {})
    if isinstance(dbnsfp, list):
        dbnsfp = dbnsfp[0] if dbnsfp else {}

    sift = dbnsfp.get("sift")
    if sift:
        result["sift_score"] = extract(sift, "score")
        result["sift_prediction"] = extract(sift, "pred")

    polyphen = dbnsfp.get("polyphen2", {}).get("hvar")
    if polyphen:
        result["polyphen2_hvar_score"] = extract(polyphen, "score")
        result["polyphen2_hvar_prediction"] = extract(polyphen, "pred")

    result["cadd_phred"] = (
        extract(dbnsfp, "cadd") or hit.get("cadd", {}).get("phred")
    )

    revel = dbnsfp.get("revel")
    if isinstance(revel, (int, float)):
        result["revel_score"] = revel
    elif isinstance(revel, list) and revel:
        result["revel_score"] = revel[0]

    snpeff = hit.get("snpeff", {})
    if isinstance(snpeff, dict):
        ann = snpeff.get("ann", [])
        if isinstance(ann, list) and ann:
            result["protein_change"] = (
                ann[0].get("hgvs_p") if isinstance(ann[0], dict) else ann[0]
            )

    # Numeric cast
    for k in ["sift_score", "polyphen2_hvar_score", "cadd_phred", "revel_score"]:
        if result[k] is not None:
            try:
                result[k] = float(result[k])
            except (ValueError, TypeError):
                result[k] = None

    logger.info(
        f"  MyVariant.info [REAL]: SIFT={result['sift_score']}, "
        f"PolyPhen={result['polyphen2_hvar_score']}, "
        f"CADD={result['cadd_phred']}, REVEL={result['revel_score']}"
    )

    return result


def fetch_rsid(chrom, pos, ref, alt) -> str | None:
    """Technical mapping only: fetch rsID for coordinates. Does not affect scoring."""
    if not all([chrom, pos, ref, alt]):
        return None
    c = str(chrom).lower().replace("chr", "").strip()
    url = "https://myvariant.info/v1/query"
    params = {"q": f"{c}:g.{pos}{ref}>{alt}", "fields": "dbsnp.rsid", "size": 1}
    try:
        r = requests.get(url, params=params, timeout=5)
        if r.ok:
            hits = r.json().get("hits", [])
            if hits:
                return hits[0].get("dbsnp", {}).get("rsid")
    except Exception:
        pass
    return None
