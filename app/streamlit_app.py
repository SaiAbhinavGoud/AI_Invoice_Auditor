"""Streamlit UI for AI Invoice Auditor."""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import streamlit as st

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from config.settings import settings
from src.a2a.protocol import a2a_registry
from src.agents.langgraph_auditor import build_auditor_graph, run_invoice_audit
from src.agents.langgraph_rag import ask_rag, build_rag_graph
from src.gateway.litellm_client import llm_gateway
from src.mcp_servers.invoice_tools import invoice_watcher_tool
from src.observability.langfuse_tracer import tracer
from src.reporting.report_generator import export_reports

st.set_page_config(page_title="AI Invoice Auditor", page_icon="🧾", layout="wide")
st.title("🧾 AI Invoice Auditor — Agentic Multilingual Audit & RAG")
st.caption("LangGraph + Google ADK | A2A Protocol | MCP Tools | LiteLLM | RAI Guardrails | LangFuse")

with st.sidebar:
    st.header("LLM Gateway Settings")
    allow_mock = st.toggle(
        "Use Offline Mock Fallback",
        value=settings.use_mock_llm,
        help="When off, the app attempts live LLM calls and performs a soft crash if the LLM is offline.",
    )
    settings.use_mock_llm = allow_mock

health = llm_gateway.check_health()
if health["live"]:
    st.success(f"🟢 {health['message']}")
elif health["mode"] == "MOCK":
    st.info(f"🟡 {health['message']}")
else:
    st.error(f"🔴 {health['message']} Soft-crash protection is active: deterministic checks will run, and LLM steps will report offline cleanly.")

if "audit_results" not in st.session_state:
    st.session_state["audit_results"] = {}

tab1, tab2, tab3, tab4, tab5 = st.tabs(
    [
        "📥 Inbox & Audit Pipeline",
        "📊 Validation Reports",
        "💬 Agentic RAG Q&A",
        "🔍 Observability & A2A",
        "🔀 LangGraph Workflows",
    ]
)

with tab1:
    st.subheader("Simulated Email Attachment Inbox")
    uploaded = st.file_uploader("Upload an invoice (PDF, DOCX, PNG, JPG, TXT)", type=["pdf", "docx", "png", "jpg", "jpeg", "txt"])
    if uploaded is not None:
        dest = Path(settings.inbox_dir) / uploaded.name
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(uploaded.getvalue())
        st.success(f"Saved {uploaded.name} to {settings.inbox_dir}")

    files = invoice_watcher_tool()
    if not files:
        st.info("No invoices found in data/inbox/. Run `python -m scripts.generate_sample_invoices` or upload one above.")
    else:
        st.dataframe(pd.DataFrame(files), use_container_width=True)
        col1, col2 = st.columns([3, 1])
        selected_name = col1.selectbox("Select invoice to audit", [f["filename"] for f in files])
        if col2.button("Run Agentic Audit", type="primary"):
            target_path = next(f["path"] for f in files if f["filename"] == selected_name)
            try:
                with st.spinner("Running LangGraph + Google ADK (via A2A & MCP)..."):
                    res = run_invoice_audit(target_path)
                    st.session_state["audit_results"][selected_name] = res
                rep = res.get("report", {})
                if rep.get("soft_crashed"):
                    st.warning(f"⚠️ Soft Crash — LLM is not live: {rep.get('llm_status_message')}")
                else:
                    st.success(f"Audit completed for {selected_name}!")
            except Exception as exc:
                st.error(f"⚠️ Soft Crash during audit of {selected_name}: {exc}")

    if st.session_state["audit_results"]:
        st.divider()
        st.subheader("Human-in-the-Loop (HITL) Review")
        for fname, res in st.session_state["audit_results"].items():
            rep = res.get("report", {})
            with st.expander(f"{fname} — {rep.get('invoice_number')} [{rep.get('recommendation')}]", expanded=True):
                st.write(f"**Vendor:** {rep.get('vendor_name')} | **PO:** {rep.get('po_number') or 'MISSING'} | **Language:** {rep.get('source_language')} (Confidence: {rep.get('translation_confidence')})")
                st.write(f"**Summary:** {rep.get('summary')}")
                if rep.get("rai_flags"):
                    st.warning(f"RAI Flags: {rep['rai_flags']}")
                c1, c2, c3 = st.columns([1, 1, 3])
                fb = c3.text_input("Reviewer Feedback", key=f"fb_{fname}", value=rep.get("hitl_feedback") or "")
                if c1.button("Approve", key=f"app_{fname}"):
                    rep["hitl_status"] = "APPROVED"
                    rep["recommendation"] = "APPROVE"
                    rep["hitl_feedback"] = fb
                    st.rerun()
                if c2.button("Reject", key=f"rej_{fname}"):
                    rep["hitl_status"] = "REJECTED"
                    rep["recommendation"] = "REJECT"
                    rep["hitl_feedback"] = fb
                    st.rerun()

with tab2:
    st.subheader("Validation Reports & Exports (HTML / PDF / CSV)")
    if not st.session_state["audit_results"]:
        st.info("Run an audit in Tab 1 to view and export validation reports.")
    else:
        for fname, res in st.session_state["audit_results"].items():
            rep = res.get("report", {})
            st.markdown(f"### {rep.get('invoice_number')} ({fname})")
            st.write("**Missing Fields:**", rep.get("missing_fields") or ["None"])
            if rep.get("discrepancies"):
                st.dataframe(pd.DataFrame(rep["discrepancies"]), use_container_width=True)
            else:
                st.success("No ERP discrepancies found.")
            if st.button(f"Export HTML / PDF / CSV for {rep.get('invoice_number')}", key=f"exp_{fname}"):
                paths = export_reports(rep)
                st.success(f"Exported: {paths}")

with tab3:
    st.subheader("Support Agent Q&A (5-Agent LangGraph RAG)")
    query = st.text_input("Ask a question about audited invoices (e.g., 'Which invoice has a price discrepancy?' or 'What is PO-8801 total?')")
    if st.button("Ask RAG Agents") and query.strip():
        try:
            with st.spinner("Running Indexing -> Retrieval -> Augmentation -> Generation -> Reflection..."):
                rag_res = ask_rag(query)
            if rag_res.soft_crashed:
                st.error(f"⚠️ Soft Crash — LLM is not live: {rag_res.llm_status_message}")
            st.markdown(f"**Answer:** {rag_res.answer}")
            if rag_res.triad_scores:
                t = rag_res.triad_scores
                m1, m2, m3, m4 = st.columns(4)
                m1.metric("Answer Relevance", t.answer_relevance)
                m2.metric("Context Relevance", t.context_relevance)
                m3.metric("Groundedness", t.groundedness)
                m4.metric("Overall Triad", t.overall_score)
            with st.expander("Reranked Context Chunks"):
                st.json(rag_res.reranked_chunks)
        except Exception as exc:
            st.error(f"⚠️ Soft Crash during RAG Q&A: {exc}")

with tab4:
    st.subheader("A2A Protocol Agent Registry")
    cards = [c.model_dump() for c in a2a_registry.discover()]
    st.dataframe(pd.DataFrame(cards), use_container_width=True)
    st.subheader("Recent Observability Traces (LangFuse / Local JSONL)")
    traces = tracer.get_recent_traces(limit=30)
    if traces:
        st.dataframe(pd.DataFrame(traces), use_container_width=True)
    else:
        st.info("No traces recorded yet.")


def _langgraph_to_dot(compiled_graph, title: str) -> str:
    drawable = compiled_graph.get_graph()
    lines = [
        f'digraph "{title}" {{',
        '  rankdir=TB;',
        '  node [shape=box, style="rounded,filled", fontname="Arial", fontsize=11];',
    ]
    for node_id in drawable.nodes:
        if node_id in ("__start__", "__end__"):
            fill, label = "#e5e7eb", node_id.strip("_").upper()
            lines.append(f'  "{node_id}" [label="{label}", shape=oval, fillcolor="{fill}"];')
        elif node_id.startswith("adk_"):
            fill, label = "#dcfce7", f"{node_id}\\n(Google ADK via A2A)"
            lines.append(f'  "{node_id}" [label="{label}", fillcolor="{fill}"];')
        elif node_id == "hitl_review":
            fill, label = "#fef3c7", f"{node_id}\\n(HITL Hook: interrupt_before)"
            lines.append(f'  "{node_id}" [label="{label}", style="dashed,filled", fillcolor="{fill}"];')
        elif node_id.endswith("_hook"):
            fill, label = "#f1f5f9", f"{node_id}\\n(Deterministic Hook)"
            lines.append(f'  "{node_id}" [label="{label}", style="dashed,filled", fillcolor="{fill}"];')
        else:
            fill = "#dbeafe"
            lines.append(f'  "{node_id}" [label="{node_id}\\n(LangGraph Agent)", fillcolor="{fill}"];')
    for edge in drawable.edges:
        style = ' [style=dashed, label="conditional"]' if edge.conditional else ""
        lines.append(f'  "{edge.source}" -> "{edge.target}"{style};')
    lines.append("}")
    return "\n".join(lines)


with tab5:
    st.subheader("Compiled LangGraph State Workflows (Agents + Hooks)")
    st.caption("Blue = LangGraph Agent | Green = Google ADK Agent (via A2A) | Gray Dashed = Deterministic Hook | Amber = HITL Hook")
    col_a, col_b = st.columns(2)

    auditor_graph = build_auditor_graph(enable_hitl_interrupt=True)
    rag_graph = build_rag_graph()

    with col_a:
        st.markdown("### 1. Invoice Auditor Graph")
        st.graphviz_chart(_langgraph_to_dot(auditor_graph, "InvoiceAuditor"))
        with st.expander("Mermaid Source (Invoice Auditor)"):
            st.code(auditor_graph.get_graph().draw_mermaid(), language="mermaid")

    with col_b:
        st.markdown("### 2. Agentic RAG Graph (5 Roles)")
        st.graphviz_chart(_langgraph_to_dot(rag_graph, "AgenticRAG"))
        with st.expander("Mermaid Source (Agentic RAG)"):
            st.code(rag_graph.get_graph().draw_mermaid(), language="mermaid")
