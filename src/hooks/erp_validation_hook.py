"""Deterministic ERP PO line-item cross-validation hook."""
from __future__ import annotations

from src.agents.state import AuditorState
from src.hooks.lifecycle_hooks import with_lifecycle_hooks
from src.mcp_servers.invoice_tools import business_validation_tool


@with_lifecycle_hooks("hook:ERPBusinessValidation", agent_name="erp_validation_hook", framework="Hook")
def erp_validation_hook(state: AuditorState) -> AuditorState:
    """Cross-verifies translated invoice line items against Mock ERP PO records."""
    res = business_validation_tool(state["translated_invoice"])
    return {"discrepancies": res["discrepancies"]}
