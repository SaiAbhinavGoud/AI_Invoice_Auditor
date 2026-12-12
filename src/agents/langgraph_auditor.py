"""LangGraph Invoice Auditor Workflow.
Wires real Agents (Google ADK via A2A + Business Validation Agent) with
deterministic Pipeline Hooks (Inbox Watcher, Data Completeness, HITL, RAG Indexing).
"""
from __future__ import annotations

from typing import Any

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph

from config.settings import settings
import src.agents.adk_agents  # noqa: F401  # Ensures Google ADK agents are registered in A2A
from src.a2a.protocol import A2ATaskRequest, a2a_registry
from src.agents.state import AuditorState
from src.hooks import (
    data_completeness_hook,
    erp_validation_hook,
    hitl_review_hook,
    index_audit_hook,
    invoice_watcher_hook,
    post_agent_safety_hook,
)


def _a2a_url(state: AuditorState) -> str | None:
    if "remote_a2a_url" in state:
        return state["remote_a2a_url"]
    return settings.a2a_base_url if settings.use_remote_a2a else None


def adk_extractor_node(state: AuditorState) -> AuditorState:
    req = A2ATaskRequest(
        sender_agent="LangGraphAuditor",
        target_agent="ExtractorAgent",
        action="extract_invoice",
        payload={"file_path": state["file_path"]},
    )
    resp = a2a_registry.invoke(req, remote_base_url=_a2a_url(state))
    flags = post_agent_safety_hook(resp.result)
    return {
        "extracted_invoice": resp.result,
        "rai_flags": state.get("rai_flags", []) + resp.rai_flags + flags,
    }


def adk_translator_node(state: AuditorState) -> AuditorState:
    req = A2ATaskRequest(
        sender_agent="LangGraphAuditor",
        target_agent="TranslationAgent",
        action="translate_invoice",
        payload={"extracted_invoice": state["extracted_invoice"]},
    )
    resp = a2a_registry.invoke(req, remote_base_url=_a2a_url(state))
    flags = post_agent_safety_hook(resp.result)
    return {
        "translated_invoice": resp.result,
        "rai_flags": state.get("rai_flags", []) + resp.rai_flags + flags,
    }


def adk_reporter_node(state: AuditorState) -> AuditorState:
    req = A2ATaskRequest(
        sender_agent="LangGraphAuditor",
        target_agent="ReportingAgent",
        action="generate_report",
        payload={
            "translated_invoice": state["translated_invoice"],
            "missing_fields": state.get("missing_fields", []),
            "discrepancies": state.get("discrepancies", []),
            "rai_flags": state.get("rai_flags", []),
        },
    )
    resp = a2a_registry.invoke(req, remote_base_url=_a2a_url(state))
    return {"report": resp.result}


def build_auditor_graph(enable_hitl_interrupt: bool = False):
    builder = StateGraph(AuditorState)
    # Deterministic Hooks
    builder.add_node("invoice_watcher_hook", invoice_watcher_hook)
    builder.add_node("data_completeness_hook", data_completeness_hook)
    builder.add_node("erp_validation_hook", erp_validation_hook)
    builder.add_node("hitl_review", hitl_review_hook)
    builder.add_node("index_audit_hook", index_audit_hook)
    # Agents (Google ADK via A2A)
    builder.add_node("adk_extractor", adk_extractor_node)
    builder.add_node("adk_translator", adk_translator_node)
    builder.add_node("adk_reporter", adk_reporter_node)

    builder.add_edge(START, "invoice_watcher_hook")
    builder.add_edge("invoice_watcher_hook", "adk_extractor")
    builder.add_edge("adk_extractor", "adk_translator")
    builder.add_edge("adk_translator", "data_completeness_hook")
    builder.add_edge("data_completeness_hook", "erp_validation_hook")
    builder.add_edge("erp_validation_hook", "adk_reporter")
    builder.add_edge("adk_reporter", "hitl_review")
    builder.add_edge("hitl_review", "index_audit_hook")
    builder.add_edge("index_audit_hook", END)

    checkpointer = MemorySaver()
    interrupt_before = ["hitl_review"] if enable_hitl_interrupt else None
    return builder.compile(checkpointer=checkpointer, interrupt_before=interrupt_before)


def run_invoice_audit(file_path: str, thread_id: str = "default") -> dict[str, Any]:
    graph = build_auditor_graph(enable_hitl_interrupt=False)
    config = {"configurable": {"thread_id": thread_id}}
    return graph.invoke({"file_path": file_path}, config=config)
