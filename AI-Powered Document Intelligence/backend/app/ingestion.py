from __future__ import annotations

import csv
import io
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import cv2
import fitz  # PyMuPDF
import numpy as np
import pandas as pd
import pytesseract
from PIL import Image, ImageOps
from pypdf import PdfReader

from app.config import settings

if Path(settings.tesseract_cmd).exists():
    pytesseract.pytesseract.tesseract_cmd = settings.tesseract_cmd

SUPPORTED_EXTENSIONS = {
    ".pdf",
    ".jpg",
    ".jpeg",
    ".png",
    ".tif",
    ".tiff",
    ".xlsx",
    ".xls",
    ".csv",
}


class IngestionError(Exception):
    """Raised when a file is unsupported, empty, or corrupted."""


@dataclass
class IngestionResult:
    file_type: str
    page_or_sheet_count: int
    raw_text: str
    ocr_used: bool = False
    tables_preview: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)


def _preprocess_for_ocr(pil_image: Image.Image) -> np.ndarray:
    """Improve contrast/legibility on scanned invoices or poor-quality photos."""
    rgb = ImageOps.exif_transpose(pil_image).convert("RGB")
    gray = cv2.cvtColor(np.array(rgb), cv2.COLOR_RGB2GRAY)

    # Upscale small images slightly to help Tesseract read small numbers
    h, w = gray.shape
    if max(h, w) < 1200:
        scale = 1200 / max(h, w)
        gray = cv2.resize(gray, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_CUBIC)

    denoised = cv2.bilateralFilter(gray, d=7, sigmaColor=50, sigmaSpace=50)
    thresh = cv2.adaptiveThreshold(
        denoised,
        255,
        cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
        cv2.THRESH_BINARY,
        31,
        11,
    )
    return thresh


def _run_ocr(pil_image: Image.Image) -> str:
    processed = _preprocess_for_ocr(pil_image)
    try:
        return pytesseract.image_to_string(processed, config="--psm 6").strip()
    except pytesseract.TesseractNotFoundError as exc:
        raise IngestionError(
            "Tesseract OCR binary not found. Install Tesseract-OCR or set TESSERACT_CMD in .env."
        ) from exc


def _extract_pdf(path: Path) -> IngestionResult:
    warnings: list[str] = []
    ocr_used = False

    # First verify structure with pypdf
    try:
        reader = PdfReader(str(path))
        if reader.is_encrypted:
            try:
                reader.decrypt("")
            except Exception as exc:
                raise IngestionError("PDF is encrypted/password-protected and cannot be read.") from exc
        num_pages = len(reader.pages)
        if num_pages == 0:
            raise IngestionError("PDF contains 0 pages.")
    except IngestionError:
        raise
    except Exception as exc:
        raise IngestionError(f"Corrupted or invalid PDF file: {exc}") from exc

    # Open with PyMuPDF for reliable text & page rendering
    try:
        doc = fitz.open(str(path))
    except Exception as exc:
        raise IngestionError(f"Unable to open PDF with renderer: {exc}") from exc

    pages_text: list[str] = []
    with doc:
        for idx, page in enumerate(doc, start=1):
            digital_text = (page.get_text("text") or "").strip()
            if len(digital_text) >= 25:
                pages_text.append(f"--- Page {idx} (Digital) ---\n{digital_text}")
            else:
                # Fallback to OCR for scanned or image-heavy PDF pages
                ocr_used = True
                pix = page.get_pixmap(dpi=200)
                img = Image.open(io.BytesIO(pix.tobytes("png")))
                ocr_text = _run_ocr(img)
                if not ocr_text:
                    warnings.append(f"Page {idx} yielded very little or no readable text.")
                pages_text.append(f"--- Page {idx} (OCR) ---\n{ocr_text}")

    combined = "\n\n".join(pages_text).strip()
    if not combined:
        raise IngestionError("No readable text could be extracted from PDF.")

    return IngestionResult(
        file_type="pdf",
        page_or_sheet_count=num_pages,
        raw_text=combined,
        ocr_used=ocr_used,
        warnings=warnings,
    )


def _extract_image(path: Path) -> IngestionResult:
    warnings: list[str] = []
    try:
        with Image.open(path) as img:
            img.verify()
        with Image.open(path) as img:
            w, h = img.size
            if w < 150 or h < 150:
                warnings.append(f"Low image resolution ({w}x{h}); OCR accuracy may be reduced.")
            text = _run_ocr(img)
    except IngestionError:
        raise
    except Exception as exc:
        raise IngestionError(f"Corrupted or unreadable image file: {exc}") from exc

    if not text:
        warnings.append("OCR produced empty text for image.")

    return IngestionResult(
        file_type="image",
        page_or_sheet_count=1,
        raw_text=text,
        ocr_used=True,
        warnings=warnings,
    )


def _extract_spreadsheet(path: Path, ext: str) -> IngestionResult:
    warnings: list[str] = []
    sheets_data: dict[str, pd.DataFrame] = {}

    try:
        if ext == ".csv":
            raw_bytes = path.read_bytes()
            # Detect delimiter on first few KB
            sample = raw_bytes[:4096].decode("utf-8-sig", errors="replace")
            try:
                dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
                sep = dialect.delimiter
            except csv.Error:
                sep = ","
            df = pd.read_csv(io.BytesIO(raw_bytes), sep=sep)
            sheets_data["Sheet1"] = df
        elif ext == ".xlsx":
            excel_file = pd.ExcelFile(path, engine="openpyxl")
            for name in excel_file.sheet_names:
                sheets_data[name] = excel_file.parse(name)
        elif ext == ".xls":
            excel_file = pd.ExcelFile(path, engine="xlrd")
            for name in excel_file.sheet_names:
                sheets_data[name] = excel_file.parse(name)
    except Exception as exc:
        raise IngestionError(f"Corrupted or unparseable spreadsheet ({ext}): {exc}") from exc

    if not sheets_data:
        raise IngestionError("Spreadsheet contains no sheets.")

    text_blocks: list[str] = []
    tables_preview: dict[str, list[dict[str, Any]]] = {}
    non_empty_sheets = 0

    for sheet_name, df in sheets_data.items():
        cleaned = df.dropna(how="all").dropna(axis=1, how="all")
        if cleaned.empty:
            warnings.append(f"Sheet '{sheet_name}' is empty.")
            continue
        non_empty_sheets += 1
        tables_preview[sheet_name] = cleaned.head(25).fillna("").to_dict(orient="records")
        text_blocks.append(f"--- Sheet: {sheet_name} ---\n{cleaned.to_string(index=False)}")

    if non_empty_sheets == 0:
        raise IngestionError("All sheets in spreadsheet are empty.")

    return IngestionResult(
        file_type="spreadsheet",
        page_or_sheet_count=len(sheets_data),
        raw_text="\n\n".join(text_blocks),
        ocr_used=False,
        tables_preview=tables_preview,
        warnings=warnings,
    )


def ingest_document(file_path: str | Path) -> IngestionResult:
    """Validate and extract content from PDF, image, or spreadsheet files."""
    path = Path(file_path)
    if not path.exists() or not path.is_file():
        raise IngestionError(f"File not found: {path}")

    if path.stat().st_size == 0:
        raise IngestionError("Uploaded file is empty (0 bytes).")

    ext = path.suffix.lower()
    if ext not in SUPPORTED_EXTENSIONS:
        raise IngestionError(f"Unsupported file extension '{ext}'.")

    if ext == ".pdf":
        return _extract_pdf(path)
    if ext in {".jpg", ".jpeg", ".png", ".tif", ".tiff"}:
        return _extract_image(path)
    return _extract_spreadsheet(path, ext)