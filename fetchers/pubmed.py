import requests
import xml.etree.ElementTree as ET

def fetch_pubmed_evidence(gene):
    """
    Search PubMed for gene + variant studies.
    Returns: { "count": int, "abstracts": [str] }
    """
    search_url = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi"
    search_params = {
        "db": "pubmed",
        "term": f"{gene} variant functional study",
        "retmode": "json",
        "retmax": 5
    }

    try:
        # 1. Search for IDs
        res = requests.get(search_url, params=search_params, timeout=10)
        data = res.json()
        count = int(data["esearchresult"]["count"])
        id_list = data["esearchresult"]["idlist"]

        if not id_list:
            return {"count": count, "abstracts": []}

        # 2. Fetch Abstracts
        fetch_url = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi"
        fetch_params = {
            "db": "pubmed",
            "id": ",".join(id_list),
            "retmode": "xml"
        }
        
        f_res = requests.get(fetch_url, params=fetch_params, timeout=15)
        root = ET.fromstring(f_res.content)
        
        abstracts = []
        for article in root.findall(".//PubmedArticle"):
            title = article.find(".//ArticleTitle")
            abstract_text = article.find(".//AbstractText")
            
            content = ""
            if title is not None:
                content += f"Title: {title.text}\n"
            if abstract_text is not None:
                content += f"Abstract: {abstract_text.text}"
            
            if content:
                abstracts.append(content)

        return {"count": count, "abstracts": abstracts}

    except Exception as e:
        print(f"PubMed error for {gene}: {e}")
        return {"count": 0, "abstracts": []}
