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

## 3. Dual-Framework & Protocol Design
* **LangGraph**: Stateful orchestration, validation, HITL checkpointing, and the 5-agent RAG pipeline (`Indexing`, `Retrieval`, `Augmentation`, `Generation`, `Reflection`).
* **Google ADK (`LlmAgent`)**: `ExtractorAgent`, `TranslationAgent`, and `ReportingAgent`.
* **A2A Protocol**: `/.well-known/agent.json` discovery + `/a2a/tasks/send` task invocation between LangGraph and Google ADK.
* **MCP (`FastMCP`)**: 6 Invoice tools (`src/mcp_servers/invoice_tools_server.py`) and 5 RAG tools (`src/mcp_servers/rag_tools_server.py`).
* **RAI Guardrails**: PII masking (emails, IBANs, phones, cards), prompt-injection detection, and output safety checks (`src/rai/guardrails.py`).
* **Observability**: LangFuse span & RAG Triad score logging with local JSONL trace persistence (`src/observability/langfuse_tracer.py`).
