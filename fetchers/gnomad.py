import requests
import logging

logger = logging.getLogger(__name__)

def fetch_gnomad_frequency(chrom, pos, ref, alt):
    """
    Fetch allele frequency from gnomAD.
    Checks gnomAD v3 (Genomes) and falls back to v2.1.1 (Exomes) for better coverage.
    """
    url = "https://gnomad.broadinstitute.org/api"
    
    # Normalize coordinates
    c_raw = str(chrom).lower().replace("chr", "").strip()
    p_raw = str(pos).strip()
    r_raw = str(ref).strip().upper()
    a_raw = str(alt).strip().upper()

    v3_id = f"chr{c_raw}-{p_raw}-{r_raw}-{a_raw}"
    v2_id = f"{c_raw}-{p_raw}-{r_raw}-{a_raw}"
    
    logger.info(f"  gnomAD: Querying v3({v3_id}) and v2({v2_id})")

    # Try v3 first (Genomes)
    query_v3 = """
    query VariantQuery($variantId: String!) {
      variant(variantId: $variantId, dataset: gnomad_r3) {
        genome { ac an }
      }
    }
    """
    # Try v2 as fallback (Exomes)
    query_v2 = """
    query VariantQuery($variantId: String!) {
      variant(variantId: $variantId, dataset: gnomad_r2_1) {
        exome { ac an }
      }
    }
    """

    for query, vid in [(query_v3, v3_id), (query_v2, v2_id)]:
        try:
            r = requests.post(url, json={"query": query, "variables": {"variantId": vid}}, timeout=15)
            if r.ok:
                resp_json = r.json()
                if "errors" in resp_json: continue
                
                data = resp_json.get("data", {}).get("variant")
                if data:
                    stats = data.get("genome") or data.get("exome")
                    if stats and stats.get("an", 0) > 0:
                        freq = stats["ac"] / stats["an"]
                        logger.info(f"  gnomAD: Found variant in {vid}, AF={freq}")
                        return freq
        except Exception as e:
            logger.debug(f"gnomAD fetch error for {vid}: {e}")
            continue
            
    return None

def fetch_gnomad_constraint(gene_symbol):
    """
    Fetch gene constraint metrics (z-score, pLI) for PP2.
    """
    url = "https://gnomad.broadinstitute.org/api"
    
    for assembly in ["GRCh37", "GRCh38"]:
        query = """
        query GeneConstraint($gene: String!, $assembly: ReferenceGenomeId!) {
          gene(gene_symbol: $gene, reference_genome: $assembly) {
            gnomad_constraint {
              mis_z
              oe_lof
              pLI
            }
          }
        }
        """
        try:
            r = requests.post(
                url,
                json={
                    "query": query, 
                    "variables": {"gene": gene_symbol, "assembly": assembly}
                },
                timeout=12
            )
            if r.status_code == 200:
                data = r.json()
                gene_data = data.get("data", {}).get("gene")
                if gene_data:
                    constraints = gene_data.get("gnomad_constraint")
                    if constraints and constraints.get("mis_z") is not None:
                        logger.info(f"  gnomAD: Found constraint for {gene_symbol} in {assembly} (mis_z={constraints.get('mis_z')})")
                        return constraints
        except Exception as e:
            logger.debug(f"gnomAD constraint fetch error for {gene_symbol} ({assembly}): {e}")
            
    return None
