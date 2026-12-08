from __future__ import annotations

from typing import Iterable
from app.schemas import ExtractedInvoice, ValidationIssue, ValidationReport

TOLERANCE = 0.02


def validate_invoice(
    invoice: ExtractedInvoice,
    existing_invoice_numbers: Iterable[str] = (),
    cross_check_totals: Iterable[float] = (),
) -> ValidationReport:
    issues: list[ValidationIssue] = []

    # 1. Required fields check
    if not invoice.invoice_number:
        issues.append(
            ValidationIssue(
                code="MISSING_INVOICE_NUMBER",
                severity="error",
                field="invoice_number",
                message="Invoice number is missing.",
            )
        )
    if invoice.total is None:
        issues.append(
            ValidationIssue(
                code="MISSING_TOTAL",
                severity="error",
                field="total",
                message="Total amount is missing.",
            )
        )
    if not invoice.supplier_name:
        issues.append(
            ValidationIssue(
                code="MISSING_SUPPLIER",
                severity="warning",
                field="supplier_name",
                message="Supplier name is missing.",
            )
        )

    # 2. Numeric sanity checks
    for field_name, val in [
        ("subtotal", invoice.subtotal),
        ("tax", invoice.tax),
        ("total", invoice.total),
    ]:
        if val is not None and val < 0:
            issues.append(
                ValidationIssue(
                    code="NEGATIVE_AMOUNT",
                    severity="error",
                    field=field_name,
                    message=f"{field_name} cannot be negative ({val}).",
                )
            )

    # 3. Line items validation
    line_sum = 0.0
    has_line_amounts = False
    for idx, item in enumerate(invoice.line_items, start=1):
        if item.quantity is not None and item.quantity < 0:
            issues.append(
                ValidationIssue(
                    code="NEGATIVE_QUANTITY",
                    severity="error",
                    field=f"line_items[{idx}].quantity",
                    message=f"Line item {idx} has negative quantity ({item.quantity}).",
                )
            )
        if (
            item.quantity is not None
            and item.unit_price is not None
            and item.amount is not None
        ):
            expected_amt = round(item.quantity * item.unit_price, 2)
            if abs(expected_amt - item.amount) > TOLERANCE:
                issues.append(
                    ValidationIssue(
                        code="LINE_ITEM_CALC_MISMATCH",
                        severity="warning",
                        field=f"line_items[{idx}].amount",
                        message=(
                            f"Line item {idx}: {item.quantity} x {item.unit_price} = {expected_amt}, "
                            f"but amount is {item.amount}."
                        ),
                    )
                )
        if item.amount is not None:
            line_sum += item.amount
            has_line_amounts = True

    if has_line_amounts and invoice.subtotal is not None:
        if abs(round(line_sum, 2) - invoice.subtotal) > TOLERANCE:
            issues.append(
                ValidationIssue(
                    code="SUBTOTAL_LINE_ITEMS_MISMATCH",
                    severity="warning",
                    field="subtotal",
                    message=(
                        f"Sum of line items ({round(line_sum, 2)}) does not match "
                        f"subtotal ({invoice.subtotal})."
                    ),
                )
            )

    # 4. Subtotal + tax vs total check
    if invoice.subtotal is not None and invoice.total is not None:
        tax_val = invoice.tax if invoice.tax is not None else 0.0
        expected_total = round(invoice.subtotal + tax_val, 2)
        if abs(expected_total - invoice.total) > TOLERANCE:
            issues.append(
                ValidationIssue(
                    code="TOTAL_CALCULATION_MISMATCH",
                    severity="error",
                    field="total",
                    message=(
                        f"Subtotal ({invoice.subtotal}) + tax ({tax_val}) = {expected_total}, "
                        f"which does not match total ({invoice.total})."
                    ),
                )
            )

    # 5. Duplicate invoice number check
    if invoice.invoice_number:
        normalized_new = invoice.invoice_number.strip().lower()
        existing_set = {num.strip().lower() for num in existing_invoice_numbers if num}
        if normalized_new in existing_set:
            issues.append(
                ValidationIssue(
                    code="DUPLICATE_INVOICE_NUMBER",
                    severity="error",
                    field="invoice_number",
                    message=f"Duplicate invoice_number '{invoice.invoice_number}' found in system.",
                )
            )

    # 6. Cross-document / PDF-Excel total consistency check
    if invoice.total is not None:
        for ref_total in cross_check_totals:
            if abs(ref_total - invoice.total) > TOLERANCE:
                issues.append(
                    ValidationIssue(
                        code="CROSS_DOC_TOTAL_MISMATCH",
                        severity="warning",
                        field="total",
                        message=(
                            f"Extracted total ({invoice.total}) differs from reference/spreadsheet "
                            f"amount ({ref_total})."
                        ),
                    )
                )
                break

    # 7. Uncertain fields flagged by extractor
    for field_name in invoice.uncertain_fields:
        issues.append(
            ValidationIssue(
                code="UNCERTAIN_EXTRACTION",
                severity="warning",
                field=field_name,
                message=f"Extractor marked '{field_name}' as uncertain.",
            )
        )

    has_errors = any(i.severity == "error" for i in issues)
    return ValidationReport(
        is_valid=not has_errors,
        needs_manual_review=len(issues) > 0,
        issues=issues,
    )