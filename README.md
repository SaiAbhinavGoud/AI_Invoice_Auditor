# AI Invoice Auditor (Capstone Project)

End-to-end Agentic AI system for automated multilingual invoice extraction, translation, ERP validation, and Agentic RAG Q&A — built with **LangGraph**, **Google ADK**, **A2A Protocol**, **MCP**, **LiteLLM (Gemini Free Tier)**, **Qdrant**, **RAI Guardrails**, and **LangFuse**.

## System Graph (Presentation Overview)

```mermaid
flowchart TD
    %% Triggers & UI
    Inbox["Email / Dropzone (data/inbox)"] -->|"Hook"| H_Watch["invoice_watcher_hook"]
    UI["Streamlit UI (5 Tabs)"] -->|"Audit Trigger"| LG_Orch
    UI -->|"Q&A Query"| LG_RAG

    %% Main Invoice Auditor LangGraph
    subgraph LG_Orch["LangGraph: Invoice Auditor Workflow"]
        direction TB
        H_Watch -->|"A2A"| ADK_Ext["Google ADK: ExtractorAgent"]
        ADK_Ext -->|"A2A"| ADK_Trans["Google ADK: TranslationAgent"]
        ADK_Trans --> H_Comp["Hook: data_completeness_hook"]
        H_Comp --> H_ERP["Hook: erp_validation_hook"]
        H_ERP -->|"A2A"| ADK_Rep["Google ADK: ReportingAgent"]
        ADK_Rep --> H_HITL["Hook: hitl_review (interrupt_before)"]
        H_HITL --> H_Idx["Hook: index_audit_hook"]
    end

    %% MCP & External Systems
    ADK_Ext -.->|"MCP"| T_Harv["Data Harvester Tool (PDF/DOCX/OCR)"]
    ADK_Trans -.->|"MCP"| T_Lang["Lang-Bridge Tool"]
    H_Comp -.->|"YAML Rules"| Rules["validation_rules.yaml"]
    H_ERP -.->|"HTTP / Mock"| ERP["Mock ERP API (:8001)"]
    ADK_Rep -.->|"MCP"| T_Rep["Insight Reporter (HTML/PDF/CSV)"]
    H_Idx -->|"Upsert Chunks"| Qdrant[("Qdrant Vector DB")]

    %% Agentic RAG LangGraph
    subgraph LG_RAG["LangGraph: Agentic RAG Workflow"]
        direction TB
        H_VIdx["Hook: vector_indexing_hook"] --> RAG_Ret["Agent: retrieval_agent"]
        RAG_Ret --> H_Rank["Hook: chunk_rerank_hook"]
        H_Rank --> RAG_Gen["Agent: generation_agent"]
        RAG_Gen --> RAG_Ref["Agent: reflection_agent (RAG Triad)"]
    end

    Qdrant <-->|"Semantic Search"| RAG_Ret

    %% Shared Infrastructure
    ADK_Ext & ADK_Trans & ADK_Rep & RAG_Gen -->|"LiteLLM + Soft-Crash"| GW["LiteLLM Gateway (Gemini 3.5 Flash-Lite)"]
    LG_Orch & LG_RAG -->|"Pre/Post Checks"| RAI["RAI Guardrails (PII + Injection)"]
    LG_Orch & LG_RAG -->|"Spans & Triad Scores"| LF["LangFuse + Local Traces"]
```

## How to Explain This Architecture (In 5 Steps)

1. **Ingestion & Deterministic Hooks (`src/hooks/`)**: Incoming multilingual invoices (PDF, DOCX, scanned images) are picked up by `invoice_watcher_hook`, while non-LLM steps (YAML rule checks, Mock ERP line-item diffing, HITL checkpoints, Qdrant indexing, and chunk reranking) run as lightweight hooks rather than fake LLM agents.
2. **Dual-Framework Interoperability (`A2A` + `MCP`)**: **LangGraph** orchestrates the stateful workflow and communicates over the **Agent-to-Agent (A2A) Protocol** (`/.well-known/agent.json`, `/a2a/tasks/send`) with three **Google ADK (`LlmAgent`)** specialists (`ExtractorAgent`, `TranslationAgent`, `ReportingAgent`), which discover and invoke domain tools exposed via **MCP (`FastMCP`)**.
3. **Centralized LLM Gateway & Soft-Crash Safety (`src/gateway/`)**: All LLM calls route through **LiteLLM** (`gemini/gemini-3.5-flash-lite`) using versioned YAML prompt templates. If the LLM is offline or unreachable, `LLMNotLiveError` triggers a **soft crash** — clearly notifying the user while preserving deterministic validation results.
4. **Agentic RAG & Reflection (`src/agents/langgraph_rag.py`)**: Support agents query audited invoices through Qdrant vector search, score-fusion reranking, grounded LLM synthesis, and a `ReflectionAgent` scoring the **RAG Triad** (*Answer Relevance*, *Context Relevance*, *Groundedness*).
5. **Responsible AI & Observability**: `RAI Guardrails` mask PII (emails, IBANs, phones, keys) and block prompt injection before/after agent calls, while **LangFuse** (with local `data/traces.jsonl` fallback) traces every agent, hook, and A2A hop.

## Quick Start

1. **Install dependencies**
   ```bash
   pip install -r requirements.txt
   ```
2. **Configure environment**
   Copy `.env.example` to `.env` and add your Gemini API key (`LITELLM_MODEL=gemini/gemini-3.5-flash-lite`, `USE_MOCK_LLM=false`; or set `USE_MOCK_LLM=true` for offline demo mode).
3. **Generate sample multilingual invoices**
   ```bash
   python -m scripts.generate_sample_invoices
   ```
4. **Launch services (optional standalone APIs)**
   - Mock ERP API: `uvicorn src.erp.server:app --port 8001`
   - A2A Gateway: `uvicorn src.a2a.server:app --port 8002`
   - MCP Servers: `python -m src.mcp_servers.invoice_tools_server` / `python -m src.mcp_servers.rag_tools_server`
5. **Run the Streamlit UI**
   ```bash
   streamlit run app/streamlit_app.py
   ```
6. **Run automated tests**
   ```bash
   pytest -v
   ```
