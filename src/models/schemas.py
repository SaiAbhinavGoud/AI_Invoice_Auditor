"""Core Pydantic schemas for invoices, validation, RAG, and A2A communication."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal, Optional
from pydantic import BaseModel, Field


class LineItem(BaseModel):
    sku: Optional[str] = None
    description: str
    quantity: float = 0.0
    unit_price: float = 0.0
    line_total: float = 0.0


class ExtractedInvoice(BaseModel):
    source_file: str
    detected_language: str = "en"
    invoice_number: Optional[str] = None
    invoice_date: Optional[str] = None
    vendor_name: Optional[str] = None
    vendor_tax_id: Optional[str] = None
    po_number: Optional[str] = None
    currency: str = "USD"
    subtotal: Optional[float] = None
    tax_amount: Optional[float] = None
    total_amount: Optional[float] = None
    line_items: list[LineItem] = Field(default_factory=list)
    raw_text: str = ""
    extraction_confidence: float = 1.0


class TranslatedInvoice(BaseModel):
    invoice: ExtractedInvoice
    source_language: str
    target_language: str = "en"
    translation_confidence: float = 1.0
    translated_notes: list[str] = Field(default_factory=list)


class Discrepancy(BaseModel):
    field: str
    line_item_sku: Optional[str] = None
    invoice_value: Any
    erp_value: Any
    severity: Literal["LOW", "MEDIUM", "HIGH"] = "MEDIUM"
    message: str


class ValidationReport(BaseModel):
    invoice_number: str
    source_file: str
    vendor_name: str
    po_number: Optional[str] = None
    source_language: str
    translation_confidence: float
    missing_fields: list[str] = Field(default_factory=list)
    discrepancies: list[Discrepancy] = Field(default_factory=list)
    rai_flags: list[str] = Field(default_factory=list)
    recommendation: Literal["APPROVE", "REVIEW_REQUIRED", "REJECT"] = "REVIEW_REQUIRED"
    summary: str = ""
    hitl_status: Literal["PENDING", "APPROVED", "REJECTED", "NOT_REQUIRED"] = "NOT_REQUIRED"
    hitl_feedback: Optional[str] = None
    llm_live: bool = True
    soft_crashed: bool = False
    llm_status_message: str = "LLM live"
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class RAGTriadScores(BaseModel):
    answer_relevance: float = Field(ge=0.0, le=1.0)
    context_relevance: float = Field(ge=0.0, le=1.0)
    groundedness: float = Field(ge=0.0, le=1.0)
    overall_score: float = Field(ge=0.0, le=1.0)
    feedback: str = ""


class RAGResponse(BaseModel):
    query: str
    answer: str
    retrieved_chunks: list[dict[str, Any]] = Field(default_factory=list)
    reranked_chunks: list[dict[str, Any]] = Field(default_factory=list)
    triad_scores: Optional[RAGTriadScores] = None
    rai_checked: bool = True
    llm_live: bool = True
    soft_crashed: bool = False
    llm_status_message: str = "LLM live"
