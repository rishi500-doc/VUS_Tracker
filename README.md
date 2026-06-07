# VUS Tracker - Clinical Genomics Variant Classification System

[![Python 3.9+](https://img.shields.io/badge/Python-3.9%2B-blue)](https://www.python.org/)
[![Flask](https://img.shields.io/badge/Flask-3.0-green)](https://flask.palletsprojects.com/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)

## 🎯 Overview

**VUS Tracker** is a comprehensive web-based system for classifying genetic variants of uncertain significance (VUS) using ACMG (American College of Medical Genetics) standards combined with AI-powered explainability. It integrates evidence from 11+ external clinical databases and uses RAG (Retrieval-Augmented Generation) with OpenAI LLMs to provide evidence-based clinical interpretations.

### Key Features

- ✅ **ACMG Classification Engine** - Implements full ACMG 2015 guidelines with clinical safety gates
- 🤖 **AI Explainability Layer** - GPT-4 powered RAG system explains variant classifications
- 📊 **Evidence Aggregation** - Fetches data from ClinVar, gnomAD, UniProt, PubMed, and 8+ more sources
- 🧪 **ML Predictions** - RandomForest model predicts pathogenicity based on computed features
- 📈 **Cost Control** - Rate limiting, quota tracking, and budget enforcement for LLM calls
- 🔄 **Background Jobs** - Automated evidence fetching, indexing, and model retraining
- 👥 **User Management** - Role-based access control (Admin, Curator, Viewer)
- 📝 **Audit Trail** - Complete history of evidence changes and classifications

---

## 📋 Table of Contents

1. [Installation](#installation)
2. [Configuration](#configuration)
3. [Architecture](#architecture)
4. [Usage](#usage)
5. [API Reference](#api-reference)
6. [AI/RAG System](#airag-system)
7. [Testing](#testing)
8. [Troubleshooting](#troubleshooting)
9. [Contributing](#contributing)

---

## 🚀 Installation

### Prerequisites

- Python 3.9+
- PostgreSQL 12+
- Redis (optional, for caching)
- OpenAI API key (required for AI features)

### Step 1: Clone Repository

```bash
git clone https://github.com/yourusername/VUS_Tracker.git
cd VUS_Tracker
```

### Step 2: Create Virtual Environment

```bash
python -m venv venv
source venv/scripts/activate  # Windows: venv\scripts\activate
```

### Step 3: Install Dependencies

```bash
pip install -r requirements.txt
```

### Step 4: Database Setup

```bash
# Create PostgreSQL database
createdb vus_tracker

# Initialize database schema
python database/init_db.py

# (Optional) Run migrations
python database/migrate.py
```

### Step 5: Configure Environment

Create `.env` file:

```env
# Database
DATABASE_URL=postgresql://postgres:password@localhost:5432/vus_tracker

# OpenAI
OPENAI_API_KEY=sk-...
OPENAI_MAX_BUDGET=100  # Monthly budget in USD

# Flask
SECRET_KEY=your-secret-key-here
DEBUG=True

# External APIs (optional)
OMIM_API_KEY=...
CLINVAR_API_KEY=...
GNOMAD_API_KEY=...
```

### Step 6: Run Application

```bash
python gene.py
```

Visit `http://localhost:5000` in browser.

---

## ⚙️ Configuration

### Environment Variables

| Variable | Description | Default |
|----------|-------------|---------|
| `DATABASE_URL` | PostgreSQL connection string | Required |
| `OPENAI_API_KEY` | OpenAI API key for LLM features | Required |
| `OPENAI_MAX_BUDGET` | Monthly budget limit in USD | 100 |
| `SECRET_KEY` | Flask session secret | dev-secret |
| `DEBUG` | Enable Flask debug mode | False |

### OpenAI Configuration

The system uses `gpt-4-turbo-preview` for explanations and `text-embedding-3-large` for RAG embeddings.

**Cost Structure** (as of 2024):
- Input: $0.01/1K tokens
- Output: $0.03/1K tokens
- Embeddings: $0.02/1M tokens

**Quota Management**:
- Per-user rate limit: 10 queries/hour, 50 queries/day
- Global monthly budget: configurable (default $100)
- Automatic fallback when quota exceeded

---

## 🏗️ Architecture

### High-Level System Diagram

```
┌─────────────────────────────────────────────────────────┐
│                    Web UI (Flask)                       │
│  Dashboard | Upload | Timeline | AI Explain | Analytics │
└──────────────────┬──────────────────────────────────────┘
                   │
        ┌──────────┴──────────┬──────────────────┐
        │                     │                  │
   ┌────▼────┐          ┌─────▼──────┐    ┌────▼────┐
   │ ACMG    │          │ AI/RAG     │    │   ML    │
   │ Engine  │          │ System     │    │Predictor│
   │         │          │            │    │         │
   └────┬────┘          └─────┬──────┘    └────┬────┘
        │                     │                 │
   ┌────┴─────────────────────┴─────────────────┴────┐
   │          Database Layer (PostgreSQL)             │
   │                                                   │
   │ ┌──────────────┐ ┌──────────────┐ ┌────────────┐│
   │ │  Variants    │ │   Evidence   │ │  ACMGRules││
   │ │  (+metadata) │ │   (history)  │ │  (+scores) ││
   │ └──────────────┘ └──────────────┘ └────────────┘│
   └────────────────────────────────────────────────┘
        │
   ┌────┴──────────────────────────────────────────┐
   │       Evidence Fetchers (11 sources)          │
   │                                                │
   │ ClinVar  │ gnomAD  │ UniProt │ PubMed │ OMIM │
   │ Franklin │ LOVD    │ MyVariant│ NCBI  │...   │
   └─────────────────────────────────────────────┘
        │
   ┌────┴──────────────────┐
   │   Vector Database     │
   │   (FAISS + ChromaDB)  │
   │   Stores embeddings   │
   └───────────────────────┘
```

### Key Components

#### 1. **ACMG Classification Engine** (`acmg/rules.py`)
- Implements all ACMG 2015 criteria (PVS1, PS1-5, PM1-6, PP1-5, BA1, BS1-4, BP1-7)
- Clinical safety gates prevent false positives
- Inheritance-aware thresholds
- Generates explainability output

#### 2. **RAG System** (`ai/`)
- **rag_engine.py**: FAISS vector index + OpenAI embeddings
- **explainer.py**: LLM-based interpretation of variant evidence
- **cost_control.py**: Rate limiting, quota tracking, budget enforcement
- **evidence_manager.py**: Validation, deduplication, indexing

#### 3. **ML Predictor** (`ml/predictor.py`)
- RandomForest classifier with model persistence
- Features: allele frequency, ACMG rules, literature count, variant type, zygosity
- Pathogenicity score 0.0-1.0

#### 4. **Background Scheduler** (`scheduler/job_config.py`)
- Weekly evidence fetching
- Daily evidence indexing to RAG
- Monthly model retraining
- Database maintenance
- Hourly health checks

#### 5. **Evidence Fetchers** (`fetchers/`)
- 11 external data sources
- Coordinate-based variant lookup
- Error handling + retry logic
- Rate limiting per source

---

## 🎯 Usage

### 1. Create Patient & Upload Variant

**Web UI**: Dashboard → Upload → Single/Bulk Upload

**API**:
```bash
curl -X POST http://localhost:5000/upload \
  -H "Content-Type: multipart/form-data" \
  -F "file=@variants.csv" \
  -F "uhid=PATIENT001"
```

### 2. Run Evidence Fetcher

**Web UI**: Click "Run Evidence Fetcher" button

**API**:
```bash
curl -X POST http://localhost:5000/run-fetcher/variant_id \
  -H "Authorization: Bearer TOKEN"
```

### 3. View ACMG Classification

**Web UI**: Dashboard → Click variant → View Classification

**API**:
```bash
curl http://localhost:5000/api/variants?variant_id=1
```

### 4. Get AI Explanation

**Web UI**: Click "Ask AI" button on variant page

**API**:
```bash
curl "http://localhost:5000/api/ai-explain/1?query=Why%20is%20this%20VUS?"
```

### 5. Check ML Prediction

**Web UI**: View ML section in variant details

**API**:
```bash
curl http://localhost:5000/api/ml-predict/1
```

---

## 🔌 API Reference

### Authentication

All endpoints require login. Use `?token=<session_token>` or HTTP session.

### Endpoints

#### Classification & Analysis

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/api/variants` | GET | List all variants |
| `/api/variants/<id>` | GET | Get variant details |
| `/api/ai-explain/<id>` | GET | Get AI explanation |
| `/api/ml-predict/<id>` | GET | Get ML prediction |
| `/api/timeline/<id>` | GET | Get classification timeline |
| `/api/alerts` | GET | Get active alerts |

#### Administration

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/admin/users` | GET | List users |
| `/admin/create-user` | POST | Create new user |
| `/admin/edit-user/<id>` | POST | Edit user |
| `/admin/delete-user/<id>` | DELETE | Delete user |

#### Scheduler

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/api/scheduler-status` | GET | Get job status |
| `/api/fetcher-status` | GET | Get fetcher status |
| `/run-evidence-fetcher` | POST | Start fetcher |
| `/run-fetcher/<id>` | POST | Fetch for specific variant |

---

## 🤖 AI/RAG System

### How It Works

#### 1. **Evidence Indexing**

```python
from ai.evidence_manager import evidence_manager

evidence_list = [
    {
        "text": "BRCA1 pathogenic variant...",
        "source": "ClinVar",
        "gene": "BRCA1",
        "evidence_type": "classification"
    }
]

result = evidence_manager.add_evidence(evidence_list, "batch_label")
```

**Process**:
1. Validation - Check required fields, text length, types
2. Deduplication - Hash + compare with existing entries
3. Chunking - Split large documents (300 tokens, 50 overlap)
4. Embedding - Generate vectors via OpenAI API
5. Storage - Add to FAISS index + metadata

#### 2. **Evidence Retrieval**

```python
from ai.rag_engine import rag_engine

results = rag_engine.query(
    "BRCA1 pathogenic",
    k=10,           # Return top 10 results
    gene="BRCA1"    # Filter by gene
)
```

**Returns**:
```json
[
    {
        "text": "Evidence snippet...",
        "metadata": {"source": "ClinVar", ...},
        "distance": 0.15
    }
]
```

#### 3. **LLM Explanation Generation**

```python
from ai.explainer import ai_explainer

explanation = ai_explainer.get_explanation(
    query="Why is this VUS?",
    variant_id=1,
    gene="BRCA1",
    user_id=1  # For cost tracking
)
```

**Output**:
```json
{
    "evidence_summary": {
        "population": "gnomAD frequency...",
        "functional": "Functional assay results...",
        "gene_mechanism": "Gene function...",
        "literature": "Published studies..."
    },
    "why_rules_applied": [
        {"rule": "PM2", "explanation": "..."}
    ],
    "why_rules_blocked": [
        {"rule": "PP3", "explanation": "..."}
    ],
    "missing_evidence": ["Segregation data", "..."],
    "confidence_level": "moderate",
    "cost_usd": 0.0045
}
```

### Cost Control

```python
from ai.cost_control import llm_tracker

# Check if user can query
allowed, reason = llm_tracker.can_query(user_id=1)

# Get usage statistics
stats = llm_tracker.get_global_stats()
# {
#     "total_queries": 42,
#     "total_cost": 12.34,
#     "budget": 100.0,
#     "budget_used_percent": 12.34
# }
```

**Limits**:
- Per-user: 10 queries/hour, 50 queries/day
- Global: Monthly budget (configurable, default $100)
- Graceful fallback when exceeded

### Initialization & Persistence

**First Time Setup**:
1. Create FAISS index in `database/faiss_index.faiss`
2. Initialize metadata in `database/metadata.pkl`
3. Fetchers populate with evidence on first run

**Subsequent Runs**:
1. Load existing FAISS index
2. Add new evidence incrementally
3. Persist changes to disk

---

## 🧪 Testing

### Run Unit Tests

```bash
python -m pytest tests/test_ai_rag.py -v
```

**Coverage**:
- RAG engine (chunking, embedding, querying)
- Evidence validation & deduplication
- Cost control & rate limiting
- ML predictor output format
- Scheduler job tracking

### Run Integration Tests

```bash
python -m pytest tests/test_integration.py -v
```

**Coverage**:
- End-to-end variant classification
- ACMG rule application
- Database relationships
- Evidence pipeline
- Error handling

### Generate Coverage Report

```bash
pytest --cov=. --cov-report=html tests/
open htmlcov/index.html
```

---

## 🐛 Troubleshooting

### OpenAI Quota Exceeded

**Error**: `ModuleNotFoundError: No module named '_distutils_hack'` or `insufficient_quota`

**Solution**:
```bash
# Check API key
echo $OPENAI_API_KEY

# Check quota at https://platform.openai.com/account/billing/overview
# Use fallback responses until quota reset
```

### RAG Index Not Found

**Error**: `FAISS index not found` on first run

**Solution**:
```bash
# Index creates automatically on first evidence fetch
python -c "from scheduler.scheduler import run_evidence_fetchers; run_evidence_fetchers()"
```

### Database Connection Error

**Error**: `psycopg2.OperationalError: could not connect to server`

**Solution**:
```bash
# Verify PostgreSQL is running
psql -U postgres -d vus_tracker -c "SELECT 1"

# Check DATABASE_URL in .env
cat .env | grep DATABASE_URL
```

### Model File Errors

**Error**: `FileNotFoundError: ml/models/variant_classifier.pkl`

**Solution**:
```bash
# Model trains automatically during first ML prediction or monthly retraining
# Force training:
python -c "from ml.predictor import train_model; train_model()"
```

---

## 📚 Further Reading

### ACMG Classification
- [ACMG 2015 Standards](https://www.acmg.net/) - Official guidelines
- [ClinGen](https://clinicalgenome.org/) - Gene validity information
- [ACMG/AMP Specifications](https://github.com/KMCGVarClass/guidelines/) - Technical details

### RAG & Embeddings
- [FAISS Documentation](https://faiss.ai/)
- [OpenAI Embeddings](https://platform.openai.com/docs/guides/embeddings)
- [ChromaDB](https://docs.trychroma.com/)

### Variant Databases
- [ClinVar](https://www.ncbi.nlm.nih.gov/clinvar/)
- [gnomAD](https://gnomad.broadinstitute.org/)
- [UniProt](https://www.uniprot.org/)

---

## 📄 License

This project is licensed under the MIT License. See [LICENSE](LICENSE) file for details.

---

## 🤝 Contributing

Contributions are welcome! Please follow these steps:

1. Fork the repository
2. Create feature branch (`git checkout -b feature/your-feature`)
3. Commit changes (`git commit -m 'Add your feature'`)
4. Push to branch (`git push origin feature/your-feature`)
5. Open Pull Request

### Code Style
- Follow PEP 8
- Use type hints where possible
- Add docstrings to functions
- Write unit tests for new features

---

## 📞 Support

For issues, questions, or suggestions:
- Open a GitHub issue
- Check [Troubleshooting](#troubleshooting) section
- Contact maintainers

---

## 🔍 Citation

If you use VUS Tracker in your research, please cite:

```bibtex
@software{vustracker2024,
  title={VUS Tracker: AI-Powered ACMG Variant Classification System},
  author={Your Name},
  year={2024},
  url={https://github.com/yourusername/VUS_Tracker}
}
```

---

**Last Updated**: January 2025
**Version**: 2.0.0
