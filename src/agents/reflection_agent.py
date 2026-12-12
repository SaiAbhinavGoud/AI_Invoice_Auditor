"""LangGraph Reflection Agent — evaluates responses using RAG Triad metrics."""
from __future__ import annotations

from src.agents.state import RAGState
from src.mcp_servers.rag_tools import rag_evaluator_tool
from src.models.schemas import RAGTriadScores
from src.observability.langfuse_tracer import tracer


def reflection_agent_node(state: RAGState) -> RAGState:
    if state.get("rai_blocked"):
        return {
            "triad_scores": RAGTriadScores(
                answer_relevance=0.0,
                context_relevance=0.0,
                groundedness=0.0,
                overall_score=0.0,
                feedback="Blocked by RAI guardrails.",
            ).model_dump()
        }
    if state.get("soft_crashed"):
        return {
            "triad_scores": RAGTriadScores(
                answer_relevance=0.0,
                context_relevance=0.0,
                groundedness=0.0,
                overall_score=0.0,
                feedback=f"Skipped evaluation (soft crash): {state.get('llm_status_message', 'LLM is not live')}",
            ).model_dump()
        }
    with tracer.trace_span("rag:ReflectionAgent", agent="Reflection Agent", framework="LangGraph"):
        scores = rag_evaluator_tool(
            query=state["query"],
            answer=state.get("answer", ""),
            reranked_chunks=state.get("reranked_chunks", []),
            trace_id=state.get("trace_id"),
        )
        return {"triad_scores": scores}
