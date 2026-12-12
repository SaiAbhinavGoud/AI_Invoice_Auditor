"""Deterministic RAG pipeline hooks: vector indexing (Qdrant upsert) and chunk reranking."""
from __future__ import annotations

from src.agents.state import AuditorState, RAGState
from src.hooks.lifecycle_hooks import with_lifecycle_hooks
from src.mcp_servers.rag_tools import chunk_ranker_tool, vector_indexer_tool


@with_lifecycle_hooks("hook:VectorIndexing", agent_name="vector_indexing_hook", framework="Hook")
def vector_indexing_hook(state: RAGState) -> RAGState:
    """Indexes incoming documents into Qdrant before RAG retrieval if provided."""
    doc = state.get("doc_to_index")
    if not doc:
        return {}
    vector_indexer_tool(doc_id=doc["doc_id"], text=doc["text"], metadata=doc.get("metadata"))
    return {}


@with_lifecycle_hooks("hook:IndexAuditForRAG", agent_name="index_audit_hook", framework="Hook")
def index_audit_hook(state: AuditorState) -> AuditorState:
    """Post-audit hook that indexes audited invoice summaries and discrepancies into Qdrant."""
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


@with_lifecycle_hooks("hook:ChunkRerank", agent_name="chunk_rerank_hook", framework="Hook")
def chunk_rerank_hook(state: RAGState) -> RAGState:
    """Deterministic score-fusion hook combining vector cosine similarity and lexical overlap."""
    if state.get("rai_blocked"):
        return {"reranked_chunks": []}
    reranked = chunk_ranker_tool(query=state["query"], chunks=state.get("retrieved_chunks", []), top_n=4)
    return {"reranked_chunks": reranked}
