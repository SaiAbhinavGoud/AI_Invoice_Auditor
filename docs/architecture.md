# AI Invoice Auditor — Solution Architecture

## 1. High-Level Architecture Diagram

```mermaid
flowchart TD
    Inbox["Email Inbox / Filesystem Dropzone (data/inbox)"] --> Monitor["LangGraph: Invoice-Monitor Agent"]
    Monitor -->|"A2A Protocol"| ADK_Ext["Google ADK: Extractor Agent"]
    ADK_Ext -->|"MCP"| T_Harv["Data Harvester Tool (PDF/DOCX/OCR)"]
    ADK_Ext -->|"A2A Protocol"| ADK_Trans["Google ADK: Translation Agent"]
    ADK_Trans -->|"MCP"| T_Lang["Lang-Bridge Tool (LiteLLM)"]
    ADK_Trans -->|"A2A Protocol"| LG_Val["LangGraph: Invoice Data & Business Validation Agents"]
    LG_Val -->|"MCP"| T_Comp["DataCompletenessChecker (YAML Rules)"]
    LG_Val -->|"MCP"| T_Biz["Business Validation Tool (Mock ERP API)"]
    LG_Val -->|"A2A Protocol"| ADK_Rep["Google ADK: Reporting Agent"]
    ADK_Rep -->|"MCP"| T_Rep["Insight Reporter Tool (HTML/PDF/CSV)"]
    ADK_Rep --> HITL["Human-in-the-Loop (HITL) Review"]
    HITL --> Index["LangGraph RAG: Indexing Agent (Qdrant)"]

    User["Support Agent (Streamlit UI)"] --> RAG["LangGraph Agentic RAG: Retrieval -> Augmentation -> Generation -> Reflection"]
    RAG -->|"RAG Triad Scores"| LF["LangFuse Observability + RAI Guardrails"]
```

## 2. Email Inbox Monitoring Design (Requirement #1)
For production deployment, the `Invoice-Monitor Agent` connects to a corporate mailbox via **IMAP IDLE** or **Microsoft Graph Webhook / Gmail PubSub** using OAuth2 service credentials:
1. Polls or receives push notifications for unread emails matching `subject:invoice OR has:attachment`.
2. Validates sender domain against an allowlist and scans attachments (`.pdf`, `.docx`, `.png`, `.jpg`) for malware/size limits.
3. Saves attachments to a staging bucket (`data/inbox/`) with message-ID deduplication and triggers the LangGraph workflow.
4. For the capstone implementation, `invoice_watcher_tool` monitors `data/inbox/` directly on the local filesystem.

## 3. Dual-Framework, Agents vs Hooks & Protocol Design
* **True LLM / Reasoning Agents (`src/agents/`)**:
  * **Google ADK (`LlmAgent`)**: `extractor_agent.py` (`ExtractorAgent`), `translation_agent.py` (`TranslationAgent`), `reporting_agent.py` (`ReportingAgent`).
  * **LangGraph RAG Agents**: `retrieval_agent.py` (`RetrievalAgent`), `generation_agent.py` (`GenerationAgent`), `reflection_agent.py` (`ReflectionAgent`).
* **Deterministic & Lifecycle Hooks (`src/hooks/`)**:
  * `inbox_watcher_hook.py` (filesystem inbox scan), `completeness_hook.py` (YAML rule validation), `erp_validation_hook.py` (Mock ERP PO cross-check), `hitl_hook.py` (HITL approval/feedback), `rag_hooks.py` (Qdrant vector indexing & chunk reranking), `lifecycle_hooks.py` (RAI pre/post checks & LangFuse span tracing).
* **LangGraph Orchestrators**: `langgraph_auditor.py` and `langgraph_rag.py` wire the Agents and Hooks into stateful graphs.
* **A2A Protocol**: `/.well-known/agent.json` discovery + `/a2a/tasks/send` task invocation between LangGraph and Google ADK.
* **MCP (`FastMCP`)**: 6 Invoice tools (`src/mcp_servers/invoice_tools_server.py`) and 5 RAG tools (`src/mcp_servers/rag_tools_server.py`).
* **RAI Guardrails & Observability**: PII masking, prompt-injection detection, output safety checks (`src/rai/guardrails.py`), and LangFuse/local trace logging (`src/observability/langfuse_tracer.py`).
