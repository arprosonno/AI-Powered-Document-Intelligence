from __future__ import annotations

from datetime import datetime
from typing import Any, Literal, Optional
from pydantic import BaseModel, Field


class LineItem(BaseModel):
    description: Optional[str] = None
    quantity: Optional[float] = None
    unit_price: Optional[float] = None
    amount: Optional[float] = None


class ExtractedInvoice(BaseModel):
    invoice_number: Optional[str] = None
    invoice_date: Optional[str] = None
    supplier_name: Optional[str] = None
    customer_name: Optional[str] = None
    subtotal: Optional[float] = None
    tax: Optional[float] = None
    total: Optional[float] = None
    currency: Optional[str] = None
    line_items: list[LineItem] = Field(default_factory=list)
    uncertain_fields: list[str] = Field(default_factory=list)
    extraction_notes: Optional[str] = None


class ValidationIssue(BaseModel):
    code: str
    severity: Literal["error", "warning"] = "warning"
    field: Optional[str] = None
    message: str


class ValidationReport(BaseModel):
    is_valid: bool
    needs_manual_review: bool
    issues: list[ValidationIssue] = Field(default_factory=list)


class DocumentSummary(BaseModel):
    id: str
    filename: str
    file_type: str
    status: str
    ocr_used: bool = False
    page_or_sheet_count: int = 1
    invoice_number: Optional[str] = None
    supplier_name: Optional[str] = None
    customer_name: Optional[str] = None
    invoice_date: Optional[str] = None
    total: Optional[float] = None
    currency: Optional[str] = None
    needs_manual_review: bool = False
    created_at: datetime


class DocumentDetail(DocumentSummary):
    file_hash: str
    raw_text: str = ""
    extracted_data: dict[str, Any] = Field(default_factory=dict)
    validation_report: dict[str, Any] = Field(default_factory=dict)
    processing_history: list[dict[str, Any]] = Field(default_factory=list)
    error_message: Optional[str] = None
    updated_at: datetime


class ManualCorrectionRequest(BaseModel):
    extracted_data: dict[str, Any]
    reviewer_note: Optional[str] = None


class SearchResultItem(BaseModel):
    document_id: str
    filename: str
    invoice_number: Optional[str] = None
    supplier_name: Optional[str] = None
    customer_name: Optional[str] = None
    total: Optional[float] = None
    currency: Optional[str] = None
    needs_manual_review: bool = False
    score: Optional[float] = None
    snippet: str = ""