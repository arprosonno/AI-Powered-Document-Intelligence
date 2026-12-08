from __future__ import annotations

import json
import time
from pathlib import Path

from app.db import Base, DocumentRecord, SessionLocal, engine
from app.worker import process_document_job

EVAL_DIR = Path(__file__).resolve().parent
SAMPLES_DIR = EVAL_DIR / "samples"
GT_PATH = EVAL_DIR / "ground_truth.json"


def _create_sample_files() -> None:
    SAMPLES_DIR.mkdir(parents=True, exist_ok=True)
    (SAMPLES_DIR / "eval_inv_1001.csv").write_text(
        "invoice_number,supplier_name,customer_name,subtotal,tax,total,currency\n"
        "INV-1001,MedSupply BD,Care Guide,500.0,75.0,575.0,USD\n",
        encoding="utf-8",
    )
    (SAMPLES_DIR / "eval_inv_1002_bad_math.csv").write_text(
        "invoice_number,supplier_name,customer_name,subtotal,tax,total,currency\n"
        "INV-1002,CareOps Co,Care Guide,200.0,20.0,999.0,USD\n",
        encoding="utf-8",
    )
    (SAMPLES_DIR / "eval_corrupt_sample.pdf").write_bytes(b"%PDF-1.4\ncorrupted-stream-bytes")


def main() -> None:
    _create_sample_files()
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)

    ground_truth = json.loads(GT_PATH.read_text(encoding="utf-8"))
    db = SessionLocal()

    latencies: list[float] = []
    succeeded = 0
    failed = 0
    field_checks_total = 0
    field_checks_correct = 0

    try:
        for item in ground_truth:
            fname = item["filename"]
            fpath = SAMPLES_DIR / fname
            doc = DocumentRecord(
                filename=fname,
                stored_path=str(fpath),
                file_type=fpath.suffix.lstrip("."),
                file_hash="eval-hash",
                status="queued",
            )
            db.add(doc)
            db.commit()
            db.refresh(doc)

            t0 = time.perf_counter()
            process_document_job(doc.id, is_reprocess=False)
            elapsed = time.perf_counter() - t0
            latencies.append(elapsed)

            db.expire_all()
            updated = db.query(DocumentRecord).filter(DocumentRecord.id == doc.id).first()
            assert updated is not None

            if updated.status == "completed":
                succeeded += 1
            else:
                failed += 1

            ext = updated.get_extracted()
            for k, expected_val in (item.get("expected") or {}).items():
                field_checks_total += 1
                if str(ext.get(k)) == str(expected_val):
                    field_checks_correct += 1
    finally:
        db.close()

    total_docs = len(ground_truth)
    accuracy = (field_checks_correct / field_checks_total * 100.0) if field_checks_total else 0.0
    success_rate = (succeeded / total_docs * 100.0) if total_docs else 0.0
    failure_rate = (failed / total_docs * 100.0) if total_docs else 0.0
    avg_time = sum(latencies) / len(latencies) if latencies else 0.0

    print("=== EVALUATION REPORT ===")
    print(f"Total Documents:    {total_docs}")
    print(f"Succeeded:          {succeeded} ({success_rate:.1f}%)")
    print(f"Failed:             {failed} ({failure_rate:.1f}%)")
    print(f"Extraction Acc.:    {accuracy:.1f}% ({field_checks_correct}/{field_checks_total} fields)")
    print(f"Avg Processing Time:{avg_time:.4f}s")


if __name__ == "__main__":
    main()