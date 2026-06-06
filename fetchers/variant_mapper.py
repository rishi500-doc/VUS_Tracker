import requests
import re
import logging

logger = logging.getLogger(__name__)

def fetch_coordinates_myvariant(hgvs_string):
    """
    Use MyVariant.info ONLY to resolve transcript:cDNA to genomic coordinates.
    This is a technical mapping tool, not a clinical decision tool.
    Supports comma or slash separated transcripts.
    """
    cdna_suffix = ""
    if ":" in hgvs_string:
        cdna_suffix = ":" + hgvs_string.split(":")[-1]
    
    transcripts = [t.strip() for t in re.split(r'[,/]', hgvs_string)]
    refined_queries = []
    for t in transcripts:
        if ":" not in t and cdna_suffix:
            refined_queries.append(t + cdna_suffix)
        else:
            refined_queries.append(t)
    
    url = "https://myvariant.info/v1/query"
    
    for q_base in refined_queries:
        queries = [q_base]
        if "." in q_base and ":" in q_base:
            parts = q_base.split(":")
            transcript_part = parts[0].split(".")[0]
            queries.append(f"{transcript_part}:{parts[1]}")

        for q in queries:
            try:
                logger.info(f"      Technical Mapping: Attempting coordinate resolution for {q}")
                params = {"q": q, "fields": "vcf,hg38,hg19"}
                r = requests.get(url, params=params, timeout=10)
                if r.ok:
                    data = r.json()
                    if "hits" in data and len(data["hits"]) > 0:
                        hit = data["hits"][0]
                        if "vcf" in hit:
                            return {
                                "chrom": str(hit["vcf"]["chr"]),
                                "pos": int(hit["vcf"]["pos"]),
                                "ref": str(hit["vcf"]["ref"]),
                                "alt": str(hit["vcf"]["alt"])
                            }
                        elif "hg38" in hit:
                            # Use HGVS if VCF is missing in the hit
                            return {
                                "chrom": str(hit["hg38"].get("chrom", "")),
                                "pos": int(hit["hg38"].get("start", 0)),
                                "ref": None,
                                "alt": None
                            }
            except Exception as e:
                logger.debug(f"      Mapping error for {q}: {e}")
    return None

def resolve_genomic_coordinates(transcript_id, cdna_change):
    """
    Resolve Genomic Coordinates (GRCh38/hg38) from Transcript and cDNA.
    Strictly for data fetching; does NOT affect ACMG reclassification directly.
    """
    if not transcript_id or not cdna_change:
        return None
        
    hgvs_query = f"{transcript_id}:{cdna_change}"
    
    # 1. Try MyVariant.info for coordinate resolution
    coords = fetch_coordinates_myvariant(hgvs_query)
    if coords:
        return coords

    # 2. Try Ensembl VEP API as fallback for coordinate resolution
    server = "https://rest.ensembl.org"
    ext = f"/variant_recoder/human/{hgvs_query}?"
    
    try:
        r = requests.get(server+ext, headers={ "Content-Type" : "application/json"}, timeout=10)
        if r.ok:
            decoded = r.json()
            if decoded and isinstance(decoded, list) and len(decoded) > 0:
                for entry in decoded:
                    for key, val in entry.items():
                        if isinstance(val, list):
                            for v in val:
                                if isinstance(v, str) and ":g." in v:
                                    parts = v.split(":g.")
                                    if len(parts) == 2:
                                        match = re.search(r"(\d+)([A-Za-z]+)>([A-Za-z]+)", parts[1])
                                        if match:
                                            chrom_acc = parts[0].split(".")[0]
                                            if "NC_0000" in chrom_acc:
                                                chrom_num = str(int(chrom_acc.replace("NC_0000", "")))
                                                return {
                                                    "chrom": chrom_num,
                                                    "pos": int(match.group(1)),
                                                    "ref": match.group(2),
                                                    "alt": match.group(3)
                                                }
    except Exception as e:
        logger.error(f"Ensembl resolution error for {hgvs_query}: {e}")

    return None

def parse_genomic_string(genomic_string):
    """
    Technical utility to parse chrN-POS[REF]>[ALT]
    """
    if not genomic_string:
        return None
    pattern = r"chr([0-9XxYyMm]+)-(\d+)([A-Za-z]+)>([A-Za-z]+)"
    match = re.search(pattern, str(genomic_string).strip())
    if match:
        return {
            "chrom": match.group(1),
            "pos": int(match.group(2)),
            "ref": match.group(3),
            "alt": match.group(4)
        }
    return None
