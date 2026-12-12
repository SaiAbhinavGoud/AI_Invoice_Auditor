"""LangGraph Invoice Auditor Workflow.
Orchestrates Invoice-Monitor, Data Validation, Business Validation, and RAG Indexing,
while delegating Extraction, Translation, and Reporting to Google ADK agents via A2A.
"""
from __future__ import annotations

from typing import Any, TypedDict

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph

from config.settings import settings
import src.agents.adk_agents  # noqa: F401  # Ensure Google ADK agents are registered in A2A
from src.a2a.protocol import A2ATaskRequest, a2a_registry
from src.mcp_servers.invoice_tools import (
    business_validation_tool,
    data_completeness_checker_tool,
    invoice_watcher_tool,
)
from src.mcp_servers.rag_tools import vector_indexer_tool
from src.observability.langfuse_tracer import tracer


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


def _a2a_url(state: AuditorState) -> str | None:
    if "remote_a2a_url" in state:
        return state["remote_a2a_url"]
    return settings.a2a_base_url if settings.use_remote_a2a else None


def invoice_monitor_node(state: AuditorState) -> AuditorState:
    with tracer.trace_span("lg:InvoiceMonitorAgent", agent="Invoice-Monitor Agent", framework="LangGraph"):
        files = invoice_watcher_tool()
        target = state.get("file_path") or (files[0]["path"] if files else "")
        return {"discovered_files": files, "file_path": target, "rai_flags": state.get("rai_flags", [])}


def adk_extractor_node(state: AuditorState) -> AuditorState:
    req = A2ATaskRequest(
        sender_agent="LangGraphAuditor",
        target_agent="ExtractorAgent",
        action="extract_invoice",
        payload={"file_path": state["file_path"]},
    )
    resp = a2a_registry.invoke(req, remote_base_url=_a2a_url(state))
    return {
        "extracted_invoice": resp.result,
        "rai_flags": state.get("rai_flags", []) + resp.rai_flags,
    }


def adk_translator_node(state: AuditorState) -> AuditorState:
    req = A2ATaskRequest(
        sender_agent="LangGraphAuditor",
        target_agent="TranslationAgent",
        action="translate_invoice",
        payload={"extracted_invoice": state["extracted_invoice"]},
    )
    resp = a2a_registry.invoke(req, remote_base_url=_a2a_url(state))
    return {
        "translated_invoice": resp.result,
        "rai_flags": state.get("rai_flags", []) + resp.rai_flags,
    }


def invoice_data_validation_node(state: AuditorState) -> AuditorState:
    with tracer.trace_span("lg:InvoiceDataValidationAgent", agent="Invoice Data Validation Agent", framework="LangGraph"):
        res = data_completeness_checker_tool(state["translated_invoice"])
        return {"missing_fields": res["missing_fields"]}


def business_validation_node(state: AuditorState) -> AuditorState:
    with tracer.trace_span("lg:BusinessValidationAgent", agent="Business Validation Agent", framework="LangGraph"):
        res = business_validation_tool(state["translated_invoice"])
        return {"discrepancies": res["discrepancies"]}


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


def hitl_review_node(state: AuditorState) -> AuditorState:
    """Applies human-in-the-loop decision & feedback if provided."""
    report = dict(state.get("report", {}))
    decision = state.get("hitl_decision")
    feedback = state.get("hitl_feedback")
    if decision:
        report["hitl_status"] = decision
        if decision == "APPROVED":
            report["recommendation"] = "APPROVE"
        elif decision == "REJECTED":
            report["recommendation"] = "REJECT"
    if feedback:
        report["hitl_feedback"] = feedback
    return {"report": report}


def index_for_rag_node(state: AuditorState) -> AuditorState:
    with tracer.trace_span("lg:IndexAuditForRAG", agent="Indexing Agent", framework="LangGraph"):
        report = state.get("report", {})
        inv = state.get("translated_invoice", {}).get("invoice", {})
        doc_id = report.get("invoice_number", inv.get("source_file", "unknown"))
        lines = [
            f"Invoice Number: {doc_id}",
            f"Vendor: {report.get('vendor_name')}",
            f"PO Number: {report.get('po_number')}",
            f"Source Language: {report.get('source_language')} | Translation Confidence: {report.get('translation_confidence')}",
            f"Missing Fields: {', '.join(report.get('missing_fields', [])) or 'None'}",
            f"Recommendation: {report.get('recommendation')} | HITL Status: {report.get('hitl_status')}",
            f"Summary: {report.get('summary')}",
        ]
        for item in inv.get("line_items", []):
            lines.append(
                f"Line Item SKU {item.get('sku')}: {item.get('description')} | Qty={item.get('quantity')} | UnitPrice={item.get('unit_price')} | Total={item.get('line_total')}"
            )
        for d in report.get("discrepancies", []):
            lines.append(f"Discrepancy ({d.get('severity')}): {d.get('message')}")
        idx_res = vector_indexer_tool(
            doc_id=doc_id,
            text="\n".join(lines),
            metadata={"invoice_number": doc_id, "vendor": report.get("vendor_name"), "recommendation": report.get("recommendation")},
        )
        return {"indexed_chunks": idx_res["chunks_indexed"]}


def build_auditor_graph(enable_hitl_interrupt: bool = False):
    builder = StateGraph(AuditorState)
    builder.add_node("invoice_monitor", invoice_monitor_node)
    builder.add_node("adk_extractor", adk_extractor_node)
    builder.add_node("adk_translator", adk_translator_node)
    builder.add_node("invoice_data_validation", invoice_data_validation_node)
    builder.add_node("business_validation", business_validation_node)
    builder.add_node("adk_reporter", adk_reporter_node)
    builder.add_node("hitl_review", hitl_review_node)
    builder.add_node("index_for_rag", index_for_rag_node)

    builder.add_edge(START, "invoice_monitor")
    builder.add_edge("invoice_monitor", "adk_extractor")
    builder.add_edge("adk_extractor", "adk_translator")
    builder.add_edge("adk_translator", "invoice_data_validation")
    builder.add_edge("invoice_data_validation", "business_validation")
    builder.add_edge("business_validation", "adk_reporter")
    builder.add_edge("adk_reporter", "hitl_review")
    builder.add_edge("hitl_review", "index_for_rag")
    builder.add_edge("index_for_rag", END)

    checkpointer = MemorySaver()
    interrupt_before = ["hitl_review"] if enable_hitl_interrupt else None
    return builder.compile(checkpointer=checkpointer, interrupt_before=interrupt_before)


def run_invoice_audit(file_path: str, thread_id: str = "default") -> dict[str, Any]:
    graph = build_auditor_graph(enable_hitl_interrupt=False)
    config = {"configurable": {"thread_id": thread_id}}
    return graph.invoke({"file_path": file_path}, config=config)
