"""LangGraph Agentic RAG Workflow.
Implements the 5 RAG agent roles:
1. Indexing Agent
2. Retrieval Agent
3. Augmentation Agent
4. Generation Agent
5. Reflection Agent (RAG Triad: Answer Relevance, Context Relevance, Groundedness)
"""
from __future__ import annotations

from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph

from config.settings import settings
from src.gateway.litellm_client import LLMNotLiveError
from src.mcp_servers.rag_tools import (
    chunk_ranker_tool,
    rag_evaluator_tool,
    response_synthesizer_tool,
    semantic_retriever_tool,
    vector_indexer_tool,
)
from src.models.schemas import RAGResponse, RAGTriadScores
from src.observability.langfuse_tracer import tracer
from src.rai.guardrails import guardrails


class RAGState(TypedDict, total=False):
    query: str
    doc_to_index: dict[str, Any]
    retrieved_chunks: list[dict[str, Any]]
    reranked_chunks: list[dict[str, Any]]
    answer: str
    triad_scores: dict[str, Any]
    trace_id: str
    rai_blocked: bool
    llm_live: bool
    soft_crashed: bool
    llm_status_message: str


def indexing_agent_node(state: RAGState) -> RAGState:
    doc = state.get("doc_to_index")
    if not doc:
        return {}
    with tracer.trace_span("rag:IndexingAgent", agent="Indexing Agent", framework="LangGraph"):
        vector_indexer_tool(doc_id=doc["doc_id"], text=doc["text"], metadata=doc.get("metadata"))
    return {}


def retrieval_agent_node(state: RAGState) -> RAGState:
    query = state["query"]
    rai = guardrails.sanitize_input(query, mask_pii=False)
    if not rai.passed:
        return {"rai_blocked": True, "answer": "Query blocked by Responsible AI guardrails.", "retrieved_chunks": []}

    with tracer.trace_span("rag:RetrievalAgent", agent="Retrieval Agent", framework="LangGraph") as span:
        chunks = semantic_retriever_tool(query=rai.sanitized_text, top_k=8)
        return {"retrieved_chunks": chunks, "trace_id": span["trace_id"], "rai_blocked": False}


def augmentation_agent_node(state: RAGState) -> RAGState:
    if state.get("rai_blocked"):
        return {"reranked_chunks": []}
    with tracer.trace_span("rag:AugmentationAgent", agent="Augmentation Agent", framework="LangGraph"):
        reranked = chunk_ranker_tool(query=state["query"], chunks=state.get("retrieved_chunks", []), top_n=4)
        return {"reranked_chunks": reranked}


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


def build_rag_graph():
    builder = StateGraph(RAGState)
    builder.add_node("indexing_agent", indexing_agent_node)
    builder.add_node("retrieval_agent", retrieval_agent_node)
    builder.add_node("augmentation_agent", augmentation_agent_node)
    builder.add_node("generation_agent", generation_agent_node)
    builder.add_node("reflection_agent", reflection_agent_node)

    builder.add_edge(START, "indexing_agent")
    builder.add_edge("indexing_agent", "retrieval_agent")
    builder.add_edge("retrieval_agent", "augmentation_agent")
    builder.add_edge("augmentation_agent", "generation_agent")
    builder.add_edge("generation_agent", "reflection_agent")
    builder.add_edge("reflection_agent", END)
    return builder.compile()


def ask_rag(query: str) -> RAGResponse:
    graph = build_rag_graph()
    result = graph.invoke({"query": query})
    return RAGResponse(
        query=query,
        answer=result.get("answer", ""),
        retrieved_chunks=result.get("retrieved_chunks", []),
        reranked_chunks=result.get("reranked_chunks", []),
        triad_scores=RAGTriadScores(**result["triad_scores"]) if result.get("triad_scores") else None,
        rai_checked=not result.get("rai_blocked", False),
        llm_live=result.get("llm_live", True),
        soft_crashed=result.get("soft_crashed", False),
        llm_status_message=result.get("llm_status_message", "LLM live"),
    )
