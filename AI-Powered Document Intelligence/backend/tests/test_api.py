import time
from pathlib import Path
from fastapi.testclient import TestClient

from app.config import settings
from app.db import Base, engine
from app.main import app


def setup_function():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    Path(settings.upload_dir).mkdir(parents=True, exist_ok=True)


def test_upload_inspect_correct_and_search(tmp_path: Path):
    client = TestClient(app)
    health = client.get("/health")
    assert health.status_code == 200

    sample_csv = tmp_path / "batch1.csv"
    sample_csv.write_text(
        "invoice_number,supplier,total\nINV-900,Apex Medical,1200.00\n",
        encoding="utf-8",
    )

    with sample_csv.open("rb") as f:
        resp = client.post(
            "/api/documents/upload",
            files=[("files", ("batch1.csv", f, "text/csv"))],
        )
    assert resp.status_code == 202
    uploaded = resp.json()
    assert len(uploaded) == 1
    doc_id = uploaded[0]["id"]

    # Wait briefly for background task to finish
    detail = {}
    for _ in range(20):
        detail_resp = client.get(f"/api/documents/{doc_id}")
        assert detail_resp.status_code == 200
        detail = detail_resp.json()
        if detail["status"] in {"completed", "failed"}:
            break
        time.sleep(0.1)

    assert detail["status"] == "completed"
    assert len(detail["processing_history"]) >= 3

    # Manual correction test
    patch_resp = client.patch(
        f"/api/documents/{doc_id}/corrections",
        json={
            "extracted_data": {
                "invoice_number": "INV-900",
                "supplier_name": "Apex Medical",
                "subtotal": 1000.0,
                "tax": 200.0,
                "total": 1200.0,
                "currency": "USD",
            },
            "reviewer_note": "Verified against ledger.",
        },
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["extracted_data"]["total"] == 1200.0

    # Search test
    search_resp = client.get("/api/search", params={"q": "Apex"})
    assert search_resp.status_code == 200
    assert len(search_resp.json()) >= 1