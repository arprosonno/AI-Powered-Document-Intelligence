from pathlib import Path
import pytest

from app.ingestion import IngestionError, ingest_document


def test_ingest_csv_success(tmp_path: Path):
    csv_file = tmp_path / "invoices.csv"
    csv_file.write_text(
        "invoice_number,supplier,total\nINV-001,Alpha Corp,250.00\nINV-002,Beta Ltd,500.00\n",
        encoding="utf-8",
    )
    res = ingest_document(csv_file)
    assert res.file_type == "spreadsheet"
    assert res.page_or_sheet_count == 1
    assert "INV-001" in res.raw_text
    assert len(res.tables_preview["Sheet1"]) == 2


def test_ingest_corrupted_pdf_raises(tmp_path: Path):
    bad_pdf = tmp_path / "corrupt.pdf"
    bad_pdf.write_bytes(b"%PDF-1.4\nthis is broken binary content")
    with pytest.raises(IngestionError):
        ingest_document(bad_pdf)


def test_ingest_empty_file_raises(tmp_path: Path):
    empty_file = tmp_path / "empty.csv"
    empty_file.write_bytes(b"")
    with pytest.raises(IngestionError):
        ingest_document(empty_file)


def test_ingest_unsupported_extension_raises(tmp_path: Path):
    txt_file = tmp_path / "notes.txt"
    txt_file.write_text("hello", encoding="utf-8")
    with pytest.raises(IngestionError):
        ingest_document(txt_file)