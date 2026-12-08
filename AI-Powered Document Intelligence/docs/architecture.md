# System Architecture

```text
[Client / Web UI (HTML + React)]
        |
        |  HTTP (Upload, List, Detail, Corrections, Reprocess, Search)
        v
[FastAPI REST API (/api/*)]
        |
        |  Enqueues background task
        v
[Background Worker (worker.py)]
   ├── 1. Ingestion (ingestion.py): PDF text + PyMuPDF/Tesseract OCR + OpenCV + Pandas/OpenPyXL/CSV
   ├── 2. Extraction (extractor.py): LLM structured JSON (Gemini/OpenAI) + rule fallback (null on missing)
   └── 3. Validation (validator.py): Required fields, negatives, line-item/subtotal/total math, duplicates, cross-checks
        |
        v
[Database & Search (db.py + search.py)]
   ├── Relational storage: metadata, raw_text, extracted_json, validation_json, history_json
   └── Search: metadata/keyword filtering + TF-IDF cosine semantic/hybrid ranking