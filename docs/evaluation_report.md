# Evaluation Report

## Benchmark Setup
- **Command:** `set PYTHONPATH=backend && python backend\eval\run_eval.py`
- **Model / Mode:** Live Gemini structured extraction (`gemini-3.5-flash-lite`, `temperature=0.0`) with deterministic rule-based fallback
- **Dataset:** `backend\eval\ground_truth.json` and generated samples in `backend\eval\samples\` (valid structured invoice CSV, math-mismatch invoice CSV, and corrupted PDF).

## Measured Results (Live Gemini Mode)
- **Total Documents Evaluated:** 3
- **Succeeded:** 2 (66.7%)
- **Failed:** 1 (33.3%) — corrupted PDF safely rejected with `IngestionError` and flagged for manual review
- **Field Extraction Accuracy:** 83.3% (5/6 expected fields matched)
- **Average Processing Time:** 1.1562s per document locally

## Notes on Validation & Reliability
- Missing, ambiguous, or conflicting values are never guessed; `null` is preserved and discrepancies (such as `subtotal + tax != total` or duplicate invoice numbers) are flagged in `validation_report` for manual review.
- Corrupted, empty, or unsupported files fail safely with explicit error messages without crashing the API or worker pipeline.