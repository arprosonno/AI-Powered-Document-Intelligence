from app.schemas import ExtractedInvoice, LineItem
from app.validator import validate_invoice


def test_valid_invoice_passes_without_issues():
    inv = ExtractedInvoice(
        invoice_number="INV-500",
        invoice_date="2026-12-01",
        supplier_name="Northwind Supply",
        customer_name="Care Guide Ops",
        subtotal=200.0,
        tax=30.0,
        total=230.0,
        currency="USD",
        line_items=[
            LineItem(description="Paper A4", quantity=10, unit_price=20.0, amount=200.0)
        ],
    )
    report = validate_invoice(inv)
    assert report.is_valid is True
    assert report.needs_manual_review is False
    assert report.issues == []


def test_duplicate_and_math_mismatch_flagged():
    inv = ExtractedInvoice(
        invoice_number="INV-500",
        supplier_name="Northwind Supply",
        subtotal=200.0,
        tax=30.0,
        total=999.0,
        line_items=[
            LineItem(description="Paper A4", quantity=10, unit_price=20.0, amount=150.0)
        ],
    )
    report = validate_invoice(inv, existing_invoice_numbers=["INV-500"], cross_check_totals=[230.0])
    codes = {i.code for i in report.issues}
    assert report.is_valid is False
    assert report.needs_manual_review is True
    assert "TOTAL_CALCULATION_MISMATCH" in codes
    assert "SUBTOTAL_LINE_ITEMS_MISMATCH" in codes
    assert "DUPLICATE_INVOICE_NUMBER" in codes
    assert "CROSS_DOC_TOTAL_MISMATCH" in codes