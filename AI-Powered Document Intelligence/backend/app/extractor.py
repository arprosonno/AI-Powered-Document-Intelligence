from __future__ import annotations

import json
import re
from typing import Any

from app.config import settings
from app.schemas import ExtractedInvoice

SYSTEM_PROMPT = """You are a precise financial document information extractor.
Extract the following fields from the provided document text:
- invoice_number (string or null)
- invoice_date (string or null, ISO YYYY-MM-DD if clear, otherwise original date string)
- supplier_name (string or null)
- customer_name (string or null)
- subtotal (number or null)
- tax (number or null)
- total (number or null)
- currency (string or null, e.g., USD, BDT, EUR, GBP)
- line_items (array of objects with description, quantity, unit_price, amount)
- uncertain_fields (array of field names that were blurry, ambiguous, or guessed)
- extraction_notes (short string or null)

CRITICAL RULES:
1. Never invent, estimate, or hallucinate missing values. If a value is not clearly present, use null.
2. Numeric values (subtotal, tax, total, quantity, unit_price, amount) must be plain numbers without currency symbols or commas.
3. If a field is unclear or borderline legible, put its name in uncertain_fields.
4. Return ONLY valid JSON matching the schema."""


def _clean_json_text(raw: str) -> str:
    text = raw.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    return text.strip()


def _extract_with_gemini(document_text: str) -> dict[str, Any]:
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=settings.gemini_api_key)
    response = client.models.generate_content(
        model=settings.gemini_model,
        contents=f"{SYSTEM_PROMPT}\n\nDOCUMENT TEXT:\n{document_text[:24000]}",
        config=types.GenerateContentConfig(
            temperature=0.0,
            response_mime_type="application/json",
        ),
    )
    return json.loads(_clean_json_text(response.text or "{}"))


def _extract_with_openai(document_text: str) -> dict[str, Any]:
    from openai import OpenAI

    client = OpenAI(api_key=settings.openai_api_key)
    response = client.chat.completions.create(
        model="gpt-4o-mini",
        temperature=0,
        response_format={"type": "json_object"},
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": f"DOCUMENT TEXT:\n{document_text[:24000]}"},
        ],
    )
    content = response.choices[0].message.content or "{}"
    return json.loads(_clean_json_text(content))


def _fallback_regex_extract(document_text: str) -> dict[str, Any]:
    """Deterministic fallback when no LLM API key is configured."""
    inv_match = re.search(
        r"\b(INV[-_ ]?\d+[A-Z0-9\-]*)\b|(?:invoice\s*(?:no\.?|number|#)?\s*[:\-]?\s*)([A-Z0-9\-/]+)",
        document_text,
        re.I,
    )
    invoice_number = None
    if inv_match:
        invoice_number = (inv_match.group(1) or inv_match.group(2) or "").strip() or None

    date_match = re.search(
        r"(?:invoice\s*date|date)\s*[:\-]?\s*(\d{4}-\d{2}-\d{2}|\d{1,2}[/-]\d{1,2}[/-]\d{2,4})",
        document_text,
        re.I,
    )
    curr_match = re.search(r"\b(USD|EUR|GBP|BDT|CAD|AUD)\b|(\$|€|£|৳)", document_text)
    currency = None
    if curr_match:
        symbol_map = {"$": "USD", "€": "EUR", "£": "GBP", "৳": "BDT"}
        token = curr_match.group(1) or curr_match.group(2)
        currency = symbol_map.get(token, token.upper())

    def _num(pattern: str) -> float | None:
        m = re.search(pattern, document_text, re.I | re.M)
        if not m:
            return None
        try:
            return float(m.group(1).replace(",", ""))
        except ValueError:
            return None

    subtotal = _num(r"(?:subtotal|sub-total)\s*[:\-]?\s*\$?\s*([\d,]+\.\d+|[\d,]+)")
    tax = _num(r"(?:tax|vat|gst)\s*[:\-]?\s*\$?\s*([\d,]+\.\d+|[\d,]+)")
    total = _num(
        r"(?:total\s*due|grand\s*total|total\s*amount|^total)\s*[:\-]?\s*\$?\s*([\d,]+\.\d+|[\d,]+)"
    )

    supplier_name = None
    sup_match = re.search(
        r"(?:supplier(?:_name)?|vendor)\s*[:\-]?\s*([A-Za-z0-9 &.,'-]+)",
        document_text,
        re.I,
    )
    if sup_match:
        supplier_name = sup_match.group(1).strip()

    lines = [
        ln.strip()
        for ln in document_text.splitlines()
        if ln.strip() and not ln.strip().startswith("---")
    ]
    for ln in lines:
        if invoice_number and invoice_number.lower() in ln.lower():
            parts = [p.strip() for p in re.split(r"\s{2,}|,", ln) if p.strip()]
            nums: list[float] = []
            words: list[str] = []
            for p in parts:
                cleaned_num = re.sub(r"[^\d.\-]", "", p)
                if cleaned_num and re.fullmatch(r"-?\d+(?:\.\d+)?", cleaned_num):
                    nums.append(float(cleaned_num))
                elif p.upper() != invoice_number.upper() and not re.fullmatch(r"[A-Z]{3}", p.upper()):
                    words.append(p)
            if not supplier_name and words:
                supplier_name = words[0]
            if total is None and nums:
                total = nums[-1]
            if subtotal is None and len(nums) >= 3:
                subtotal = nums[-3]
            if tax is None and len(nums) >= 2 and total is not None and subtotal is not None:
                tax = nums[-2]
            break

    return {
        "invoice_number": invoice_number,
        "invoice_date": date_match.group(1).strip() if date_match else None,
        "supplier_name": supplier_name,
        "customer_name": None,
        "subtotal": subtotal,
        "tax": tax,
        "total": total,
        "currency": currency,
        "line_items": [],
        "uncertain_fields": [
            f
            for f, v in [
                ("supplier_name", supplier_name),
                ("customer_name", None),
                ("total", total),
            ]
            if v is None
        ],
        "extraction_notes": "Extracted using rule-based fallback.",
    }


def extract_invoice_data(document_text: str) -> ExtractedInvoice:
    """Extract structured invoice fields without inventing missing values."""
    if not document_text.strip():
        return ExtractedInvoice(
            uncertain_fields=["all"],
            extraction_notes="Empty document text; no fields extracted.",
        )

    provider = settings.llm_provider.lower().strip()
    raw_data: dict[str, Any] | None = None

    try:
        if provider == "openai" and settings.openai_api_key:
            raw_data = _extract_with_openai(document_text)
        elif provider == "gemini" and settings.gemini_api_key:
            raw_data = _extract_with_gemini(document_text)
        elif settings.gemini_api_key:
            raw_data = _extract_with_gemini(document_text)
        elif settings.openai_api_key:
            raw_data = _extract_with_openai(document_text)
    except Exception as exc:
        raw_data = _fallback_regex_extract(document_text)
        raw_data["extraction_notes"] = f"LLM call failed ({exc}); fell back to rule extraction."

    if raw_data is None:
        raw_data = _fallback_regex_extract(document_text)

    clean_items: list[dict[str, Any]] = []
    for item in raw_data.get("line_items") or []:
        if isinstance(item, dict):
            clean_items.append(
                {
                    "description": item.get("description"),
                    "quantity": _to_float_or_none(item.get("quantity")),
                    "unit_price": _to_float_or_none(item.get("unit_price")),
                    "amount": _to_float_or_none(item.get("amount")),
                }
            )

    payload = {
        "invoice_number": raw_data.get("invoice_number"),
        "invoice_date": raw_data.get("invoice_date"),
        "supplier_name": raw_data.get("supplier_name"),
        "customer_name": raw_data.get("customer_name"),
        "subtotal": _to_float_or_none(raw_data.get("subtotal")),
        "tax": _to_float_or_none(raw_data.get("tax")),
        "total": _to_float_or_none(raw_data.get("total")),
        "currency": raw_data.get("currency"),
        "line_items": clean_items,
        "uncertain_fields": raw_data.get("uncertain_fields") or [],
        "extraction_notes": raw_data.get("extraction_notes"),
    }
    return ExtractedInvoice.model_validate(payload)


def _to_float_or_none(val: Any) -> float | None:
    if val is None or val == "":
        return None
    if isinstance(val, (int, float)):
        return float(val)
    cleaned = re.sub(r"[^\d.\-]", "", str(val))
    if not cleaned:
        return None
    try:
        return float(cleaned)
    except ValueError:
        return None