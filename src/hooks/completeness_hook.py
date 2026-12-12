"""Deterministic YAML rule completeness validation hook (replaces non-LLM Data Validation Agent)."""
from __future__ import annotations

from src.agents.state import AuditorState
from src.hooks.lifecycle_hooks import with_lifecycle_hooks
from src.mcp_servers.invoice_tools import data_completeness_checker_tool


@with_lifecycle_hooks("hook:DataCompletenessCheck", agent_name="data_completeness_hook", framework="Hook")
def data_completeness_hook(state: AuditorState) -> AuditorState:
    """Validates required header and line-item fields against dynamic YAML rules."""
    res = data_completeness_checker_tool(state["translated_invoice"])
    return {"missing_fields": res["missing_fields"]}
