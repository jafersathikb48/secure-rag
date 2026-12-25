"""
Modular LangChain RAG Retrieval Pipeline.
Uses BAAI/bge-small-en-v1.5 (384-dimensional) and local FlashRank reranking.

Implements:
1. Qdrant Vector Store connection (Docker at localhost:6333).
2. HuggingFace Embeddings (BAAI/bge-small-en-v1.5, 384-dimensional).
3. Direct vector retrieval, with every candidate checked against the client-held root before it is decrypted.
4. Local FlashRank cross-encoder reranking (Top 20 -> Top 7).
"""
from __future__ import annotations

import os
os.environ["KMP_DUPLICATE_LIB_OK"] = "TRUE"
import logging
import warnings
from functools import lru_cache
from typing import List

from qdrant_client import QdrantClient

warnings.filterwarnings("ignore", category=DeprecationWarning)
logger = logging.getLogger("LangChainRetriever")


@lru_cache(maxsize=1)
def _get_qdrant_client(qdrant_url: str = "http://localhost:6333") -> QdrantClient:
    return QdrantClient(url=qdrant_url)


from langchain_core.embeddings import Embeddings

class LocalEmbeddingAdapter(Embeddings):
    """LangChain embedding interface reusing pre-warmed EmbeddingService."""
    def embed_documents(self, texts: List[str]) -> List[List[float]]:
        from core.embedding_service import EmbeddingService
        vecs = EmbeddingService.embed_batch(texts)
        return vecs.tolist()

    def embed_query(self, text: str) -> List[float]:
        from core.embedding_service import EmbeddingService
        vec = EmbeddingService.embed(text)
        return vec.tolist()


@lru_cache(maxsize=1)
def _get_embeddings():
    return LocalEmbeddingAdapter()


@lru_cache(maxsize=1)
def _get_compressor():
    try:
        from langchain.retrievers.document_compressors import FlashrankRerank
    except ImportError:
        from langchain_community.document_compressors.flashrank_rerank import FlashrankRerank

    return FlashrankRerank(
        model="ms-marco-TinyBERT-L-2-v2",
        top_n=7,
    )


def _verified_texts(client: QdrantClient, collection_name: str, point_ids: List[str]) -> List[str]:
    """
    Decrypt the given points after checking each one against the client-held root.
    Returns nothing if any point was changed, so the caller never sees unchecked text.
    """
    from config.settings import get_settings
    from crypto.encryption import decrypt_aes_gcm
    from crypto.hashing import sha256_hex
    from verification.trusted_store import TrustedStore

    found = {
        str(p.id): p.payload or {}
        for p in client.retrieve(collection_name=collection_name, ids=point_ids, with_payload=True)
    }
    payloads = [found[i] for i in point_ids if i in found]
    audit = TrustedStore.audit(collection_name, payloads)
    if not audit.integrity_ok:
        logger.warning(f"FlashRank candidates refused: {audit.reason}")
        return []

    texts = []
    for payload in payloads:
        try:
            text = decrypt_aes_gcm(
                payload["encrypted_content"], payload["nonce"], get_settings().DEFAULT_ENCRYPTION_KEY
            )
        except Exception as e:
            logger.warning(f"FlashRank candidates refused: decryption failed ({type(e).__name__})")
            return []
        if sha256_hex(text) != payload["chunk_hash"]:
            logger.warning("FlashRank candidates refused: content hash mismatch")
            return []
        texts.append(text.strip())
    return texts


def retrieve_optimized_chunks(
    user_query: str,
    collection_name: str = "org_1_collection",
    qdrant_url: str = "http://localhost:6333",
) -> List[str]:
    """
    Vector search, a check of every candidate against the client-held root, then FlashRank
    reranking. Returns the text of up to 7 chunks, or an empty list if any candidate was changed.

    Args:
        user_query: The incoming natural language question or search query.
        collection_name: Name of the target Qdrant collection (default: "org_1_collection").
        qdrant_url: URL for the local Qdrant instance.

    Returns:
        List of up to 7 decrypted text strings.
    """
    from langchain_qdrant import QdrantVectorStore

    client = _get_qdrant_client(qdrant_url)
    embeddings = _get_embeddings()

    # 1. Connect to existing Qdrant collection
    vector_store = QdrantVectorStore(
        client=client,
        collection_name=collection_name,
        embedding=embeddings,
        content_payload_key="text",
    )
    base_retriever = vector_store.as_retriever(search_kwargs={"k": 20})

    # 2. Base Vector Retrieval & Local FlashRank Cross-Encoder
    # Uses local vector retrieval directly to preserve 100% of LLM API quota for conversational synthesis
    try:
        candidate_docs = base_retriever.invoke(user_query)
    except Exception as bre:
        logger.debug(f"Base vector retriever fallback note: {bre}")
        candidate_docs = []

    # 3. Replace whatever text the database sent with the checked, decrypted text
    from langchain_core.documents import Document

    point_ids = [str(doc.metadata["_id"]) for doc in candidate_docs if doc.metadata.get("_id")]
    if not point_ids:
        return []
    candidate_docs = [
        Document(page_content=text)
        for text in _verified_texts(client, collection_name, point_ids)
        if text
    ]
    if not candidate_docs:
        return []

    # 4. Local FlashRank Cross-Encoder Reranking (top 20 -> top 7)
    ranked_documents = _get_compressor().compress_documents(documents=candidate_docs, query=user_query)
    return [doc.page_content for doc in ranked_documents][:7]
