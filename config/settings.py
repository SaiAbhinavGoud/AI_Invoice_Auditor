"""Centralized configuration for AI Invoice Auditor."""
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


BASE_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(BASE_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # LLM Gateway (LiteLLM)
    litellm_model: str = "gemini/gemini-3.5-flash-lite"
    litellm_vision_model: str = "gemini/gemini-3.5-flash-lite"
    litellm_api_base: str = ""
    litellm_api_key: str = ""
    use_mock_llm: bool = False

    # Embeddings & Reranker
    embedding_model: str = "BAAI/bge-m3"
    reranker_model: str = "cross-encoder/ms-marco-MiniLM-L-6-v2"
    use_local_hash_embeddings: bool = True

    # Qdrant Vector DB
    qdrant_path: str = str(BASE_DIR / "data" / "qdrant_db")
    qdrant_collection: str = "invoices_rag"

    # LangFuse Observability
    langfuse_public_key: str = ""
    langfuse_secret_key: str = ""
    langfuse_host: str = "https://cloud.langfuse.com"

    # Services & Directories
    erp_api_url: str = "http://127.0.0.1:8001"
    a2a_base_url: str = "http://127.0.0.1:8002"
    use_remote_erp: bool = False
    use_remote_a2a: bool = False
    inbox_dir: str = str(BASE_DIR / "data" / "inbox")
    processed_dir: str = str(BASE_DIR / "data" / "processed")
    reports_dir: str = str(BASE_DIR / "data" / "reports")
    rules_path: str = str(BASE_DIR / "config" / "validation_rules.yaml")
    prompts_dir: str = str(BASE_DIR / "config" / "prompts")


settings = Settings()
