"""
Evidence Manager & Indexing
===========================

Manages evidence collection from multiple fetchers, handles deduplication,
validation, and indexing to RAG system.
"""

import logging
import hashlib
from typing import List, Dict, Optional
from datetime import datetime
from ai.rag_engine import rag_engine

logger = logging.getLogger(__name__)


class EvidenceValidator:
    """
    Validates evidence entries before indexing.
    Ensures data quality and prevents garbage in FAISS.
    """
    
    MIN_TEXT_LENGTH = 20
    MAX_TEXT_LENGTH = 5000
    REQUIRED_FIELDS = ["text", "source", "gene", "evidence_type"]
    
    @classmethod
    def validate(cls, evidence: dict) -> tuple[bool, str]:
        """
        Validate evidence entry.
        Returns (is_valid: bool, error_message: str)
        """
        # Check required fields
        for field in cls.REQUIRED_FIELDS:
            if field not in evidence or not evidence[field]:
                return False, f"Missing required field: {field}"
        
        # Validate text length
        text = str(evidence.get("text", "")).strip()
        if len(text) < cls.MIN_TEXT_LENGTH:
            return False, f"Text too short (min {cls.MIN_TEXT_LENGTH} chars)"
        if len(text) > cls.MAX_TEXT_LENGTH:
            return False, f"Text too long (max {cls.MAX_TEXT_LENGTH} chars)"
        
        # Validate gene format (no special characters except hyphen)
        gene = str(evidence.get("gene", ""))
        if not gene or not all(c.isalnum() or c in "-_" for c in gene):
            return False, "Invalid gene name format"
        
        # Validate evidence_type
        valid_types = [
            "classification", "frequency", "functional_assay", 
            "computational", "segregation", "literature", 
            "clinical_review", "engine_log", "expert_panel"
        ]
        if evidence.get("evidence_type") not in valid_types:
            return False, f"Invalid evidence_type. Must be one of: {valid_types}"
        
        return True, "OK"


class EvidenceDeduplicator:
    """
    Detects and prevents duplicate evidence entries.
    Uses content hashing to identify duplicates.
    """
    
    def __init__(self):
        # Hash -> evidence metadata
        self.evidence_hashes: Dict[str, dict] = {}
    
    def get_hash(self, text: str, source: str, gene: str) -> str:
        """Generate deterministic hash for evidence."""
        content = f"{text.strip().lower()}|{source.lower()}|{gene.upper()}"
        return hashlib.sha256(content.encode()).hexdigest()
    
    def is_duplicate(self, evidence: dict) -> bool:
        """Check if evidence has been indexed before."""
        hash_val = self.get_hash(
            evidence.get("text", ""),
            evidence.get("source", ""),
            evidence.get("gene", "")
        )
        return hash_val in self.evidence_hashes
    
    def register(self, evidence: dict):
        """Register evidence as indexed."""
        hash_val = self.get_hash(
            evidence.get("text", ""),
            evidence.get("source", ""),
            evidence.get("gene", "")
        )
        self.evidence_hashes[hash_val] = {
            "source": evidence.get("source"),
            "gene": evidence.get("gene"),
            "date_added": datetime.now().isoformat()
        }
        logger.debug(f"Registered evidence: {hash_val[:8]}... ({evidence.get('source')})")
    
    def get_stats(self) -> dict:
        """Get deduplication statistics."""
        return {
            "total_unique_entries": len(self.evidence_hashes),
            "sources": list(set(e.get("source") for e in self.evidence_hashes.values()))
        }


class EvidenceManager:
    """
    Central management of evidence ingestion, validation, deduplication, and indexing.
    Coordinates between fetchers, validators, and RAG system.
    """
    
    def __init__(self):
        self.validator = EvidenceValidator()
        self.deduplicator = EvidenceDeduplicator()
        self.indexed_count = 0
        self.skipped_count = 0
    
    def add_evidence(self, evidence_list: List[dict], batch_label: str = "batch") -> dict:
        """
        Add multiple evidence entries to RAG system.
        
        Args:
            evidence_list: List of evidence dicts with keys:
                - text (str): Evidence content
                - source (str): Data source (ClinVar, gnomAD, etc.)
                - gene (str): Gene symbol
                - evidence_type (str): Type of evidence
                - variant_id (optional): Associated variant ID
                - date (optional): When evidence was collected
            batch_label: Name of the batch for logging
        
        Returns:
            dict with statistics (added, skipped, errors)
        """
        added = 0
        skipped = 0
        errors = []
        
        logger.info(f"Processing {len(evidence_list)} evidence items from {batch_label}")
        
        for i, evidence in enumerate(evidence_list):
            try:
                # Validate
                is_valid, error_msg = self.validator.validate(evidence)
                if not is_valid:
                    logger.warning(f"Validation failed: {error_msg}")
                    skipped += 1
                    errors.append({"index": i, "reason": error_msg})
                    continue
                
                # Check for duplicates
                if self.deduplicator.is_duplicate(evidence):
                    logger.debug(f"Skipping duplicate: {evidence.get('source')}/{evidence.get('gene')}")
                    skipped += 1
                    continue
                
                # Add to RAG
                rag_engine.add_documents([evidence])
                self.deduplicator.register(evidence)
                added += 1
                
            except Exception as e:
                logger.error(f"Error processing evidence item {i}: {e}")
                errors.append({"index": i, "reason": str(e)})
                skipped += 1
        
        self.indexed_count += added
        self.skipped_count += skipped
        
        result = {
            "batch": batch_label,
            "added": added,
            "skipped": skipped,
            "errors": len(errors),
            "total_indexed_so_far": self.indexed_count,
            "deduplication_stats": self.deduplicator.get_stats()
        }
        
        logger.info(f"Batch complete: {added} added, {skipped} skipped, {len(errors)} errors")
        return result
    
    def add_evidence_from_fetcher(self, fetcher_name: str, results: dict, gene: str) -> dict:
        """
        Convert fetcher results to evidence format and index.
        
        Args:
            fetcher_name: Name of fetcher (e.g., "clinvar", "gnomad")
            results: Fetcher output dict
            gene: Gene symbol
        
        Returns:
            Indexing result statistics
        """
        evidence_list = []
        
        if not results or results.get("error"):
            logger.warning(f"Fetcher {fetcher_name} returned error: {results}")
            return {"added": 0, "skipped": 1, "reason": "Fetcher error"}
        
        # Convert fetcher output to evidence format
        # This is fetcher-specific
        if fetcher_name.lower() == "clinvar":
            evidence_list = self._convert_clinvar(results, gene)
        elif fetcher_name.lower() == "gnomad":
            evidence_list = self._convert_gnomad(results, gene)
        elif fetcher_name.lower() == "pubmed":
            evidence_list = self._convert_pubmed(results, gene)
        elif fetcher_name.lower() == "uniprot":
            evidence_list = self._convert_uniprot(results, gene)
        else:
            # Generic conversion
            evidence_list = self._convert_generic(fetcher_name, results, gene)
        
        if not evidence_list:
            logger.warning(f"No evidence generated from {fetcher_name}")
            return {"added": 0, "skipped": 0, "reason": "No data"}
        
        return self.add_evidence(evidence_list, batch_label=fetcher_name)
    
    @staticmethod
    def _convert_clinvar(results: dict, gene: str) -> List[dict]:
        """Convert ClinVar results to evidence format."""
        evidence = []
        if results.get("classification"):
            evidence.append({
                "text": f"ClinVar Classification: {results['classification']}. "
                       f"Review Status: {results.get('review_status', 'Unknown')}",
                "source": "ClinVar",
                "gene": gene,
                "evidence_type": "classification",
                "date": datetime.now().isoformat()
            })
        return evidence
    
    @staticmethod
    def _convert_gnomad(results: dict, gene: str) -> List[dict]:
        """Convert gnomAD results to evidence format."""
        evidence = []
        if results.get("allele_frequency"):
            evidence.append({
                "text": f"Population Frequency: {results['allele_frequency']}. "
                       f"Source: gnomAD v{results.get('version', '3')}. "
                       f"Populations: {results.get('populations', 'Multiple')}",
                "source": "gnomAD",
                "gene": gene,
                "evidence_type": "frequency",
                "date": datetime.now().isoformat()
            })
        return evidence
    
    @staticmethod
    def _convert_pubmed(results: dict, gene: str) -> List[dict]:
        """Convert PubMed results to evidence format."""
        evidence = []
        if results.get("articles"):
            for article in results["articles"][:5]:  # Limit to 5
                evidence.append({
                    "text": f"Title: {article.get('title')}. "
                           f"Authors: {article.get('authors', 'Unknown')}. "
                           f"Year: {article.get('year', 'Unknown')}. "
                           f"Abstract: {article.get('abstract', 'N/A')[:500]}",
                    "source": "PubMed",
                    "gene": gene,
                    "evidence_type": "literature",
                    "date": datetime.now().isoformat()
                })
        return evidence
    
    @staticmethod
    def _convert_uniprot(results: dict, gene: str) -> List[dict]:
        """Convert UniProt results to evidence format."""
        evidence = []
        if results.get("annotation"):
            evidence.append({
                "text": f"Gene: {results.get('gene_name', gene)}. "
                       f"Function: {results.get('function', 'Unknown')}. "
                       f"Domains: {results.get('domains', 'Not specified')}",
                "source": "UniProt",
                "gene": gene,
                "evidence_type": "functional_assay",
                "date": datetime.now().isoformat()
            })
        return evidence
    
    @staticmethod
    def _convert_generic(fetcher_name: str, results: dict, gene: str) -> List[dict]:
        """Generic conversion for unknown fetchers."""
        evidence = []
        text = str(results)
        if len(text) > 20:  # Basic check
            evidence.append({
                "text": text[:2000],  # Truncate to avoid huge entries
                "source": fetcher_name,
                "gene": gene,
                "evidence_type": "clinical_review",
                "date": datetime.now().isoformat()
            })
        return evidence
    
    def get_stats(self) -> dict:
        """Get indexing statistics."""
        return {
            "total_indexed": self.indexed_count,
            "total_skipped": self.skipped_count,
            "deduplication_stats": self.deduplicator.get_stats()
        }


# Global evidence manager instance
evidence_manager = EvidenceManager()
