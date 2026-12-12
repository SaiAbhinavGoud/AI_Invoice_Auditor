"""LangGraph Generation Agent — synthesizes grounded RAG answers with soft-crash protection."""
from __future__ import annotations

from config.settings import settings
from src.agents.state import RAGState
from src.gateway.litellm_client import LLMNotLiveError
from src.mcp_servers.rag_tools import response_synthesizer_tool
from src.observability.langfuse_tracer import tracer


def generation_agent_node(state: RAGState) -> RAGState:
    if state.get("rai_blocked"):
        return {}
    chunks = state.get("reranked_chunks", [])
    with tracer.trace_span("rag:GenerationAgent", agent="Generation Agent", framework="LangGraph"):
        try:
            answer = response_synthesizer_tool(query=state["query"], reranked_chunks=chunks)
            msg = "Mock mode active (USE_MOCK_LLM=true)" if settings.use_mock_llm else "LLM live"
            return {"answer": answer, "llm_live": True, "soft_crashed": False, "llm_status_message": msg}
        except LLMNotLiveError as exc:
            return {
                "answer": f"⚠️ Soft Crash — LLM is not live ({exc}). Retrieved {len(chunks)} context chunks, but answer synthesis could not run.",
                "llm_live": False,
                "soft_crashed": True,
                "llm_status_message": str(exc),
            }
