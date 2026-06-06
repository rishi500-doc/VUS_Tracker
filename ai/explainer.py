import json
import os
from openai import OpenAI
from ai.rag_engine import rag_engine
import logging

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """You are a clinical genomics evidence assistant.
You are NOT a classifier.
You must NOT assign ACMG rules.
You must NOT infer pathogenicity.

You may ONLY:
- summarize retrieved evidence
- explain biological mechanisms
- explain why ACMG rules were applied or blocked
- list missing evidence

Use ONLY the retrieved clinical documents provided in the context.
If evidence is missing or insufficient in the retrieved sources, say "Insufficient evidence in retrieved sources" for that specific section.
Always respond in structured JSON.

REQUIRED OUTPUT FORMAT:
{
  "evidence_summary": {
    "population": "",
    "functional": "",
    "gene_mechanism": "",
    "literature": ""
  },
  "why_rules_blocked": [],
  "why_rules_applied": [],
  "missing_evidence": [],
  "confidence_level": "low | moderate | high"
}
"""

class AIExplainer:
    def __init__(self):
        api_key = os.getenv("OPENAI_API_KEY")
        if api_key:
            self.client = OpenAI(api_key=api_key)
        else:
            self.client = None
            logger.warning("OPENAI_API_KEY not found. AI Explainer will not function.")

    def get_explanation(self, query, variant_id, gene):
        """
        Deterministic retrieval via FAISS and clinical explanation via LLM.
        """
        if not self.client:
            return {"error": "OpenAI API Key not configured"}

        # 1. Retrieve context via new FAISS query method
        context_chunks = rag_engine.query(query, k=10, gene=gene)
        
        if not context_chunks:
            return {
                "evidence_summary": {
                    "population": "Insufficient evidence in retrieved sources",
                    "functional": "Insufficient evidence in retrieved sources",
                    "gene_mechanism": "Insufficient evidence in retrieved sources",
                    "literature": "Insufficient evidence in retrieved sources"
                },
                "why_rules_blocked": [],
                "why_rules_applied": [],
                "missing_evidence": ["No evidence retrieved from FAISS clinical store."],
                "confidence_level": "low"
            }

        context_text = "\n\n".join([
            f"Source: {c['metadata'].get('source')} | Type: {c['metadata'].get('evidence_type', 'N/A')}\nContent: {c['text']}"
            for c in context_chunks
        ])

        # 2. Generate summary/explanation via LLM
        try:
            response = self.client.chat.completions.create(
                model="gpt-4-turbo-preview",
                messages=[
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": f"Query: {query}\n\nRetrieved Clinical Evidence:\n{context_text}"}
                ],
                response_format={"type": "json_object"},
                temperature=0.0
            )
            
            explanation = json.loads(response.choices[0].message.content)
            return explanation
            
        except Exception as e:
            logger.error(f"LLM Error: {e}")
            return {"error": f"Failed to generate clinical explanation: {str(e)}"}

ai_explainer = AIExplainer()
