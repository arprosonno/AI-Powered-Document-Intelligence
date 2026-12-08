from __future__ import annotations

from sqlalchemy.orm import Session

from app.db import DocumentRecord, SessionLocal
from app.extractor import extract_invoice_data
from app.ingestion import IngestionError, ingest_document
from app.schemas import ExtractedInvoice
from app.validator import validate_invoice


def process_document_job(document_id: str, is_reprocess: bool = False) -> None:
    """Run ingestion, extraction, and validation for a document in its own DB session."""
    db: Session = SessionLocal()
    try:
        doc = db.query(DocumentRecord).filter(DocumentRecord.id == document_id).first()
        if not doc:
            return

        doc.status = "processing"
        doc.error_message = None
        doc.append_history(
            "reprocess_started" if is_reprocess else "processing_started",
            f"File: {doc.filename}",
        )
        db.commit()

        # 1. Ingestion (PDF / OCR / Spreadsheet / Corruption checks)
        ingested = ingest_document(doc.stored_path)
        doc.file_type = ingested.file_type
        doc.page_or_sheet_count = ingested.page_or_sheet_count
        doc.ocr_used = ingested.ocr_used
        doc.raw_text = ingested.raw_text
        doc.append_history(
            "ingestion_completed",
            f"Type={ingested.file_type}, pages/sheets={ingested.page_or_sheet_count}, ocr={ingested.ocr_used}",
        )

        # 2. Structured AI Extraction
        extracted: ExtractedInvoice = extract_invoice_data(ingested.raw_text)
        doc.set_extracted(extracted.model_dump())
        doc.append_history(
            "extraction_completed",
            f"Invoice={extracted.invoice_number}, Total={extracted.total} {extracted.currency or ''}".strip(),
        )

        # 3. Gather existing invoice numbers & spreadsheet/reference totals for cross-checks
        other_docs = (
            db.query(DocumentRecord)
            .filter(DocumentRecord.id != doc.id, DocumentRecord.status == "completed")
            .all()
        )
        existing_invoices: list[str] = []
        ref_totals: list[float] = []
        for other in other_docs:
            other_ext = other.get_extracted()
            inv_num = other_ext.get("invoice_number")
            if inv_num:
                existing_invoices.append(str(inv_num))
            # If a spreadsheet was uploaded, its total can cross-check matching invoice numbers
            if other.file_type == "spreadsheet" and inv_num and extracted.invoice_number:
                if str(inv_num).strip().lower() == str(extracted.invoice_number).strip().lower():
                    if other_ext.get("total") is not None:
                        ref_totals.append(float(other_ext["total"]))

        report = validate_invoice(
            extracted,
            existing_invoice_numbers=existing_invoices,
            cross_check_totals=ref_totals,
        )
        doc.set_validation(report.model_dump())
        doc.needs_manual_review = report.needs_manual_review
        doc.status = "completed"
        doc.append_history(
            "validation_completed",
            f"Valid={report.is_valid}, NeedsReview={report.needs_manual_review}, Issues={len(report.issues)}",
        )
        db.commit()

    except IngestionError as exc:
        db.rollback()
        doc = db.query(DocumentRecord).filter(DocumentRecord.id == document_id).first()
        if doc:
            doc.status = "failed"
            doc.error_message = str(exc)
            doc.needs_manual_review = True
            doc.append_history("ingestion_failed", str(exc))
            db.commit()
    except Exception as exc:
        db.rollback()
        doc = db.query(DocumentRecord).filter(DocumentRecord.id == document_id).first()
        if doc:
            doc.status = "failed"
            doc.error_message = f"Unexpected error: {exc}"
            doc.needs_manual_review = True
            doc.append_history("processing_failed", str(exc))
            db.commit()
    finally:
        db.close()