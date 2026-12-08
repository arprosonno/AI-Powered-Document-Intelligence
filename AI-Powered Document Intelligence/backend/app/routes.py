from __future__ import annotations

import hashlib
import shutil
import uuid
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, Query, UploadFile
from sqlalchemy.orm import Session

from app.config import settings
from app.db import DocumentRecord, get_db
from app.ingestion import SUPPORTED_EXTENSIONS
from app.schemas import (
    DocumentDetail,
    DocumentSummary,
    ExtractedInvoice,
    ManualCorrectionRequest,
    SearchResultItem,
)
from app.search import search_documents
from app.validator import validate_invoice
from app.worker import process_document_job

router = APIRouter(prefix="/api", tags=["documents"])


def _to_summary(doc: DocumentRecord) -> DocumentSummary:
    ext = doc.get_extracted()
    return DocumentSummary(
        id=doc.id,
        filename=doc.filename,
        file_type=doc.file_type,
        status=doc.status,
        ocr_used=doc.ocr_used,
        page_or_sheet_count=doc.page_or_sheet_count,
        invoice_number=ext.get("invoice_number"),
        supplier_name=ext.get("supplier_name"),
        customer_name=ext.get("customer_name"),
        invoice_date=ext.get("invoice_date"),
        total=ext.get("total"),
        currency=ext.get("currency"),
        needs_manual_review=doc.needs_manual_review,
        created_at=doc.created_at,
    )


@router.post("/documents/upload", response_model=list[DocumentSummary], status_code=202)
async def upload_documents(
    background_tasks: BackgroundTasks,
    files: list[UploadFile] = File(...),
    db: Session = Depends(get_db),
) -> list[DocumentSummary]:
    if not files:
        raise HTTPException(status_code=400, detail="At least one file must be uploaded.")

    upload_root = Path(settings.upload_dir)
    upload_root.mkdir(parents=True, exist_ok=True)
    created_docs: list[DocumentRecord] = []

    for upload in files:
        safe_name = Path(upload.filename or "unnamed_file").name
        ext = Path(safe_name).suffix.lower()
        doc_id = str(uuid.uuid4())
        stored_name = f"{doc_id}{ext}" if ext in SUPPORTED_EXTENSIONS else f"{doc_id}.bin"
        stored_path = upload_root / stored_name

        content = await upload.read()
        with stored_path.open("wb") as out_file:
            out_file.write(content)

        file_hash = hashlib.sha256(content).hexdigest()
        doc = DocumentRecord(
            id=doc_id,
            filename=safe_name,
            stored_path=str(stored_path),
            file_type=ext.lstrip(".") or "unknown",
            file_hash=file_hash,
            status="queued",
        )
        doc.append_history("uploaded", f"Size={len(content)} bytes, SHA256={file_hash[:12]}...")
        db.add(doc)
        created_docs.append(doc)

    db.commit()

    for doc in created_docs:
        db.refresh(doc)
        background_tasks.add_task(process_document_job, doc.id, False)

    return [_to_summary(d) for d in created_docs]


@router.get("/documents", response_model=list[DocumentSummary])
def list_documents(
    status: Optional[str] = Query(default=None),
    needs_review: Optional[bool] = Query(default=None),
    db: Session = Depends(get_db),
) -> list[DocumentSummary]:
    q = db.query(DocumentRecord)
    if status:
        q = q.filter(DocumentRecord.status == status)
    if needs_review is not None:
        q = q.filter(DocumentRecord.needs_manual_review == needs_review)
    docs = q.order_by(DocumentRecord.created_at.desc()).all()
    return [_to_summary(d) for d in docs]


@router.get("/documents/{document_id}", response_model=DocumentDetail)
def get_document(document_id: str, db: Session = Depends(get_db)) -> DocumentDetail:
    doc = db.query(DocumentRecord).filter(DocumentRecord.id == document_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")

    summary = _to_summary(doc)
    return DocumentDetail(
        **summary.model_dump(),
        file_hash=doc.file_hash,
        raw_text=doc.raw_text,
        extracted_data=doc.get_extracted(),
        validation_report=doc.get_validation(),
        processing_history=doc.get_history(),
        error_message=doc.error_message,
        updated_at=doc.updated_at,
    )


@router.patch("/documents/{document_id}/corrections", response_model=DocumentDetail)
def apply_manual_corrections(
    document_id: str,
    payload: ManualCorrectionRequest,
    db: Session = Depends(get_db),
) -> DocumentDetail:
    doc = db.query(DocumentRecord).filter(DocumentRecord.id == document_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")

    merged = {**doc.get_extracted(), **payload.extracted_data}
    validated_invoice = ExtractedInvoice.model_validate(merged)
    doc.set_extracted(validated_invoice.model_dump())

    other_docs = (
        db.query(DocumentRecord)
        .filter(DocumentRecord.id != doc.id, DocumentRecord.status == "completed")
        .all()
    )
    existing_invoices = [
        str(o.get_extracted().get("invoice_number"))
        for o in other_docs
        if o.get_extracted().get("invoice_number")
    ]
    report = validate_invoice(validated_invoice, existing_invoice_numbers=existing_invoices)
    doc.set_validation(report.model_dump())
    doc.needs_manual_review = report.needs_manual_review
    if doc.status == "failed":
        doc.status = "completed"
        doc.error_message = None

    note = payload.reviewer_note or "Manual correction applied."
    doc.append_history("manual_correction", f"{note} | Remaining issues={len(report.issues)}")
    db.commit()
    db.refresh(doc)

    return get_document(document_id, db)


@router.post("/documents/{document_id}/reprocess", response_model=DocumentSummary, status_code=202)
def reprocess_document(
    document_id: str,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
) -> DocumentSummary:
    doc = db.query(DocumentRecord).filter(DocumentRecord.id == document_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")

    if not Path(doc.stored_path).exists():
        raise HTTPException(status_code=400, detail="Stored file no longer exists on disk.")

    doc.status = "queued"
    doc.error_message = None
    doc.append_history("reprocess_queued", "Queued for reprocessing.")
    db.commit()
    db.refresh(doc)

    background_tasks.add_task(process_document_job, doc.id, True)
    return _to_summary(doc)


@router.get("/search", response_model=list[SearchResultItem])
def search(
    q: str = Query(default=""),
    mode: str = Query(default="hybrid", pattern="^(keyword|semantic|hybrid)$"),
    supplier: Optional[str] = Query(default=None),
    invoice_number: Optional[str] = Query(default=None),
    needs_review: Optional[bool] = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
) -> list[SearchResultItem]:
    docs = db.query(DocumentRecord).order_by(DocumentRecord.created_at.desc()).all()
    return search_documents(
        docs=docs,
        query=q,
        mode=mode,
        supplier=supplier,
        invoice_number=invoice_number,
        needs_review=needs_review,
        limit=limit,
    )