"""Tests for A2A Protocol, Google ADK Agents, LangGraph Auditor, and Mock ERP API."""
from fastapi.testclient import TestClient

from config.settings import settings
from src.a2a.protocol import a2a_registry
from src.a2a.server import app as a2a_app
from src.agents.langgraph_auditor import build_auditor_graph, run_invoice_audit
from src.erp.server import app as erp_app
from src.gateway.litellm_client import llm_gateway
from src.mcp_servers.invoice_tools import invoice_watcher_tool


def test_a2a_discovery_lists_google_adk_agents():
    cards = a2a_registry.discover()
    names = {c.name for c in cards}
    assert {"ExtractorAgent", "TranslationAgent", "ReportingAgent"}.issubset(names)

    client = TestClient(a2a_app)
    resp = client.get("/.well-known/agent.json")
    assert resp.status_code == 200
    assert len(resp.json()["agents"]) >= 3


def test_mock_erp_api():
    client = TestClient(erp_app)
    r = client.get("/erp/po/PO-8801")
    assert r.status_code == 200
    assert r.json()["expected_total"] == 4500.0


def test_end_to_end_langgraph_and_adk_audit(monkeypatch):
    monkeypatch.setattr(settings, "use_mock_llm", True)
    files = {f["filename"]: f["path"] for f in invoice_watcher_tool()}

    clean_res = run_invoice_audit(files["invoice_en_clean.pdf"], thread_id="t-clean")
    assert clean_res["report"]["recommendation"] == "APPROVE"
    assert clean_res["report"]["discrepancies"] == []
    assert clean_res["indexed_chunks"] >= 1

    es_res = run_invoice_audit(files["factura_es_discrepancy.docx"], thread_id="t-es")
    assert es_res["report"]["recommendation"] == "REVIEW_REQUIRED"
    assert len(es_res["report"]["discrepancies"]) >= 2

    png_res = run_invoice_audit(files["invoice_scanned_en.png"], thread_id="t-png")
    assert png_res["report"]["invoice_number"] == "INV-2026-1004"
    assert png_res["report"]["recommendation"] == "APPROVE"


def test_a2a_http_task_send(monkeypatch):
    monkeypatch.setattr(settings, "use_mock_llm", True)
    files = {f["filename"]: f["path"] for f in invoice_watcher_tool()}
    client = TestClient(a2a_app)
    resp = client.post(
        "/a2a/tasks/send",
        json={
            "sender_agent": "pytest",
            "target_agent": "ExtractorAgent",
            "action": "extract_invoice",
            "payload": {"file_path": files["invoice_en_clean.pdf"]},
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "COMPLETED"
    assert data["result"]["invoice_number"] == "INV-2026-1001"


def test_langgraph_hitl_interrupt_and_resume(monkeypatch):
    monkeypatch.setattr(settings, "use_mock_llm", True)
    files = {f["filename"]: f["path"] for f in invoice_watcher_tool()}
    graph = build_auditor_graph(enable_hitl_interrupt=True)
    cfg = {"configurable": {"thread_id": "t-hitl"}}

    paused = graph.invoke({"file_path": files["rechnung_de_missing_po.pdf"]}, config=cfg)
    assert paused["report"]["recommendation"] == "REJECT" or paused["report"]["hitl_status"] == "PENDING"
    state = graph.get_state(cfg)
    assert state.next == ("hitl_review",)

    graph.update_state(cfg, {"hitl_decision": "APPROVED", "hitl_feedback": "Verified PO via vendor email"})
    resumed = graph.invoke(None, config=cfg)
    assert resumed["report"]["hitl_status"] == "APPROVED"
    assert resumed["report"]["recommendation"] == "APPROVE"
    assert resumed["report"]["hitl_feedback"] == "Verified PO via vendor email"
    assert resumed["indexed_chunks"] >= 1


def test_llm_not_live_soft_crash_audit(monkeypatch):
    monkeypatch.setattr(settings, "use_mock_llm", False)
    monkeypatch.setattr(settings, "litellm_model", "openai/offline-test")
    monkeypatch.setattr(settings, "litellm_api_base", "http://127.0.0.1:59999")
    monkeypatch.setattr(settings, "litellm_api_key", "")

    health = llm_gateway.check_health()
    assert health["live"] is False
    assert "not live" in health["message"].lower()

    files = {f["filename"]: f["path"] for f in invoice_watcher_tool()}
    res = run_invoice_audit(files["invoice_en_clean.pdf"], thread_id="t-soft-crash")
    report = res["report"]
    assert report["llm_live"] is False
    assert report["soft_crashed"] is True
    assert "not live" in report["llm_status_message"].lower()
    assert "SOFT CRASH" in report["summary"]
    assert report["recommendation"] == "REVIEW_REQUIRED"
