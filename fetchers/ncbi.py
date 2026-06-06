import requests

def fetch_ncbi_gene_summary(gene):
    """
    Fetch gene summary from NCBI using E-utilities
    """
    try:
        # Step 1: Search gene
        search_url = (
            "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi"
            "?db=gene&retmode=json&term=" + gene
        )
        search_resp = requests.get(search_url, timeout=10).json()
        gene_ids = search_resp["esearchresult"]["idlist"]

        if not gene_ids:
            return None

        gene_id = gene_ids[0]

        # Step 2: Fetch summary
        summary_url = (
            "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esummary.fcgi"
            f"?db=gene&id={gene_id}&retmode=json"
        )
        summary_resp = requests.get(summary_url, timeout=10).json()

        return summary_resp["result"][gene_id]["summary"]

    except Exception as e:
        return None
