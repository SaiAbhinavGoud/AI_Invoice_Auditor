"""Deterministic filesystem watcher hook (replaces non-LLM Invoice-Monitor Agent)."""
from __future__ import annotations

from src.agents.state import AuditorState
from src.hooks.lifecycle_hooks import with_lifecycle_hooks
from src.mcp_servers.invoice_tools import invoice_watcher_tool


@with_lifecycle_hooks("hook:InvoiceWatcher", agent_name="invoice_watcher_hook", framework="Hook")
def invoice_watcher_hook(state: AuditorState) -> AuditorState:
    """Scans the local inbox directory for incoming invoice attachments."""
    files = invoice_watcher_tool()
    target = state.get("file_path") or (files[0]["path"] if files else "")
    return {"discovered_files": files, "file_path": target, "rai_flags": state.get("rai_flags", [])}
