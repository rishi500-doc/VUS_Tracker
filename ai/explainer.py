"""
AI Explainer — Free LLM Backend
================================
Supports these providers (set LLM_PROVIDER in .env):
  gemini      — Google Gemini 2.0 Flash        (free, recommended)
  groq        — DeepSeek R1 / Llama on Groq    (free tier)
  openrouter  — DeepSeek R1 / Med42 / BioMed   (free models)
  ollama      — Any model locally              (fully offline)

Falls back gracefully if the provider is unavailable.
"""

import json
import os
import logging
from ai.rag_engine import rag_engine
from ai.cost_control import safe_openai_call, FallbackResponses, llm_tracker

logger = logging.getLogger(__name__)

LLM_PROVIDER = os.getenv("LLM_PROVIDER", "gemini").lower()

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


# ─────────────────────────────────────────────────────────────────────
# Provider implementations
# ─────────────────────────────────────────────────────────────────────

def _call_gemini(prompt: str) -> str:
    """Call Google Gemini 2.0 Flash (free tier). Returns raw text."""
    import google.generativeai as genai
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise ValueError("GEMINI_API_KEY not set in .env")
    genai.configure(api_key=api_key)
    model = genai.GenerativeModel(
        model_name=os.getenv("GEMINI_MODEL", "gemini-2.0-flash"),
        generation_config=genai.GenerationConfig(
            temperature=0.0,
            response_mime_type="application/json",
        ),
        system_instruction=SYSTEM_PROMPT,
    )
    response = model.generate_content(prompt)
    return response.text


def _call_groq(prompt: str) -> str:
    """
    Call Groq-hosted LLM (free tier, no credit card).
    Free models: deepseek-r1-distill-llama-70b, llama-3.3-70b-versatile
    Get key at: https://console.groq.com
    """
    from groq import Groq
    api_key = os.getenv("GROQ_API_KEY")
    if not api_key:
        raise ValueError("GROQ_API_KEY not set in .env")
    client = Groq(api_key=api_key)
    model = os.getenv("GROQ_MODEL", "deepseek-r1-distill-llama-70b")
    response = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": prompt},
        ],
        response_format={"type": "json_object"},
        temperature=0.0,
    )
    return response.choices[0].message.content


def _call_openrouter(prompt: str) -> str:
    """
    Call OpenRouter — aggregates hundreds of models, many with free tiers.
    Free models (append :free suffix):
      deepseek/deepseek-r1:free         — best reasoning
      m42-health/med42-70b:free         — medical fine-tune of Llama 3
      mistralai/mistral-7b-instruct:free
    Get key at: https://openrouter.ai (no credit card for free models)
    """
    import requests
    api_key = os.getenv("OPENROUTER_API_KEY")
    if not api_key:
        raise ValueError("OPENROUTER_API_KEY not set in .env")
    model = os.getenv("OPENROUTER_MODEL", "deepseek/deepseek-r1:free")
    resp = requests.post(
        "https://openrouter.ai/api/v1/chat/completions",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": "http://localhost:5000",  # Required by OpenRouter
        },
        json={
            "model": model,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": prompt},
            ],
            "response_format": {"type": "json_object"},
            "temperature": 0.0,
        },
        timeout=120,
    )
    resp.raise_for_status()
    return resp.json()["choices"][0]["message"]["content"]


def _call_ollama(prompt: str) -> str:
    """
    Call local Ollama instance (no API key, fully offline, no limits).
    Install: https://ollama.com
    Medical models:  ollama pull medllama2
                     ollama pull llama3.2  (general purpose)
    """
    import requests
    model = os.getenv("OLLAMA_MODEL", "llama3.2")
    base_url = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
    payload = {
        "model": model,
        "prompt": f"{SYSTEM_PROMPT}\n\n{prompt}",
        "stream": False,
        "format": "json",
    }
    resp = requests.post(f"{base_url}/api/generate", json=payload, timeout=120)
    resp.raise_for_status()
    return resp.json()["response"]


def _call_llm(prompt: str) -> dict:
    """
    Dispatch to the configured LLM provider.
    Returns a parsed dict on success.
    Raises an exception on failure (caller handles it).
    """
    if LLM_PROVIDER == "gemini":
        raw = _call_gemini(prompt)
    elif LLM_PROVIDER == "groq":
        raw = _call_groq(prompt)
    elif LLM_PROVIDER == "openrouter":
        raw = _call_openrouter(prompt)
    elif LLM_PROVIDER == "ollama":
        raw = _call_ollama(prompt)
    else:
        raise ValueError(
            f"Unknown LLM_PROVIDER: '{LLM_PROVIDER}'. "
            f"Use: gemini, groq, openrouter, or ollama."
        )

    # Parse JSON — strip markdown fences if present
    raw = raw.strip()
    if raw.startswith("```"):
        raw = raw.split("```")[1]
        if raw.startswith("json"):
            raw = raw[4:]
    return json.loads(raw)


# ─────────────────────────────────────────────────────────────────────
# AIExplainer class (same interface as before)
# ─────────────────────────────────────────────────────────────────────

class AIExplainer:
    def __init__(self):
        logger.info(f"AIExplainer initialised with provider: {LLM_PROVIDER.upper()}")

    @safe_openai_call
    def get_explanation(self, query, variant_id, gene, user_id=None):
        """
        Retrieve relevant clinical evidence via FAISS, then summarise with LLM.
        """
        # 1. Retrieve context via FAISS
        context_chunks = rag_engine.query(query, k=10, gene=gene)

        if not context_chunks:
            return {
                "evidence_summary": {
                    "population": "Insufficient evidence in retrieved sources",
                    "functional": "Insufficient evidence in retrieved sources",
                    "gene_mechanism": "Insufficient evidence in retrieved sources",
                    "literature": "Insufficient evidence in retrieved sources",
                },
                "why_rules_blocked": [],
                "why_rules_applied": [],
                "missing_evidence": ["No evidence retrieved from FAISS clinical store."],
                "confidence_level": "low",
            }

        context_text = "\n\n".join([
            f"Source: {c['metadata'].get('source')} | "
            f"Type: {c['metadata'].get('evidence_type', 'N/A')}\n"
            f"Content: {c['text']}"
            for c in context_chunks
        ])

        user_prompt = f"Query: {query}\n\nRetrieved Clinical Evidence:\n{context_text}"

        # 2. Call LLM
        try:
            explanation = _call_llm(user_prompt)

            # Lightweight cost tracking (token counting is provider-specific;
            # we track queries instead since free tiers are query-limited)
            if user_id:
                llm_tracker.record_query(user_id, input_tokens=0, output_tokens=0)
                explanation["cost_usd"] = 0.0  # Free provider

            return explanation

        except Exception as e:
            error_str = str(e).lower()
            logger.error(f"LLM ({LLM_PROVIDER}) error: {e}")

            # Friendly error classification
            if "quota" in error_str or "rate" in error_str or "429" in error_str:
                return FallbackResponses.get_explanation_fallback(query, variant_id, gene)

            return {"error": f"Failed to generate clinical explanation: {str(e)}"}


ai_explainer = AIExplainer()
