import requests

def fetch_uniprot_annotation(gene):
    """
    Fetch real UniProt functional annotation using UniProt REST API
    """

    url = "https://rest.uniprot.org/uniprotkb/search"
    params = {
        "query": f"gene:{gene} AND organism_id:9606",
        "format": "json",
        "fields": "protein_name,cc_function"
    }

    try:
        r = requests.get(url, params=params, timeout=10)
        if r.status_code != 200:
            return None

        data = r.json()
        results = data.get("results")

        if not results:
            return None

        entry = results[0]
        comments = entry.get("comments", [])

        for c in comments:
            if c.get("commentType") == "FUNCTION":
                texts = c.get("texts", [])
                if texts:
                    return texts[0].get("value")

        return "Function annotation available (no detailed text)"

    except Exception as e:
        return None
