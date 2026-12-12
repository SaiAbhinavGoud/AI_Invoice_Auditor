"""LangGraph Retrieval Agent — validates query via pre-agent RAI hook and retrieves chunks from Qdrant."""
from __future__ import annotations

from src.agents.state import RAGState
from src.hooks.lifecycle_hooks import pre_agent_rai_hook
from src.mcp_servers.rag_tools import semantic_retriever_tool
from src.observability.langfuse_tracer import tracer


def retrieval_agent_node(state: RAGState) -> RAGState:
    query = state["query"]
    rai = pre_agent_rai_hook(query, mask_pii=False)
    if not rai.passed:
        return {"rai_blocked": True, "answer": "Query blocked by Responsible AI guardrails.", "retrieved_chunks": []}

    with tracer.trace_span("rag:RetrievalAgent", agent="Retrieval Agent", framework="LangGraph") as span:
        chunks = semantic_retriever_tool(query=rai.sanitized_text, top_k=8)
        return {"retrieved_chunks": chunks, "trace_id": span["trace_id"], "rai_blocked": False}
