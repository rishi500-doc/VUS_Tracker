import requests
import logging

logger = logging.getLogger(__name__)


# ------------------------------
# Utility: Extract classification
# ------------------------------
def _extract_significance(value):
    if not value:
        return None
    if isinstance(value, str):
        return value
    if isinstance(value, list) and len(value) > 0:
        return _extract_significance(value[0])
    if isinstance(value, dict):
        return (
            value.get("description")
            or value.get("germline_classification")
            or value.get("clinical_significance")
        )
    return str(value)


# ------------------------------
# Utility: Map review status to stars
# ------------------------------
def _map_review_stars(review_status):
    if not review_status:
        return 0

    rs = review_status.lower()

    if "practice guideline" in rs:
        return 4
    elif "expert panel" in rs:
        return 3
    elif "multiple submitters" in rs:
        return 2
    elif "single submitter" in rs:
        return 1
    return 0


# ------------------------------
# Fetch ClinVar Classification (STRUCTURED)
# ------------------------------
def fetch_clinvar_classification(clinvar_id):
    """
    Returns structured ClinVar data:

    {
        "classification": str,
        "review_status": str,
        "stars": int,
        "has_conflict": bool
    }
    """

    if not clinvar_id:
        return None

    variation_id = None

    # -------------------------
    # Case 1: rsID lookup
    # -------------------------
    if str(clinvar_id).startswith("rs"):
        url = f"https://api.ncbi.nlm.nih.gov/variation/v0/refsnp/{clinvar_id.replace('rs','')}"
        try:
            r = requests.get(url, timeout=10)
            if r.ok:
                data = r.json()
                clinical = data.get("clinical_significance", {})
                classification = _extract_significance(clinical.get("description"))

                return {
                    "classification": classification,
                    "review_status": None,
                    "stars": 0,
                    "has_conflict": False
                }
        except Exception as e:
            logger.debug(f"ClinVar rsID lookup failed: {e}")

    # -------------------------
    # Case 2: Numeric Variation ID
    # -------------------------
    variation_id = str(clinvar_id).strip()

    if variation_id.isdigit():
        url = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esummary.fcgi"
        params = {"db": "clinvar", "id": variation_id, "retmode": "json"}

        try:
            r = requests.get(url, params=params, timeout=10)
            if not r.ok:
                return None

            data = r.json()
            record = data.get("result", {}).get(variation_id, {})

            raw_val = (
                record.get("germline_classification")
                or record.get("clinical_significance")
            )

            classification = _extract_significance(raw_val)
            review_status = record.get("review_status", "")
            stars = _map_review_stars(review_status)

            has_conflict = False
            if review_status and "conflict" in review_status.lower():
                has_conflict = True

            return {
                "classification": classification,
                "review_status": review_status,
                "stars": stars,
                "has_conflict": has_conflict
            }

        except Exception as e:
            logger.debug(f"ClinVar Variation ID lookup failed: {e}")

    return None

# ------------------------------
# PS1 Check (ClinGen-grade)
# ------------------------------
def check_clinvar_ps1(gene, protein_change, current_clinvar_id=None, current_cdna=None):
    """
    ClinGen-grade PS1 validation.

    Returns:
        (bool, int) → (ps1_valid, review_stars)

    Requirements:
    - Same amino acid change
    - Different nucleotide change
    - Pathogenic classification
    - No conflicts
    - Extract review stars
    """

    if not gene or not protein_change:
        return False, 0

    p_clean = str(protein_change).replace("p.", "").strip()

    term = f'"{gene}"[Gene Name] AND "{p_clean}"[Protein Change]'

    search_url = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi"

    try:
        r = requests.get(
            search_url,
            params={
                "db": "clinvar",
                "term": term,
                "retmode": "json",
                "retmax": 20
            },
            timeout=10
        )

        if not r.ok:
            return False, 0

        ids = r.json().get("esearchresult", {}).get("idlist", [])

        for variation_id in ids:

            # Skip same variant
            if current_clinvar_id and str(variation_id) == str(current_clinvar_id):
                continue

            summary_url = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esummary.fcgi"

            s = requests.get(
                summary_url,
                params={
                    "db": "clinvar",
                    "id": variation_id,
                    "retmode": "json"
                },
                timeout=10
            )

            if not s.ok:
                continue

            record = s.json().get("result", {}).get(str(variation_id), {})

            raw_val = (
                record.get("germline_classification")
                or record.get("clinical_significance")
            )

            classification = _extract_significance(raw_val)
            review_status = record.get("review_status", "")
            stars = _map_review_stars(review_status)

            # Reject conflicts
            if review_status and "conflict" in review_status.lower():
                continue

            # Must be strictly Pathogenic
            if not classification or classification.lower() != "pathogenic":
                continue

            # Check nucleotide difference
            hgvs_list = record.get("hgvs", [])
            found_cdna = None

            for hgvs_entry in hgvs_list:
                if "c." in hgvs_entry:
                    found_cdna = hgvs_entry.strip()
                    break

            if current_cdna and found_cdna:
                if str(current_cdna).strip() == str(found_cdna).strip():
                    continue  # same variant → not PS1

            logger.info(
                f"  🔬 PS1 VALIDATED: Variation {variation_id}, Stars={stars}"
            )

            return True, stars

    except Exception as e:
        logger.error(f"ClinVar PS1 search error: {e}")

    return False, 0


# ------------------------------
# Fetch ClinVar by coordinates
# ------------------------------
def fetch_clinvar_by_coords(chrom, pos, ref, alt):
    if not all([chrom, pos]):
        return None

    c = str(chrom).lower().replace("chr", "").strip()
    term = f"{c}[Chromosome] AND {pos}[Base Position for Assembly GRCh38]"

    url = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi"

    try:
        r = requests.get(
            url,
            params={"db": "clinvar", "term": term, "retmode": "json"},
            timeout=10
        )

        if r.ok:
            ids = r.json().get("esearchresult", {}).get("idlist", [])
            if ids:
                return fetch_clinvar_classification(ids[0])

    except Exception:
        pass

    return None
