import faiss
import numpy as np
import os
import pickle
import tiktoken
from datetime import datetime
import logging
from openai import OpenAI
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger(__name__)

# CONFIGURATION
INDEX_PATH = "database/faiss_index.faiss"
METADATA_PATH = "database/metadata.pkl"

class EmbeddingHelper:
    def __init__(self):
        api_key = os.getenv("OPENAI_API_KEY")
        if api_key:
            self.client = OpenAI(api_key=api_key)
        else:
            self.client = None
            logger.warning("OPENAI_API_KEY not found. Embeddings will not function.")
        self.model = "text-embedding-3-large"

    def get_embeddings(self, texts):
        if not self.client:
            return None
        try:
            response = self.client.embeddings.create(input=texts, model=self.model)
            return np.array([item.embedding for item in response.data]).astype('float32')
        except Exception as e:
            if "insufficient_quota" in str(e).lower():
                logger.error("❌ OpenAI Quota Exceeded. Disabling RAG indexing for this session.")
                self.client = None # Stop further attempts
            else:
                logger.error(f"Embedding error: {e}")
            return None

class RAGEngine:
    def __init__(self):
        self.embedding_helper = EmbeddingHelper()
        self.tokenizer = tiktoken.get_encoding("cl100k_base")
        self.dimension = 3072  # Dimension for text-embedding-3-large
        
        # Load or Create Index
        if os.path.exists(INDEX_PATH) and os.path.exists(METADATA_PATH):
            try:
                self.index = faiss.read_index(INDEX_PATH)
                with open(METADATA_PATH, 'rb') as f:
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
        with open(METADATA_PATH, 'wb') as f:
            pickle.dump(self.metadata, f)
        logger.info("Saved FAISS index and metadata.")

    def chunk_text(self, text, chunk_size=300, chunk_overlap=50):
        """
        Chunk text by tokens.
        """
        tokens = self.tokenizer.encode(str(text))
        chunks = []
        for i in range(0, len(tokens), chunk_size - chunk_overlap):
            chunk_tokens = tokens[i : i + chunk_size]
            chunks.append(self.tokenizer.decode(chunk_tokens))
            if i + chunk_size >= len(tokens):
                break
        return chunks

    def add_documents(self, docs):
        """
        Exposes add capability. docs list of dict {text, source, gene, variant}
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
                meta["text"] = chunk  # Store text for retrieval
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
        Deterministic retrieval using FAISS.
        """
        query_embedding = self.embedding_helper.get_embeddings([query_text])
        if query_embedding is None:
            return []

        # Increase search depth for gene filtering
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

    # Compatibility Helpers
    def add_evidence(self, collection_name, text, metadata):
        doc = metadata.copy()
        doc["text"] = text
        doc["source"] = collection_name
        self.add_documents([doc])

    def query_evidence(self, query_text, gene=None, collections=None, n_results=5):
        return self.query(query_text, k=n_results, gene=gene)

rag_engine = RAGEngine()
