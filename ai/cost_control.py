"""
LLM Cost Control & Rate Limiting
================================

Manages OpenAI API usage, prevents quota exceeded errors, and tracks costs.
Implements per-user rate limiting and daily/monthly quotas.
"""

import logging
import os
from datetime import datetime, timedelta
from typing import Dict, Optional
from functools import wraps
from flask import request, jsonify

logger = logging.getLogger(__name__)

# Configuration
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
COST_PER_1K_INPUT = 0.003  # GPT-4-turbo input (adjust based on model)
COST_PER_1K_OUTPUT = 0.004  # GPT-4-turbo output
MAX_QUERIES_PER_HOUR = 10  # Per user
MAX_QUERIES_PER_DAY = 50  # Per user
MONTHLY_BUDGET = 100.0  # USD
WARN_THRESHOLD = 0.8  # Warn at 80% of budget


class LLMUsageTracker:
    """
    Tracks LLM API usage, costs, and enforces quotas.
    Uses in-memory storage (can be extended to database for persistence).
    """
    
    def __init__(self):
        # Track: user_id -> [timestamps of queries]
        self.query_history: Dict[int, list] = {}
        
        # Track: user_id -> { tokens_used, cost, last_reset }
        self.user_usage: Dict[int, dict] = {}
        
        # Global tracking
        self.total_cost = 0.0
        self.total_queries = 0
        self.monthly_start = datetime.now().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    
    def can_query(self, user_id: int) -> tuple[bool, str]:
        """
        Check if user can make an LLM query.
        Returns (allowed: bool, reason: str)
        """
        now = datetime.now()
        
        # Initialize user tracking if needed
        if user_id not in self.query_history:
            self.query_history[user_id] = []
            self.user_usage[user_id] = {
                "tokens": 0,
                "cost": 0.0,
                "queries": 0,
                "last_query": None
            }
        
        # Clean old queries (> 1 hour ago)
        cutoff_hour = now - timedelta(hours=1)
        self.query_history[user_id] = [t for t in self.query_history[user_id] if t > cutoff_hour]
        
        # Check hourly limit
        if len(self.query_history[user_id]) >= MAX_QUERIES_PER_HOUR:
            return False, f"Hourly query limit ({MAX_QUERIES_PER_HOUR}) exceeded. Please wait 1 hour."
        
        # Check daily limit
        cutoff_day = now - timedelta(days=1)
        daily_queries = [t for t in self.query_history[user_id] if t > cutoff_day]
        if len(daily_queries) >= MAX_QUERIES_PER_DAY:
            return False, f"Daily query limit ({MAX_QUERIES_PER_DAY}) exceeded. Please try again tomorrow."
        
        # Check monthly budget
        if self.total_cost >= MONTHLY_BUDGET:
            return False, f"Monthly OpenAI budget (${MONTHLY_BUDGET}) exceeded. Please contact admin."
        
        if self.total_cost >= MONTHLY_BUDGET * WARN_THRESHOLD:
            logger.warning(f"⚠️ OpenAI budget at {self.total_cost / MONTHLY_BUDGET * 100:.1f}%")
        
        return True, "OK"
    
    def record_query(self, user_id: int, input_tokens: int = 0, output_tokens: int = 0) -> float:
        """
        Record a query and calculate cost.
        Returns cost in USD.
        """
        cost = (input_tokens / 1000 * COST_PER_1K_INPUT +
                output_tokens / 1000 * COST_PER_1K_OUTPUT)
        
        now = datetime.now()
        self.query_history[user_id].append(now)
        self.user_usage[user_id]["cost"] += cost
        self.user_usage[user_id]["queries"] += 1
        self.user_usage[user_id]["last_query"] = now.isoformat()
        self.user_usage[user_id]["tokens"] += input_tokens + output_tokens
        
        self.total_cost += cost
        self.total_queries += 1
        
        logger.info(f"LLM Query recorded: user={user_id}, tokens={input_tokens+output_tokens}, cost=${cost:.4f}")
        
        return cost
    
    def get_user_stats(self, user_id: int) -> dict:
        """Get usage statistics for a user."""
        if user_id not in self.user_usage:
            return {
                "queries": 0,
                "tokens": 0,
                "cost": 0.0,
                "last_query": None
            }
        return self.user_usage[user_id].copy()
    
    def get_global_stats(self) -> dict:
        """Get global usage statistics."""
        return {
            "total_queries": self.total_queries,
            "total_cost": round(self.total_cost, 2),
            "budget": MONTHLY_BUDGET,
            "budget_used_percent": round(self.total_cost / MONTHLY_BUDGET * 100, 1),
            "monthly_start": self.monthly_start.isoformat(),
            "warns_when_exceeds_percent": WARN_THRESHOLD * 100
        }


# Global tracker instance
llm_tracker = LLMUsageTracker()


def rate_limit_llm(f):
    """
    Decorator to enforce rate limiting on LLM endpoints.
    Requires user_id in session.
    """
    @wraps(f)
    def decorated(*args, **kwargs):
        user_id = request.session.get("user_id")
        if not user_id:
            return jsonify({"error": "Unauthorized"}), 401
        
        allowed, reason = llm_tracker.can_query(user_id)
        if not allowed:
            return jsonify({"error": reason}), 429  # 429 Too Many Requests
        
        return f(*args, **kwargs)
    return decorated


def safe_openai_call(func):
    """
    Decorator to wrap OpenAI API calls with error handling.
    Catches quota exceeded, rate limit, and other errors gracefully.
    """
    @wraps(func)
    def wrapper(*args, **kwargs):
        try:
            return func(*args, **kwargs)
        except Exception as e:
            error_str = str(e).lower()
            
            if "insufficient_quota" in error_str:
                logger.error("❌ OpenAI Quota Exceeded")
                return {
                    "error": "OpenAI API quota exceeded. Please contact the administrator.",
                    "error_code": "QUOTA_EXCEEDED"
                }
            elif "rate_limit" in error_str:
                logger.error("❌ OpenAI Rate Limited")
                return {
                    "error": "Too many API requests. Please try again in a few moments.",
                    "error_code": "RATE_LIMITED"
                }
            elif "api_key" in error_str:
                logger.error("❌ Invalid OpenAI API Key")
                return {
                    "error": "OpenAI API configuration error. Please contact the administrator.",
                    "error_code": "API_KEY_ERROR"
                }
            else:
                logger.error(f"❌ OpenAI API Error: {e}")
                return {
                    "error": f"Failed to process request: {str(e)}",
                    "error_code": "API_ERROR"
                }
    
    return wrapper


class FallbackResponses:
    """
    Fallback responses when OpenAI API is unavailable.
    Prevents app crashes when API quota is exceeded.
    """
    
    @staticmethod
    def get_explanation_fallback(query: str, variant_id: int, gene: str) -> dict:
        """
        Return a structured fallback response when LLM is unavailable.
        """
        return {
            "evidence_summary": {
                "population": "OpenAI API unavailable. Please check with administrator.",
                "functional": "Fallback response - no computational data available",
                "gene_mechanism": f"Gene {gene} - insufficient data for interpretation",
                "literature": "Literature search temporarily unavailable"
            },
            "why_rules_blocked": [
                {"rule": "All computational rules", "explanation": "OpenAI API unavailable"}
            ],
            "why_rules_applied": [],
            "missing_evidence": [
                "OpenAI API access",
                "LLM interpretation capability"
            ],
            "confidence_level": "low",
            "fallback": True,
            "fallback_reason": "OpenAI API quota exceeded or unavailable. Contact administrator."
        }
