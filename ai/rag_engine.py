import faiss
import numpy as np
import os
import pickle
from datetime import datetime
import logging
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger(__name__)

# CONFIGURATION
INDEX_PATH = "database/faiss_index.faiss"
METADATA_PATH = "database/metadata.pkl"

# ─────────────────────────────────────────────────────────────────────
# Free local embeddings via sentence-transformers
# Model: all-MiniLM-L6-v2  (384-dim, fast, good quality, ~80MB)
# Alternative: BAAI/bge-small-en-v1.5 (better quality, same size)
# ─────────────────────────────────────────────────────────────────────
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "all-MiniLM-L6-v2")
EMBEDDING_DIM = 384  # Must match the model above

class EmbeddingHelper:
    def __init__(self):
        self._model = None  # Lazy load to avoid startup delays
        logger.info(f"EmbeddingHelper: will use local model '{EMBEDDING_MODEL}' (no API key needed)")

    def _load_model(self):
        """Lazy-load the sentence-transformer model on first use."""
        if self._model is None:
            try:
                from sentence_transformers import SentenceTransformer
                self._model = SentenceTransformer(EMBEDDING_MODEL)
                logger.info(f"✅ Loaded embedding model: {EMBEDDING_MODEL}")
            except ImportError:
                logger.error(
                    "sentence-transformers not installed. "
                    "Run: pip install sentence-transformers"
                )
                self._model = None
            except Exception as e:
                logger.error(f"Failed to load embedding model: {e}")
                self._model = None
        return self._model

    def get_embeddings(self, texts):
        """Embed a list of strings. Returns float32 numpy array or None."""
        model = self._load_model()
        if model is None:
            return None
        try:
            embeddings = model.encode(texts, convert_to_numpy=True, show_progress_bar=False)
            return embeddings.astype("float32")
        except Exception as e:
            logger.error(f"Embedding error: {e}")
            return None


class RAGEngine:
    def __init__(self):
        self.embedding_helper = EmbeddingHelper()
        self.dimension = EMBEDDING_DIM

        # Load or Create Index
        if os.path.exists(INDEX_PATH) and os.path.exists(METADATA_PATH):
            try:
                self.index = faiss.read_index(INDEX_PATH)
                with open(METADATA_PATH, "rb") as f:
                    self.metadata = pickle.load(f)
                logger.info("Loaded existing FAISS index and metadata.")
            except Exception as e:
                logger.error(f"Failed to load FAISS index: {e}")
                self._init_empty()
        else:
            self._init_empty()

    def _init_empty(self):
        self.index = faiss.IndexFlatL2(self.dimension)
        self.metadata = []
        logger.info("Initialized empty FAISS index.")

    def save(self):
        os.makedirs(os.path.dirname(INDEX_PATH), exist_ok=True)
        faiss.write_index(self.index, INDEX_PATH)
        with open(METADATA_PATH, "wb") as f:
            pickle.dump(self.metadata, f)
        logger.info("Saved FAISS index and metadata.")

    def chunk_text(self, text, chunk_size=300, chunk_overlap=50):
        """
        Simple word-based chunking (no tiktoken needed).
        """
        words = str(text).split()
        chunks = []
        step = chunk_size - chunk_overlap
        for i in range(0, len(words), step):
            chunk = " ".join(words[i : i + chunk_size])
            chunks.append(chunk)
            if i + chunk_size >= len(words):
                break
        return chunks if chunks else [str(text)]

    def add_documents(self, docs):
        """
        Add documents to the FAISS index.
        docs: list of dict {text, source, gene, variant, ...}
        """
        all_chunks = []
        all_metas = []

        for doc in docs:
            text = doc.get("text", "")
            if not text:
                continue

            chunks = self.chunk_text(text)
            for i, chunk in enumerate(chunks):
                all_chunks.append(chunk)
                meta = doc.copy()
                meta["text"] = chunk
                meta["chunk_index"] = i
                meta["date"] = meta.get("date", datetime.now().isoformat())
                all_metas.append(meta)

        if not all_chunks:
            return

        embeddings = self.embedding_helper.get_embeddings(all_chunks)
        if embeddings is not None:
            self.index.add(embeddings)
            self.metadata.extend(all_metas)
            self.save()
            logger.info(f"Added {len(all_chunks)} chunks to FAISS.")

    def query(self, query_text, k=5, gene=None):
        """
        Retrieve relevant documents via FAISS similarity search.
        """
        query_embedding = self.embedding_helper.get_embeddings([query_text])
        if query_embedding is None:
            return []

        distances, indices = self.index.search(query_embedding, k * 5)

        results = []
        for dist, idx in zip(distances[0], indices[0]):
            if idx == -1 or idx >= len(self.metadata):
                continue

            meta = self.metadata[idx]
            if gene and meta.get("gene") != gene:
                continue

            results.append({
                "text": meta.get("text", ""),
                "metadata": meta,
                "distance": float(dist)
            })
            if len(results) >= k:
                break
        return results

    # Compatibility helpers (used by scheduler)
    def add_evidence(self, collection_name, text, metadata):
        doc = metadata.copy()
        doc["text"] = text
        doc["source"] = collection_name
        self.add_documents([doc])

    def query_evidence(self, query_text, gene=None, collections=None, n_results=5):
        return self.query(query_text, k=n_results, gene=gene)


rag_engine = RAGEngine()
