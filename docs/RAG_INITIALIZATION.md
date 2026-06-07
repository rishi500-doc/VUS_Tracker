# RAG System Initialization & Operation Guide

## Overview

The RAG (Retrieval-Augmented Generation) system powers the AI explainability features in VUS Tracker. This guide explains how the RAG system initializes, persists data, and integrates with evidence fetchers.

---

## 🏗️ System Architecture

```
┌─────────────────────────────────────────────────────┐
│             RAG Pipeline Architecture               │
└─────────────────────────────────────────────────────┘

    Evidence Sources        Indexing Pipeline       Retrieval
          │                       │                    │
    ┌─────▼─────┐         ┌──────▼──────┐      ┌──────▼───────┐
    │ Fetchers  │─────────▶│ Evidence    │──────▶│ FAISS Index  │
    │ (11 src)  │         │ Manager     │      │ (Vectors)    │
    └───────────┘         │             │      └──────┬───────┘
                          │ - Validate  │             │
                          │ - Deduplicate│             │
                          │ - Chunk     │             │
                          └──────┬──────┘             │
                                 │                    │
                          ┌──────▼──────┐      ┌──────▼───────┐
                          │ OpenAI      │      │ Query Engine │
                          │ Embeddings  │      │              │
                          └─────────────┘      └──────┬───────┘
                                                      │
                          ┌──────────────────────────▼──────┐
                          │  Metadata Storage               │
                          │  (metadata.pkl)                │
                          └─────────────────────────────────┘
```

---

## 🚀 Initialization Process

### Step 1: First-Time Setup

When RAG engine starts for the first time:

```python
from ai.rag_engine import RAGEngine

engine = RAGEngine()
```

**What happens**:
1. Checks for existing `database/faiss_index.faiss` and `database/metadata.pkl`
2. If missing: Creates empty FAISS index (IndexFlatL2, 3072 dimensions)
3. Initializes metadata dictionary (empty list)
4. Creates embedding helper (connects to OpenAI)

### Step 2: Initial Evidence Population

First evidence is typically added during initial evidence fetcher run:

```bash
# Option 1: Manual trigger via web UI
# Dashboard → Run Evidence Fetcher

# Option 2: Programmatic
from scheduler.scheduler import run_evidence_fetchers
run_evidence_fetchers(target_variant_id=None)  # Fetches all variants

# Option 3: Background scheduler
python gene.py  # Starts scheduler
# Weekly: Sunday 2:00 AM automatic fetch
```

### Step 3: Evidence to FAISS Pipeline

```
┌──────────────────┐
│ Fetcher Output   │
│ (Dict/JSON)      │
└────────┬─────────┘
         │
         ▼
┌──────────────────────┐
│ Evidence Converter   │  Converts fetcher results to standard format
│ (_convert_*)         │
└────────┬─────────────┘
         │
         ▼
┌──────────────────────────┐
│ Validation               │  Checks required fields, text length, types
│ EvidenceValidator        │
└────────┬─────────────────┘
         │
         ▼
┌──────────────────────────┐
│ Deduplication            │  Generates content hash, checks duplicates
│ EvidenceDeduplicator     │
└────────┬─────────────────┘
         │
         ▼
┌──────────────────────────┐
│ Text Chunking            │  Splits text into 300-token chunks
│ RAGEngine.chunk_text()   │  50-token overlap for context
└────────┬─────────────────┘
         │
         ▼
┌──────────────────────────┐
│ Embedding Generation     │  Generates vectors via OpenAI API
│ OpenAI text-embed-3-lg   │  3072-dimensional vectors
└────────┬─────────────────┘
         │
         ▼
┌──────────────────────────┐
│ FAISS Index Addition     │  Adds embeddings to index
│ index.add(embeddings)    │  Stores metadata alongside
└────────┬─────────────────┘
         │
         ▼
┌──────────────────────────┐
│ Persistence              │  Saves FAISS index + metadata to disk
│ index.save() + pickle    │
└──────────────────────────┘
```

---

## 📊 File Structure

### FAISS Index Files

| File | Purpose | Size | Format |
|------|---------|------|--------|
| `database/faiss_index.faiss` | FAISS vector index | Variable | Binary FAISS format |
| `database/metadata.pkl` | Evidence metadata | Variable | Python pickle |
| `database/chroma_db/` | ChromaDB data (alt) | Variable | SQLite + files |

### Metadata Structure

```json
[
  {
    "text": "BRCA1 pathogenic variant...",
    "source": "ClinVar",
    "gene": "BRCA1",
    "evidence_type": "classification",
    "variant_id": 1,
    "chunk_index": 0,
    "date": "2024-01-15T10:30:00"
  },
  {
    "text": "Another evidence chunk...",
    "source": "PubMed",
    "gene": "BRCA1",
    "evidence_type": "literature",
    "variant_id": 1,
    "chunk_index": 0,
    "date": "2024-01-15T10:30:00"
  }
]
```

---

## 🔄 Runtime Operations

### Adding Evidence

```python
from ai.evidence_manager import evidence_manager

# Single evidence entry
evidence = {
    "text": "BRCA1 variant associated with hereditary breast cancer...",
    "source": "ClinVar",
    "gene": "BRCA1",
    "evidence_type": "classification",
    "variant_id": 123
}

result = evidence_manager.add_evidence([evidence])
# Returns: {"added": 1, "skipped": 0, "errors": 0}
```

### Batch Addition from Fetcher

```python
from ai.evidence_manager import evidence_manager

# Convert and index fetcher results
fetcher_results = {
    "classification": "Pathogenic",
    "review_status": "Criteria provided"
}

result = evidence_manager.add_evidence_from_fetcher(
    fetcher_name="clinvar",
    results=fetcher_results,
    gene="BRCA1"
)
```

### Querying Evidence

```python
from ai.rag_engine import rag_engine

# Retrieve similar documents
results = rag_engine.query(
    query_text="BRCA1 pathogenic variants",
    k=10,           # Top 10 results
    gene="BRCA1"    # Filter by gene
)

# Returns:
# [
#   {"text": "...", "metadata": {...}, "distance": 0.15},
#   {"text": "...", "metadata": {...}, "distance": 0.18},
#   ...
# ]
```

---

## 📈 Scaling & Performance

### FAISS Index Size

| Total Evidence | Estimated Size | Latency |
|---|---|---|
| 1,000 entries | ~500 MB | <10 ms |
| 10,000 entries | ~5 GB | <50 ms |
| 100,000 entries | ~50 GB | <200 ms |

**Optimization Tips**:
1. Use `IndexIVF` for 100K+ vectors (faster but approximate)
2. Add GPU acceleration: `IndexFlatL2` → `IndexGPUFlat`
3. Implement batch deduplication during maintenance

### Token & Cost Tracking

```python
from ai.cost_control import llm_tracker

# Before querying
allowed, reason = llm_tracker.can_query(user_id=1)

if not allowed:
    # Return error with fallback
    from ai.cost_control import FallbackResponses
    return FallbackResponses.get_explanation_fallback(...)

# After querying
cost = llm_tracker.record_query(user_id, input_tokens=1500, output_tokens=500)
```

---

## 🔧 Maintenance & Updates

### Daily Maintenance Job

Runs at **3:00 AM daily**:

```python
from scheduler.job_config import job_evidence_indexing

# Indexes evidence from last 24 hours
# Deduplicates against existing corpus
# Updates FAISS metadata
```

### Weekly Database Cleanup

Runs at **5:00 AM Saturdays**:

```python
# Deletes evidence history > 90 days
# Removes resolved alerts > 30 days
# Optimizes database
```

### Monthly Model Retraining

Runs at **4:00 AM 1st of month**:

```python
from scheduler.job_config import job_model_retraining

# Collects all variant classifications
# Retrains ML model with updated data
# Saves new model to disk
```

---

## 🐛 Troubleshooting

### Issue: FAISS Index Not Loading

**Error**: `FAISS index not found` or corrupted

**Solution**:
```bash
# Backup current index
cp database/faiss_index.faiss database/faiss_index.faiss.backup

# Regenerate from scratch
python -c "
from ai.rag_engine import RAGEngine
import os
os.remove('database/faiss_index.faiss')
os.remove('database/metadata.pkl')
engine = RAGEngine()
print('Index recreated')
"

# Repopulate with evidence
from scheduler.scheduler import run_evidence_fetchers
run_evidence_fetchers()
```

### Issue: Embeddings Failed

**Error**: `ModuleNotFoundError: No module named 'openai'` or quota exceeded

**Solution**:
```bash
# Check OpenAI key
echo $OPENAI_API_KEY

# Install missing packages
pip install --upgrade openai

# Check API quota
# https://platform.openai.com/account/billing/overview
```

### Issue: Slow Queries

**Symptom**: Query takes >5 seconds

**Causes & Solutions**:

| Cause | Solution |
|-------|----------|
| Large FAISS index | Use IndexIVF instead of IndexFlatL2 |
| Many gene filters | Pre-filter metadata before FAISS search |
| Network latency | Cache embedding API responses |
| High chunk overlap | Reduce from 50 to 20 tokens |

```python
# Enable caching for embeddings
from functools import lru_cache

@lru_cache(maxsize=1000)
def cached_embedding(text):
    from ai.rag_engine import embedding_helper
    return embedding_helper.get_embeddings([text])
```

### Issue: Memory Issues

**Error**: `MemoryError` or OOM

**Solution**:
```bash
# Monitor memory usage
python -c "
import resource
resource.setrlimit(resource.RLIMIT_AS, (8*1024*1024*1024, -1))  # 8GB limit
"

# Use mmap for FAISS (if supported)
# OR split index across multiple files
# OR use Faiss's compression techniques
```

---

## 📋 Configuration Reference

### RAG Engine Config

```python
# ai/rag_engine.py
class RAGEngine:
    INDEX_PATH = "database/faiss_index.faiss"
    METADATA_PATH = "database/metadata.pkl"
    DIMENSION = 3072  # text-embedding-3-large
    
    # Chunking
    CHUNK_SIZE = 300      # tokens
    CHUNK_OVERLAP = 50    # tokens
    
    # Retrieval
    SEARCH_DEPTH = k*5    # Search 5x wider then filter
```

### Evidence Manager Config

```python
# ai/evidence_manager.py
class EvidenceValidator:
    MIN_TEXT_LENGTH = 20    # chars
    MAX_TEXT_LENGTH = 5000  # chars
    
    REQUIRED_FIELDS = [
        "text", "source", "gene", "evidence_type"
    ]
    
    VALID_EVIDENCE_TYPES = [
        "classification", "frequency", "functional_assay",
        "computational", "segregation", "literature",
        "clinical_review", "engine_log", "expert_panel"
    ]
```

### OpenAI Config

```python
# ai/explainer.py
SYSTEM_PROMPT = """You are a clinical genomics evidence assistant..."""

# gpt-4-turbo-preview configuration
model = "gpt-4-turbo-preview"
response_format = {"type": "json_object"}  # Enforces valid JSON
temperature = 0.0  # Deterministic responses
```

---

## 🔗 Integration Points

### How Fetchers → RAG → Explainer Flow Works

```python
# 1. Evidence Fetcher retrieves data
clinvar_data = fetch_clinvar_classification("BRCA1", "...")

# 2. Scheduler passes to evidence manager
result = evidence_manager.add_evidence_from_fetcher(
    "clinvar", clinvar_data, "BRCA1"
)

# 3. Evidence indexed in RAG
# (done automatically inside add_evidence)

# 4. User queries AI explainer
explanation = ai_explainer.get_explanation(
    query="Why is this VUS?",
    variant_id=1,
    gene="BRCA1"
)

# 5. Explainer retrieves from RAG
context_chunks = rag_engine.query(query, k=10, gene="BRCA1")

# 6. LLM generates explanation using context
response = openai.ChatCompletion.create(
    messages=[
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": f"Query: {query}\nContext: {context}"}
    ]
)
```

---

## 📚 API Reference

### RAGEngine Methods

```python
from ai.rag_engine import RAGEngine

engine = RAGEngine()

# Add documents
engine.add_documents([
    {"text": "...", "source": "...", "gene": "..."}
])

# Query documents
results = engine.query(
    query_text="search term",
    k=5,           # top-k results
    gene=None      # optional filter
)

# Save index
engine.save()

# High-level interface
engine.add_evidence(
    collection_name="acmg_logs",
    text="...",
    metadata={...}
)

results = engine.query_evidence(
    query_text="...",
    gene="BRCA1",
    n_results=5
)
```

### EvidenceManager Methods

```python
from ai.evidence_manager import evidence_manager

# Add validated and deduplicated evidence
result = evidence_manager.add_evidence(
    evidence_list=[{...}, {...}],
    batch_label="import_batch_1"
)
# Returns: {"added": 2, "skipped": 0, "errors": 0, ...}

# Add from fetcher (automatic conversion)
result = evidence_manager.add_evidence_from_fetcher(
    fetcher_name="clinvar",
    results={"classification": "Pathogenic", ...},
    gene="BRCA1"
)

# Get statistics
stats = evidence_manager.get_stats()
# {"total_indexed": 1542, "total_skipped": 23, ...}
```

### AIExplainer Methods

```python
from ai.explainer import ai_explainer

# Get LLM explanation
explanation = ai_explainer.get_explanation(
    query="Why is this pathogenic?",
    variant_id=1,
    gene="BRCA1",
    user_id=1  # for cost tracking
)

# Returns:
# {
#     "evidence_summary": {...},
#     "why_rules_applied": [...],
#     "why_rules_blocked": [...],
#     "missing_evidence": [...],
#     "confidence_level": "high|moderate|low",
#     "cost_usd": 0.0045
# }
```

---

## 🎓 Best Practices

### 1. Deduplication
Always validate and deduplicate before adding to RAG:
```python
# Good
evidence_manager.add_evidence([...])  # Handles dedup

# Avoid
rag_engine.add_documents([...])  # No dedup
```

### 2. Batch Operations
Add evidence in batches, not one-by-one:
```python
# Good - one indexing operation
evidence_manager.add_evidence(large_list)

# Avoid - multiple indexing operations
for item in large_list:
    evidence_manager.add_evidence([item])
```

### 3. Cost Management
Always check budget before querying:
```python
# Good
allowed, reason = llm_tracker.can_query(user_id)
if allowed:
    explanation = ai_explainer.get_explanation(...)
else:
    return fallback_response(reason)

# Avoid
explanation = ai_explainer.get_explanation(...)  # No check
```

### 4. Error Handling
Use fallback responses when API unavailable:
```python
from ai.cost_control import FallbackResponses

try:
    result = ai_explainer.get_explanation(...)
except Exception:
    result = FallbackResponses.get_explanation_fallback(
        query, variant_id, gene
    )
```

---

## 📞 Support

For RAG-specific issues:
1. Check logs: `logs/rag_engine.log`
2. Review metadata: `python -c "import pickle; print(pickle.load(open('database/metadata.pkl')))"`
3. Test embeddings: `python -c "from ai.rag_engine import rag_engine; print(rag_engine.index.ntotal)"`

---

**Last Updated**: January 2025
**RAG Version**: 2.0.0
**FAISS Version**: 1.7.4+
**OpenAI Embeddings**: text-embedding-3-large
