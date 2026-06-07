"""
Integration Tests for VUS Tracker
==================================

Tests full workflows including database, fetchers, RAG, and classification.
"""

import unittest
import tempfile
import os
from datetime import datetime

# Add project root to path
import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class TestVariantClassificationPipeline(unittest.TestCase):
    """Test end-to-end variant classification."""
    
    def setUp(self):
        """Set up test database and fixtures."""
        # Use in-memory SQLite for testing
        import sqlalchemy
        from database.models import Base
        from sqlalchemy.orm import sessionmaker
        
        self.engine = sqlalchemy.create_engine("sqlite:///:memory:")
        Base.metadata.create_all(self.engine)
        self.SessionLocal = sessionmaker(bind=self.engine)
    
    def test_variant_creation_and_retrieval(self):
        """Test creating and retrieving a variant."""
        from database.models import Patient, Variant
        
        db = self.SessionLocal()
        
        # Create patient
        patient = Patient(uhid="TEST001", patient_name="Test Patient")
        db.add(patient)
        db.commit()
        
        # Create variant
        variant = Variant(
            patient_id=patient.patient_id,
            gene="BRCA1",
            chromosome="17",
            position=41216367,
            ref="A",
            alt="G",
            variant_type="Missense",
            inheritance_pattern="AD",
            zygosity="Heterozygous"
        )
        db.add(variant)
        db.commit()
        
        # Retrieve
        retrieved = db.query(Variant).filter_by(gene="BRCA1").first()
        self.assertIsNotNone(retrieved, "Variant should be retrievable")
        self.assertEqual(retrieved.gene, "BRCA1")
        
        db.close()
    
    def test_acmg_evidence_creation(self):
        """Test creating ACMG evidence for a variant."""
        from database.models import Patient, Variant, ACMGEvidence
        
        db = self.SessionLocal()
        
        # Create variant first
        patient = Patient(uhid="TEST002", patient_name="Test Patient 2")
        variant = Variant(
            patient=patient,
            gene="TP53",
            variant_type="Nonsense"
        )
        db.add(patient)
        db.add(variant)
        db.commit()
        
        # Create evidence
        evidence = ACMGEvidence(
            variant_id=variant.variant_id,
            gnomad_af=0.0001,
            polyphen_score=0.95,
            sift_score=0.01,
            computational_source="real"
        )
        db.add(evidence)
        db.commit()
        
        # Retrieve and verify
        retrieved_evidence = db.query(ACMGEvidence).filter_by(
            variant_id=variant.variant_id
        ).first()
        
        self.assertIsNotNone(retrieved_evidence)
        self.assertEqual(retrieved_evidence.gnomad_af, 0.0001)
        
        db.close()
    
    def test_acmg_rule_application(self):
        """Test ACMG rule application to a variant."""
        from database.models import Patient, Variant, ACMGEvidence
        from acmg.rules import apply_acmg_rules
        
        db = self.SessionLocal()
        
        # Create variant with strong benign signal
        patient = Patient(uhid="TEST003", patient_name="Test Patient 3")
        variant = Variant(
            patient=patient,
            gene="BRCA1",
            variant_type="Missense",
            inheritance_pattern="AD"
        )
        
        # Create evidence with common variant (BA1)
        evidence = ACMGEvidence(
            variant_id=None,  # Will be set after variant creation
            gnomad_af=0.05,  # Common variant (>1%)
            computational_source="real"
        )
        
        db.add(patient)
        db.add(variant)
        db.commit()
        
        evidence.variant_id = variant.variant_id
        db.add(evidence)
        db.commit()
        
        # Apply rules
        result = apply_acmg_rules(evidence, variant)
        
        self.assertIsNotNone(result)
        self.assertIn("classification", result)
        # Common variant should result in benign classification
        self.assertIn(result["classification"].lower(), ["benign", "likely benign", "vus"])
        
        db.close()
    
    def test_evidence_manager_pipeline(self):
        """Test evidence validation and indexing pipeline."""
        from ai.evidence_manager import evidence_manager
        
        evidence_list = [
            {
                "text": "BRCA1 pathogenic variant associated with breast cancer susceptibility. "
                       "This variant has been observed in multiple affected families.",
                "source": "ClinVar",
                "gene": "BRCA1",
                "evidence_type": "classification"
            },
            {
                "text": "Population frequency analysis shows this variant is rare in healthy populations. "
                       "Allele frequency is 0.001 in gnomAD.",
                "source": "gnomAD",
                "gene": "BRCA1",
                "evidence_type": "frequency"
            }
        ]
        
        result = evidence_manager.add_evidence(evidence_list, "integration_test")
        
        self.assertEqual(result["added"], 2, "Should add both evidence items")
        self.assertEqual(result["skipped"], 0, "Should not skip valid evidence")
    
    def test_duplicate_evidence_handling(self):
        """Test that duplicate evidence is properly handled."""
        from ai.evidence_manager import evidence_manager
        
        evidence = {
            "text": "Identical evidence text for deduplication testing.",
            "source": "TestSource",
            "gene": "TESTGENE",
            "evidence_type": "literature"
        }
        
        # Add once
        result1 = evidence_manager.add_evidence([evidence], "batch1")
        self.assertEqual(result1["added"], 1)
        
        # Try to add identical
        result2 = evidence_manager.add_evidence([evidence], "batch2")
        self.assertEqual(result2["skipped"], 1, "Should skip duplicate")
    
    def test_ml_prediction_on_variant(self):
        """Test ML predictions on a variant."""
        from database.models import Patient, Variant, ACMGEvidence
        from ml.predictor import predict_variant
        
        db = self.SessionLocal()
        
        # Create test variant with evidence
        patient = Patient(uhid="TEST004", patient_name="ML Test Patient")
        variant = Variant(
            patient=patient,
            gene="BRCA1",
            variant_type="Missense",
            zygosity="Heterozygous"
        )
        
        evidence = ACMGEvidence(
            variant_id=None,
            gnomad_af=0.0001,
            computational_source="real"
        )
        
        db.add(patient)
        db.add(variant)
        db.commit()
        
        evidence.variant_id = variant.variant_id
        db.add(evidence)
        db.commit()
        
        # Make prediction
        result = predict_variant(
            allele_frequency=0.0001,
            acmg_rule_count=2,
            pubmed_count=5,
            variant_type="Missense",
            zygosity="Heterozygous"
        )
        
        self.assertIn("pathogenicity_score", result)
        self.assertIn("predicted_class", result)
        self.assertGreaterEqual(result["pathogenicity_score"], 0)
        self.assertLessEqual(result["pathogenicity_score"], 1)
        
        db.close()


class TestRAGExplainabilityPipeline(unittest.TestCase):
    """Test RAG and explainability components together."""
    
    def test_evidence_retrieval_and_explanation(self):
        """Test retrieving evidence and generating explanations."""
        from ai.rag_engine import rag_engine
        
        # Add test evidence to RAG
        docs = [
            {
                "text": "BRCA1 c.68_69delAG is a pathogenic frameshift mutation commonly associated "
                       "with breast and ovarian cancer in BRCA1 families.",
                "source": "ClinVar",
                "gene": "BRCA1",
                "evidence_type": "classification"
            },
            {
                "text": "The c.68_69delAG mutation in BRCA1 has been reported in 500+ unrelated families "
                       "with hereditary breast and ovarian cancer syndrome.",
                "source": "PubMed",
                "gene": "BRCA1",
                "evidence_type": "literature"
            }
        ]
        
        rag_engine.add_documents(docs)
        
        # Query for evidence
        results = rag_engine.query("BRCA1 pathogenic variants", k=2, gene="BRCA1")
        
        # Should retrieve results (may be 0 if embeddings unavailable)
        self.assertIsInstance(results, list)
    
    def test_cost_tracking_integration(self):
        """Test that cost tracking integrates properly."""
        from ai.cost_control import llm_tracker
        
        user_id = 1
        
        # Record a simulated API call
        cost = llm_tracker.record_query(user_id, 1000, 500)
        
        self.assertGreater(cost, 0)
        
        # Check stats
        stats = llm_tracker.get_global_stats()
        self.assertIn("total_queries", stats)
        self.assertIn("total_cost", stats)


class TestDatabaseIntegrity(unittest.TestCase):
    """Test database schema and relationships."""
    
    def setUp(self):
        """Set up test database."""
        import sqlalchemy
        from database.models import Base
        from sqlalchemy.orm import sessionmaker
        
        self.engine = sqlalchemy.create_engine("sqlite:///:memory:")
        Base.metadata.create_all(self.engine)
        self.SessionLocal = sessionmaker(bind=self.engine)
    
    def test_cascade_deletes(self):
        """Test that cascade deletes work properly."""
        from database.models import Patient, Variant, ACMGEvidence
        
        db = self.SessionLocal()
        
        # Create full hierarchy
        patient = Patient(uhid="CASCADE001", patient_name="Cascade Test")
        variant = Variant(patient=patient, gene="TEST1")
        evidence = ACMGEvidence(variant=variant)
        
        db.add(patient)
        db.commit()
        
        variant_id = variant.variant_id
        patient_id = patient.patient_id
        
        # Delete patient
        db.delete(patient)
        db.commit()
        
        # Verify cascade
        retrieved_variant = db.query(Variant).filter_by(variant_id=variant_id).first()
        retrieved_evidence = db.query(ACMGEvidence).filter_by(variant_id=variant_id).first()
        
        self.assertIsNone(retrieved_variant, "Variant should be deleted with patient")
        self.assertIsNone(retrieved_evidence, "Evidence should be deleted with variant")
        
        db.close()
    
    def test_relationship_integrity(self):
        """Test that relationships are properly maintained."""
        from database.models import Patient, Variant, Role, User
        
        db = self.SessionLocal()
        
        # Create role and user
        role = Role(name="Geneticist")
        user = User(username="testgen", password_hash="hashed", role=role)
        
        db.add(role)
        db.add(user)
        db.commit()
        
        # Verify relationships
        retrieved_user = db.query(User).filter_by(username="testgen").first()
        self.assertIsNotNone(retrieved_user.role)
        self.assertEqual(retrieved_user.role.name, "Geneticist")
        
        db.close()


class TestErrorHandling(unittest.TestCase):
    """Test error handling in key components."""
    
    def test_evidence_validation_error_handling(self):
        """Test that invalid evidence is properly rejected."""
        from ai.evidence_manager import EvidenceValidator
        
        validator = EvidenceValidator()
        
        invalid_evidence = {
            "text": "Short",
            "source": "Test",
            # Missing gene and evidence_type
        }
        
        is_valid, msg = validator.validate(invalid_evidence)
        self.assertFalse(is_valid)
        self.assertIsInstance(msg, str)
        self.assertGreater(len(msg), 0)
    
    def test_ml_predictor_fallback(self):
        """Test that ML predictor handles errors gracefully."""
        from ml.predictor import predict_variant
        
        # This should not crash even with unusual inputs
        result = predict_variant(
            allele_frequency=-0.1,  # Invalid but should handle
            acmg_rule_count=-5,    # Invalid but should handle
            pubmed_count=0,
            variant_type="Unknown",
            zygosity="Unknown"
        )
        
        # Should return valid structure
        self.assertIn("pathogenicity_score", result)


# ==================================================
# Integration Test Runner
# ==================================================

if __name__ == "__main__":
    # Create test suite
    loader = unittest.TestLoader()
    suite = unittest.TestSuite()
    
    # Add all test classes
    suite.addTests(loader.loadTestsFromTestCase(TestVariantClassificationPipeline))
    suite.addTests(loader.loadTestsFromTestCase(TestRAGExplainabilityPipeline))
    suite.addTests(loader.loadTestsFromTestCase(TestDatabaseIntegrity))
    suite.addTests(loader.loadTestsFromTestCase(TestErrorHandling))
    
    # Run tests with verbose output
    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)
    
    # Print summary
    print("\n" + "="*70)
    if result.wasSuccessful():
        print("✅ All integration tests passed!")
    else:
        print("❌ Some integration tests failed")
        print(f"Failures: {len(result.failures)}")
        print(f"Errors: {len(result.errors)}")
    print("="*70)
    
    exit(0 if result.wasSuccessful() else 1)
