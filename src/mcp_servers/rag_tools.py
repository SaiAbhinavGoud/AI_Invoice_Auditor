"""Core implementations of the 5 Agentic RAG Tools exposed via MCP."""
from __future__ import annotations

import atexit
import hashlib
import math
import re
import uuid
from typing import Any

from qdrant_client import QdrantClient
from qdrant_client.models import Distance, PointStruct, VectorParams

from config.settings import settings
from src.gateway.litellm_client import llm_gateway
from src.observability.langfuse_tracer import tracer
from src.rai.guardrails import guardrails

EMBED_DIM = 128
_QDRANT_CLIENT: QdrantClient | None = None


def _close_qdrant() -> None:
    global _QDRANT_CLIENT
    if _QDRANT_CLIENT is not None:
        try:
            _QDRANT_CLIENT.close()
        except Exception:
            pass
        _QDRANT_CLIENT = None


atexit.register(_close_qdrant)


def get_qdrant_client() -> QdrantClient:
    global _QDRANT_CLIENT
    if _QDRANT_CLIENT is None:
        _QDRANT_CLIENT = QdrantClient(path=settings.qdrant_path)
        collections = [c.name for c in _QDRANT_CLIENT.get_collections().collections]
        if settings.qdrant_collection not in collections:
            _QDRANT_CLIENT.create_collection(
                collection_name=settings.qdrant_collection,
                vectors_config=VectorParams(size=EMBED_DIM, distance=Distance.COSINE),
            )
    return _QDRANT_CLIENT


def _embed_text(text: str) -> list[float]:
    """Deterministic lightweight token-hash embedding (or sentence-transformers if enabled)."""
    vec = [0.0] * EMBED_DIM
    tokens = re.findall(r"[a-z0-9_-]+", text.lower())
    for tok in tokens:
        h = int(hashlib.sha256(tok.encode("utf-8")).hexdigest(), 16)
        idx = h % EMBED_DIM
        sign = 1.0 if (h // EMBED_DIM) % 2 == 0 else -1.0
        vec[idx] += sign
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / norm for v in vec]


def vector_indexer_tool(doc_id: str, text: str, metadata: dict[str, Any] | None = None) -> dict[str, Any]:
    """Vector-Indexer Tool: Chunks document text, creates embeddings, and upserts into Qdrant."""
    client = get_qdrant_client()
    sanitized = guardrails.sanitize_input(text, mask_pii=True).sanitized_text
    chunks = [c.strip() for c in sanitized.split("\n") if c.strip()]
    if not chunks:
        chunks = [sanitized]

    points: list[PointStruct] = []
    for idx, chunk in enumerate(chunks):
        point_id = str(uuid.uuid5(uuid.NAMESPACE_DNS, f"{doc_id}_{idx}"))
        points.append(
            PointStruct(
                id=point_id,
                vector=_embed_text(chunk),
                payload={"doc_id": doc_id, "chunk_index": idx, "text": chunk, **(metadata or {})},
            )
        )
    client.upsert(collection_name=settings.qdrant_collection, points=points)
    return {"doc_id": doc_id, "chunks_indexed": len(points)}


def semantic_retriever_tool(query: str, top_k: int = 8) -> list[dict[str, Any]]:
    """Semantic-Retriever Tool: Embeds query and runs similarity search in Qdrant."""
    client = get_qdrant_client()
    q_vec = _embed_text(query)
    hits = client.query_points(
        collection_name=settings.qdrant_collection,
        query=q_vec,
        limit=top_k,
        with_payload=True,
    ).points
    return [
        {
            "id": str(hit.id),
            "score": float(hit.score),
            "text": (hit.payload or {}).get("text", ""),
            "metadata": {k: v for k, v in (hit.payload or {}).items() if k != "text"},
        }
        for hit in hits
    ]


def chunk_ranker_tool(query: str, chunks: list[dict[str, Any]], top_n: int = 4) -> list[dict[str, Any]]:
    """Chunk-Ranker Tool: Reranks retrieved chunks combining vector score & lexical overlap."""
    q_tokens = set(re.findall(r"[a-z0-9_-]+", query.lower()))
    reranked: list[dict[str, Any]] = []
    for ch in chunks:
        c_tokens = set(re.findall(r"[a-z0-9_-]+", ch.get("text", "").lower()))
        overlap = len(q_tokens & c_tokens) / (len(q_tokens) or 1)
        combined = 0.6 * float(ch.get("score", 0.0)) + 0.4 * overlap
        reranked.append({**ch, "rerank_score": round(combined, 4)})
    reranked.sort(key=lambda x: x["rerank_score"], reverse=True)
    return reranked[:top_n]


def response_synthesizer_tool(query: str, reranked_chunks: list[dict[str, Any]]) -> str:
    """Response-Synthesizer Tool: Uses LiteLLM gateway to synthesize grounded answer."""
    context = "\n".join(
        f"[{c.get('metadata', {}).get('doc_id', 'doc')}] {c.get('text', '')}"
        for c in reranked_chunks
    )
    return llm_gateway.complete(
        prompt_name="rag",
        variables={"context": context, "question": query},
        agent_name="ResponseSynthesizerTool",
        framework="MCP",
    )


def rag_evaluator_tool(
    query: str,
    answer: str,
    reranked_chunks: list[dict[str, Any]],
    trace_id: str | None = None,
) -> dict[str, Any]:
    """RAG-Evaluator Tool: Computes RAG Triad (Answer Relevance, Context Relevance, Groundedness)."""
    q_tokens = set(re.findall(r"[a-z0-9_-]+", query.lower()))
    a_tokens = set(re.findall(r"[a-z0-9_-]+", answer.lower()))
    ctx_text = " ".join(c.get("text", "") for c in reranked_chunks)
    ctx_tokens = set(re.findall(r"[a-z0-9_-]+", ctx_text.lower()))

    ans_rel = min(1.0, round(0.5 + 0.5 * (len(q_tokens & a_tokens) / (len(q_tokens) or 1)), 2)) if answer else 0.0
    ctx_rel = min(1.0, round(0.4 + 0.6 * (len(q_tokens & ctx_tokens) / (len(q_tokens) or 1)), 2)) if reranked_chunks else 0.0
    grounded = min(1.0, round(0.4 + 0.6 * (len(a_tokens & ctx_tokens) / (len(a_tokens) or 1)), 2)) if ctx_tokens else 0.0
    overall = round((ans_rel + ctx_rel + grounded) / 3.0, 2)

    if trace_id:
        tracer.log_score(trace_id, "rag_answer_relevance", ans_rel)
        tracer.log_score(trace_id, "rag_context_relevance", ctx_rel)
        tracer.log_score(trace_id, "rag_groundedness", grounded)

    return {
        "answer_relevance": ans_rel,
        "context_relevance": ctx_rel,
        "groundedness": grounded,
        "overall_score": overall,
        "feedback": "Grounded in retrieved invoice context." if overall >= 0.65 else "Low context support; verify manually.",
    }
