# AI Invoice Auditor (Capstone Project)

End-to-end Agentic AI system for automated multilingual invoice extraction, translation, ERP validation, and Agentic RAG Q&A.

## Quick Start

1. **Install dependencies**
   ```bash
   pip install -r requirements.txt
   ```
2. **Configure environment**
   Copy `.env.example` to `.env` (defaults to `USE_MOCK_LLM=true` for offline/zero-GPU execution; set `USE_MOCK_LLM=false` and start Ollama with `qwen2.5:7b` for live LLM inference).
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
