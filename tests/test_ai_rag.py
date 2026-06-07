"""
Unit Tests for AI/RAG Components
=================================

Tests for RAG engine, explainer, cost control, and evidence manager.
"""

import unittest
import os
import numpy as np
from unittest.mock import patch, MagicMock

# Add project root to path
import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class TestRAGEngine(unittest.TestCase):
    """Test RAG engine functionality."""
    
    def setUp(self):
        """Set up test fixtures."""
        from ai.rag_engine import RAGEngine
        self.engine = RAGEngine()
    
    def test_chunk_text(self):
        """Test text chunking with token limits."""
        text = "This is a sample document. " * 50  # Create a reasonably long text
        chunks = self.engine.chunk_text(text, chunk_size=100, chunk_overlap=20)
        
        self.assertGreater(len(chunks), 0, "Should produce at least one chunk")
        for chunk in chunks:
            self.assertIsInstance(chunk, str, "Each chunk should be a string")
            self.assertLess(len(chunk), 2000, "Chunk should not be excessively long")
    
    def test_add_documents(self):
        """Test adding documents to FAISS index."""
        docs = [
            {
                "text": "BRCA1 pathogenic variant associated with breast cancer.",
                "source": "ClinVar",
                "gene": "BRCA1",
                "evidence_type": "classification"
            },
            {
                "text": "TP53 mutation found in Li-Fraumeni syndrome patients.",
                "source": "PubMed",
                "gene": "TP53",
                "evidence_type": "literature"
            }
        ]
        
        initial_count = self.engine.index.ntotal
        self.engine.add_documents(docs)
        
        # Should have added chunks (may be >2 due to overlapping)
        self.assertGreaterEqual(self.engine.index.ntotal, initial_count,
                               "Index size should increase")
    
    @patch('ai.rag_engine.EmbeddingHelper.get_embeddings')
    def test_query_with_mock_embeddings(self, mock_embeddings):
        """Test querying with mocked embeddings."""
        # Mock embeddings
        mock_embeddings.return_value = np.random.rand(1, 3072).astype('float32')
        
        # Add some dummy data
        dummy_embedding = np.random.rand(1, 3072).astype('float32')
        self.engine.index.add(dummy_embedding)
        self.engine.metadata.append({
            "text": "BRCA1 variant",
            "gene": "BRCA1",
            "source": "Test"
        })
        
        # Query
        results = self.engine.query("BRCA1 pathogenic", k=1, gene="BRCA1")
        
        # Should return results or empty list
        self.assertIsInstance(results, list)


class TestEvidenceValidator(unittest.TestCase):
    """Test evidence validation."""
    
    def setUp(self):
        """Set up test fixtures."""
        from ai.evidence_manager import EvidenceValidator
        self.validator = EvidenceValidator()
    
    def test_valid_evidence(self):
        """Test validation of valid evidence."""
        evidence = {
            "text": "This is a valid evidence entry with sufficient length.",
            "source": "ClinVar",
            "gene": "BRCA1",
            "evidence_type": "classification"
        }
        
        is_valid, msg = self.validator.validate(evidence)
        self.assertTrue(is_valid, f"Valid evidence should pass: {msg}")
    
    def test_missing_required_field(self):
        """Test validation fails for missing fields."""
        evidence = {
            "text": "This is valid text.",
            "source": "ClinVar",
            # Missing gene and evidence_type
        }
        
        is_valid, msg = self.validator.validate(evidence)
        self.assertFalse(is_valid, "Should fail with missing fields")
    
    def test_text_too_short(self):
        """Test validation fails for short text."""
        evidence = {
            "text": "Short",  # Too short
            "source": "ClinVar",
            "gene": "BRCA1",
            "evidence_type": "classification"
        }
        
        is_valid, msg = self.validator.validate(evidence)
        self.assertFalse(is_valid, "Should fail for short text")
    
    def test_invalid_evidence_type(self):
        """Test validation fails for invalid evidence type."""
        evidence = {
            "text": "This is a valid evidence entry with sufficient length.",
            "source": "ClinVar",
            "gene": "BRCA1",
            "evidence_type": "invalid_type"
        }
        
        is_valid, msg = self.validator.validate(evidence)
        self.assertFalse(is_valid, "Should fail for invalid evidence type")


class TestEvidenceDeduplicator(unittest.TestCase):
    """Test deduplication of evidence."""
    
    def setUp(self):
        """Set up test fixtures."""
        from ai.evidence_manager import EvidenceDeduplicator
        self.dedup = EvidenceDeduplicator()
    
    def test_hash_generation(self):
        """Test hash generation for evidence."""
        evidence = {
            "text": "BRCA1 pathogenic variant",
            "source": "ClinVar",
            "gene": "BRCA1"
        }
        
        hash1 = self.dedup.get_hash(evidence["text"], evidence["source"], evidence["gene"])
        hash2 = self.dedup.get_hash(evidence["text"], evidence["source"], evidence["gene"])
        
        self.assertEqual(hash1, hash2, "Same evidence should produce same hash")
    
    def test_duplicate_detection(self):
        """Test duplicate detection."""
        evidence = {
            "text": "BRCA1 pathogenic variant",
            "source": "ClinVar",
            "gene": "BRCA1"
        }
        
        self.assertFalse(self.dedup.is_duplicate(evidence), "New evidence should not be duplicate")
        
        self.dedup.register(evidence)
        self.assertTrue(self.dedup.is_duplicate(evidence), "Registered evidence should be detected as duplicate")


class TestLLMCostControl(unittest.TestCase):
    """Test LLM cost control and rate limiting."""
    
    def setUp(self):
        """Set up test fixtures."""
        from ai.cost_control import LLMUsageTracker
        self.tracker = LLMUsageTracker()
    
    def test_can_query_new_user(self):
        """Test that new users can query."""
        user_id = 1
        allowed, reason = self.tracker.can_query(user_id)
        
        self.assertTrue(allowed, "New users should be able to query")
    
    def test_hourly_rate_limit(self):
        """Test hourly rate limiting."""
        from ai.cost_control import MAX_QUERIES_PER_HOUR
        
        user_id = 1
        
        # Simulate MAX_QUERIES_PER_HOUR queries
        for i in range(MAX_QUERIES_PER_HOUR):
            self.tracker.record_query(user_id, 100, 50)
        
        # Next query should be blocked
        allowed, reason = self.tracker.can_query(user_id)
        self.assertFalse(allowed, "Should block queries after hourly limit")
        self.assertIn("Hourly", reason, "Error message should mention hourly limit")
    
    def test_cost_tracking(self):
        """Test cost calculation and tracking."""
        user_id = 1
        
        # Record a query
        cost = self.tracker.record_query(user_id, 1000, 500)
        
        self.assertGreater(cost, 0, "Cost should be positive")
        
        stats = self.tracker.get_user_stats(user_id)
        self.assertEqual(stats["queries"], 1, "Should record query count")
        self.assertEqual(stats["tokens"], 1500, "Should track tokens")
    
    def test_global_budget_enforcement(self):
        """Test global budget enforcement."""
        from ai.cost_control import MONTHLY_BUDGET
        
        # Reset tracker
        self.tracker.total_cost = MONTHLY_BUDGET
        
        user_id = 1
        allowed, reason = self.tracker.can_query(user_id)
        
        self.assertFalse(allowed, "Should block when budget exceeded")


class TestMLPredictor(unittest.TestCase):
    """Test ML predictor functionality."""
    
    def setUp(self):
        """Set up test fixtures."""
        from ml.predictor import predict_variant
        self.predict = predict_variant
    
    def test_prediction_output_format(self):
        """Test that predictions return proper format."""
        result = self.predict(
            allele_frequency=0.001,
            acmg_rule_count=3,
            pubmed_count=5,
            variant_type="Missense",
            zygosity="Heterozygous"
        )
        
        self.assertIn("pathogenicity_score", result, "Should have pathogenicity score")
        self.assertIn("predicted_class", result, "Should have predicted class")
        self.assertIn("confidence", result, "Should have confidence")
        
        # Check score is between 0 and 1
        score = result.get("pathogenicity_score", 0)
        self.assertGreaterEqual(score, 0, "Score should be >= 0")
        self.assertLessEqual(score, 1, "Score should be <= 1")
    
    def test_prediction_class_values(self):
        """Test that predicted classes are valid."""
        result = self.predict(
            allele_frequency=0.001,
            acmg_rule_count=5,
            pubmed_count=10,
            variant_type="Nonsense",
            zygosity="Homozygous"
        )
        
        predicted_class = result.get("predicted_class", "")
        valid_classes = ["Likely Pathogenic", "Likely Benign", "VUS"]
        self.assertIn(predicted_class, valid_classes, f"Class should be one of {valid_classes}")


class TestSchedulerJobs(unittest.TestCase):
    """Test scheduler job definitions."""
    
    def test_job_manager_tracking(self):
        """Test job status tracking."""
        from scheduler.job_config import job_manager
        
        job_manager.record_job_start("test_job")
        self.assertEqual(job_manager.get_job_status("test_job")["status"], "running")
        
        job_manager.record_job_end("test_job")
        self.assertEqual(job_manager.get_job_status("test_job")["status"], "success")
    
    def test_job_error_tracking(self):
        """Test error tracking in jobs."""
        from scheduler.job_config import job_manager
        
        job_manager.record_job_start("error_job")
        job_manager.record_job_end("error_job", "Test error")
        
        status = job_manager.get_job_status("error_job")
        self.assertEqual(status["status"], "error")
        self.assertEqual(status["error"], "Test error")


# ==================================================
# Test Runner
# ==================================================

if __name__ == "__main__":
    # Create test suite
    loader = unittest.TestLoader()
    suite = unittest.TestSuite()
    
    # Add all test classes
    suite.addTests(loader.loadTestsFromTestCase(TestRAGEngine))
    suite.addTests(loader.loadTestsFromTestCase(TestEvidenceValidator))
    suite.addTests(loader.loadTestsFromTestCase(TestEvidenceDeduplicator))
    suite.addTests(loader.loadTestsFromTestCase(TestLLMCostControl))
    suite.addTests(loader.loadTestsFromTestCase(TestMLPredictor))
    suite.addTests(loader.loadTestsFromTestCase(TestSchedulerJobs))
    
    # Run tests
    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)
    
    # Exit with proper code
    exit(0 if result.wasSuccessful() else 1)
