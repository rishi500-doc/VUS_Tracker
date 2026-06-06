import requests
import os
import logging

logger = logging.getLogger(__name__)

OMIM_API_KEY = os.getenv("OMIM_API_KEY")

def fetch_omim_disease_info(gene):
    """
    Fetch OMIM phenotype information.
    If API key is available, uses official API.
    Otherwise, provides fallback gene-disease association data.
    """
    
    if not gene:
        return None
    
    gene = gene.strip().upper()

    # Try official API if key is available
    if OMIM_API_KEY:
        url = "https://api.omim.org/api/entry/search"
        params = {
            "search": gene,
            "format": "json",
            "apiKey": OMIM_API_KEY
        }

        try:
            r = requests.get(url, params=params, timeout=10)
            if r.status_code == 200:
                data = r.json()
                entries = data.get("omim", {}).get("entryList", [])

                if entries:
                    entry = entries[0]["entry"]
                    return {
                        "source": "OMIM API",
                        "phenotype": entry.get("titles", {}).get("preferredTitle"),
                        "inheritance": entry.get("inheritance", "Not specified"),
                        "mimNumber": entry.get("mimNumber"),
                        "status": "api_success"
                    }
        except Exception as e:
            logger.warning(f"OMIM API error: {e}")
    
    # Fallback: Use curated gene-disease associations
    # This is a subset of well-known disease genes
    known_gene_diseases = {
        "BRCA1": {
            "phenotype": "Breast-ovarian cancer, familial, susceptibility to, 1",
            "inheritance": "Autosomal dominant",
            "mimNumber": "604370",
            "mechanism": "Loss of function"
        },
        "BRCA2": {
            "phenotype": "Breast-ovarian cancer, familial, susceptibility to, 2",
            "inheritance": "Autosomal dominant",
            "mimNumber": "612555",
            "mechanism": "Loss of function"
        },
        "TP53": {
            "phenotype": "Li-Fraumeni syndrome",
            "inheritance": "Autosomal dominant",
            "mimNumber": "151623",
            "mechanism": "Loss of function"
        },
        "SCN3A": {
            "phenotype": "Epileptic encephalopathy, early infantile, 62",
            "inheritance": "Autosomal dominant",
            "mimNumber": "617938",
            "mechanism": "Gain of function / Loss of function"
        },
        "SCN1A": {
            "phenotype": "Dravet syndrome; Generalized epilepsy with febrile seizures plus",
            "inheritance": "Autosomal dominant",
            "mimNumber": "607208",
            "mechanism": "Loss of function"
        },
        "CFTR": {
            "phenotype": "Cystic fibrosis",
            "inheritance": "Autosomal recessive",
            "mimNumber": "602421",
            "mechanism": "Loss of function"
        },
        "DMD": {
            "phenotype": "Duchenne muscular dystrophy; Becker muscular dystrophy",
            "inheritance": "X-linked recessive",
            "mimNumber": "300377",
            "mechanism": "Loss of function"
        },
        "ATP1A2": {
            "phenotype": "Familial hemiplegic migraine type 2",
            "inheritance": "Autosomal dominant",
            "mimNumber": "602481",
            "mechanism": "Loss of function"
        },
        "MECP2": {
            "phenotype": "Rett syndrome",
            "inheritance": "X-linked dominant",
            "mimNumber": "300005",
            "mechanism": "Loss of function"
        },
        "CDKL5": {
            "phenotype": "Epileptic encephalopathy, early infantile, 2",
            "inheritance": "X-linked dominant",
            "mimNumber": "300203",
            "mechanism": "Loss of function"
        }
    }
    
    if gene in known_gene_diseases:
        info = known_gene_diseases[gene]
        return {
            "source": "OMIM (Curated)",
            "phenotype": info["phenotype"],
            "inheritance": info["inheritance"],
            "mimNumber": info["mimNumber"],
            "mechanism": info.get("mechanism", "Not specified"),
            "status": "curated_fallback"
        }
    
    # Generic fallback for any gene
    return {
        "source": "OMIM (Generic)",
        "phenotype": f"{gene}-related disorder (specific phenotype requires OMIM API key)",
        "inheritance": "Refer to OMIM database",
        "mimNumber": "N/A",
        "note": "Limited information available without OMIM API key. Gene may be associated with genetic disorders.",
        "status": "generic_fallback",
        "recommendation": "Add OMIM_API_KEY to .env for detailed phenotype information"
    }

