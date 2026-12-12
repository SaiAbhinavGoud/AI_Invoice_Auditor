"""LangGraph Agentic RAG Workflow.
Wires RAG Agents (Retrieval, Generation, Reflection) with
deterministic Pipeline Hooks (Vector Indexing, Chunk Rerank).
"""
from __future__ import annotations

from langgraph.graph import END, START, StateGraph

from src.agents.generation_agent import generation_agent_node
from src.agents.reflection_agent import reflection_agent_node
from src.agents.retrieval_agent import retrieval_agent_node
from src.agents.state import RAGState
from src.hooks import chunk_rerank_hook, vector_indexing_hook
from src.models.schemas import RAGResponse, RAGTriadScores


def build_rag_graph():
    builder = StateGraph(RAGState)
    builder.add_node("vector_indexing_hook", vector_indexing_hook)
    builder.add_node("retrieval_agent", retrieval_agent_node)
    builder.add_node("chunk_rerank_hook", chunk_rerank_hook)
    builder.add_node("generation_agent", generation_agent_node)
    builder.add_node("reflection_agent", reflection_agent_node)

    builder.add_edge(START, "vector_indexing_hook")
    builder.add_edge("vector_indexing_hook", "retrieval_agent")
    builder.add_edge("retrieval_agent", "chunk_rerank_hook")
    builder.add_edge("chunk_rerank_hook", "generation_agent")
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
