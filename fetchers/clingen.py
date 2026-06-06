import requests
import logging

logger = logging.getLogger(__name__)

def fetch_clingen_evidence(gene):
    """
    Fetch ClinGen gene-disease validity evidence.
    Uses public ClinGen API with fallback to curated data.
    """
    
    if not gene:
        return None
    
    gene = gene.strip().upper()
    
    # Try ClinGen API (updated endpoint)
    try:
        # ClinGen Gene Validity API endpoint
        url = "https://search.clinicalgenome.org/kb/gene-validity"
        params = {"gene": gene}
        
        headers = {
            "Accept": "application/json",
            "User-Agent": "VUS-Tracker/1.0"
        }
        
        r = requests.get(url, params=params, headers=headers, timeout=10)
        
        if r.status_code == 200:
            try:
                data = r.json()
                docs = data.get("response", {}).get("docs", [])
                
                if docs:
                    d = docs[0]
                    classification = d.get("classification", "")
                    
                    # Check if classification suggests LOF mechanism
                    is_lof_mechanism = "Definitive" in classification or "Strong" in classification
                    
                    return {
                        "source": "ClinGen API",
                        "gene": gene,
                        "classification": classification,
                        "disease": d.get("disease_label"),
                        "mechanism_suggests_lof": is_lof_mechanism,
                        "status": "api_success"
                    }
            except Exception as e:
                logger.warning(f"ClinGen API JSON parsing error: {e}")
    
    except Exception as e:
        logger.warning(f"ClinGen API error: {e}")
    
    # Fallback: Curated gene-disease validity for known genes
    known_clingen_genes = {
        "BRCA1": {
            "classification": "Definitive",
            "disease": "Hereditary breast and ovarian cancer syndrome",
            "mechanism_suggests_lof": True,
            "moi": "Autosomal dominant"
        },
        "BRCA2": {
            "classification": "Definitive",
            "disease": "Hereditary breast and ovarian cancer syndrome",
            "mechanism_suggests_lof": True,
            "moi": "Autosomal dominant"
        },
        "TP53": {
            "classification": "Definitive",
            "disease": "Li-Fraumeni syndrome",
            "mechanism_suggests_lof": True,
            "moi": "Autosomal dominant"
        },
        "SCN1A": {
            "classification": "Definitive",
            "disease": "Dravet syndrome",
            "mechanism_suggests_lof": True,
            "moi": "Autosomal dominant"
        },
        "SCN3A": {
            "classification": "Moderate",
            "disease": "Epileptic encephalopathy",
            "mechanism_suggests_lof": False,
            "moi": "Autosomal dominant"
        },
        "CFTR": {
            "classification": "Definitive",
            "disease": "Cystic fibrosis",
            "mechanism_suggests_lof": True,
            "moi": "Autosomal recessive"
        },
        "DMD": {
            "classification": "Definitive",
            "disease": "Duchenne muscular dystrophy",
            "mechanism_suggests_lof": True,
            "moi": "X-linked"
        },
        "ATP1A2": {
            "classification": "Definitive",
            "disease": "Familial hemiplegic migraine",
            "mechanism_suggests_lof": True,
            "moi": "Autosomal dominant"
        },
        "MECP2": {
            "classification": "Definitive",
            "disease": "Rett syndrome",
            "mechanism_suggests_lof": True,
            "moi": "X-linked dominant"
        },
        "CDKL5": {
            "classification": "Definitive",
            "disease": "CDKL5 deficiency disorder",
            "mechanism_suggests_lof": True,
            "moi": "X-linked dominant"
        }
    }
    
    if gene in known_clingen_genes:
        info = known_clingen_genes[gene]
        return {
            "source": "ClinGen (Curated)",
            "gene": gene,
            "classification": info["classification"],
            "disease": info["disease"],
            "mechanism_suggests_lof": info["mechanism_suggests_lof"],
            "mode_of_inheritance": info["moi"],
            "status": "curated_fallback"
        }
    
    # Generic fallback for any gene
    return {
        "source": "ClinGen (Generic)",
        "gene": gene,
        "classification": "Not curated",
        "disease": f"{gene}-related disorder (check ClinGen website for details)",
        "mechanism_suggests_lof": False,
        "note": "Gene not in curated ClinGen list. May have limited evidence.",
        "status": "generic_fallback",
        "recommendation": "Check https://clinicalgenome.org for latest curation status"
    }

