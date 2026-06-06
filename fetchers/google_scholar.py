import requests
from bs4 import BeautifulSoup
import re

def fetch_google_scholar_feed(gene):
    """
    Search Google Scholar for gene + variant studies.
    Returns a dictionary with result count and link.
    """
    query = f"{gene} variant"
    url = f"https://scholar.google.com/scholar?q={query}"
    
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "Referer": "https://scholar.google.com/",
        "Accept-Language": "en-US,en;q=0.9"
    }

    try:
        response = requests.get(url, headers=headers, timeout=15)
        
        if response.status_code == 429:
            print(f"⚠️ Google Scholar Rate Limit (429) for {gene}. Skipping...")
            return None # Don't save error to DB
            
        if response.status_code != 200:
            return {"error": f"Status {response.status_code}", "link": url}

        soup = BeautifulSoup(response.text, "html.parser")
        
        # Try to find the results stats div
        # <div id="gs_ab_md"><div class="gs_ab_mdw">About 17,600 results (0.04 sec)</div></div>
        stats_div = soup.find("div", id="gs_ab_md")
        
        count = 0
        if stats_div:
            text = stats_div.get_text()
            # Extract number from "About 1,230 results"
            match = re.search(r"About ([\d,]+) results", text)
            if match:
                count = int(match.group(1).replace(",", ""))
        
        return {
            "count": count,
            "link": url,
            "top_titles": [] 
        }

    except Exception as e:
        print(f"Google Scholar error for {gene}: {e}")
        return None
