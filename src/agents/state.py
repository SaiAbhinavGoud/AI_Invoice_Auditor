"""Shared TypedDict state schemas for LangGraph workflows."""
from __future__ import annotations

from typing import Any, TypedDict


class AuditorState(TypedDict, total=False):
    file_path: str
    remote_a2a_url: str | None
    discovered_files: list[dict[str, str]]
    extracted_invoice: dict[str, Any]
    translated_invoice: dict[str, Any]
    missing_fields: list[str]
    discrepancies: list[dict[str, Any]]
    rai_flags: list[str]
    report: dict[str, Any]
    hitl_decision: str
    hitl_feedback: str
    indexed_chunks: int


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
