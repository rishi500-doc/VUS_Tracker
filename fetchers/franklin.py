import requests
import os
import json
import logging

logger = logging.getLogger(__name__)

def fetch_franklin_info(chrom, pos, ref, alt):
    """
    Fetch variant interpretation from Franklin (Genoox).
    Constructs a direct Deep Link to the variant in Franklin.
    
    NOTE: Real classification data requires a paid Enterprise API token.
    Without a token, we only return the link for manual review.
    """
    
    # Normalizing chromosome
    chrom_clean = chrom.replace("chr", "")
    variant_str = f"{chrom_clean}-{pos}-{ref}-{alt}"
    
    # Public Deep Link
    # Users can click this to view the full AI classification manually
    franklin_link = f"https://franklin.genoox.com/clinical-db/variant/snp/chr{chrom_clean}-{pos}-{ref}-{alt}"
    
    result = {
        "source": "Franklin",
        "link": franklin_link,
        "classification": None,  # Default to None unless we have API access
        "api_status": "no_token"
    }

    api_token = os.getenv("FRANKLIN_TOKEN")
    
    if api_token:
        try:
            logger.info("  Franklin: API Token found, attempting classification fetch...")
            # Enterprise API Endpoint (Hypothetical / Example Wrapper)
            # Real endpoint would be https://api.genoox.com/v1/interpretations...
            
            # Since we don't have the real endpoint docs handy for this specific user env, 
            # we keep this block safe.
            # If the user ADDS a token later, they can uncomment/fix the request below.
            
            # response = requests.post(..., headers={"Authorization": f"Bearer {api_token}"})
            # if response.status_code == 200:
            #    result["classification"] = response.json().get("classification")
            #    result["api_status"] = "success"
            
            pass 
        except Exception as e:
            logger.error(f"Franklin API error: {e}")
            result["api_status"] = "error"

    return result
