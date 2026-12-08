from __future__ import annotations

import json
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from app.db import DocumentRecord
from app.schemas import SearchResultItem


def _doc_searchable_text(doc: DocumentRecord) -> str:
    ext = doc.get_extracted()
    items_text = " ".join(
        str(i.get("description") or "") for i in (ext.get("line_items") or []) if isinstance(i, dict)
    )
    parts = [
        doc.filename,
        str(ext.get("invoice_number") or ""),
        str(ext.get("supplier_name") or ""),
        str(ext.get("customer_name") or ""),
        str(ext.get("currency") or ""),
        str(ext.get("extraction_notes") or ""),
        items_text,
        doc.raw_text[:6000],
    ]
    return " ".join(p for p in parts if p).strip()


def _build_snippet(doc: DocumentRecord, query: str) -> str:
    ext = doc.get_extracted()
    summary_bits = [
        f"Inv: {ext.get('invoice_number')}" if ext.get("invoice_number") else "",
        f"Supplier: {ext.get('supplier_name')}" if ext.get("supplier_name") else "",
        f"Customer: {ext.get('customer_name')}" if ext.get("customer_name") else "",
        f"Total: {ext.get('total')} {ext.get('currency') or ''}".strip() if ext.get("total") is not None else "",
    ]
    base = " | ".join(b for b in summary_bits if b)
    text_lower = doc.raw_text.lower()
    q_lower = query.lower().strip()
    if q_lower and q_lower in text_lower:
        idx = text_lower.find(q_lower)
        start = max(0, idx - 60)
        end = min(len(doc.raw_text), idx + len(q_lower) + 90)
        excerpt = doc.raw_text[start:end].replace("\n", " ").strip()
        return f"{base} — ...{excerpt}..." if base else f"...{excerpt}..."
    return base or doc.raw_text[:160].replace("\n", " ").strip()


def search_documents(
    docs: list[DocumentRecord],
    query: str = "",
    mode: str = "hybrid",
    supplier: str | None = None,
    invoice_number: str | None = None,
    needs_review: bool | None = None,
    limit: int = 20,
) -> list[SearchResultItem]:
    """Filter documents by metadata/keywords and optionally rank via TF-IDF semantic similarity."""
    filtered: list[DocumentRecord] = []
    for d in docs:
        ext = d.get_extracted()
        if needs_review is not None and d.needs_manual_review != needs_review:
            continue
        if supplier and supplier.lower() not in str(ext.get("supplier_name") or "").lower():
            continue
        if invoice_number and invoice_number.lower() not in str(ext.get("invoice_number") or "").lower():
            continue
        filtered.append(d)

    q = (query or "").strip()
    if not q:
        results: list[SearchResultItem] = []
        for d in filtered[:limit]:
            ext = d.get_extracted()
            results.append(
                SearchResultItem(
                    document_id=d.id,
                    filename=d.filename,
                    invoice_number=ext.get("invoice_number"),
                    supplier_name=ext.get("supplier_name"),
                    customer_name=ext.get("customer_name"),
                    total=ext.get("total"),
                    currency=ext.get("currency"),
                    needs_manual_review=d.needs_manual_review,
                    score=1.0,
                    snippet=_build_snippet(d, ""),
                )
            )
        return results

    q_lower = q.lower()
    corpus = [_doc_searchable_text(d) for d in filtered]

    semantic_scores = np.zeros(len(filtered), dtype=float)
    if mode in {"semantic", "hybrid"} and any(corpus):
        vectorizer = TfidfVectorizer(stop_words="english", ngram_range=(1, 2))
        try:
            matrix = vectorizer.fit_transform(corpus + [q])
            sims = cosine_similarity(matrix[-1], matrix[:-1]).flatten()
            semantic_scores = sims
        except ValueError:
            semantic_scores = np.zeros(len(filtered), dtype=float)

    scored_pairs: list[tuple[float, DocumentRecord]] = []
    for idx, d in enumerate(filtered):
        searchable = corpus[idx].lower()
        keyword_hit = 1.0 if q_lower in searchable else 0.0
        sem = float(semantic_scores[idx]) if idx < len(semantic_scores) else 0.0

        if mode == "keyword":
            if keyword_hit == 0.0 and sem <= 0.0:
                continue
            score = keyword_hit + 0.25 * sem
        elif mode == "semantic":
            score = sem
        else:  # hybrid
            score = 0.6 * keyword_hit + 0.4 * sem
            if score == 0.0:
                continue

        scored_pairs.append((round(score, 4), d))

    scored_pairs.sort(key=lambda pair: pair[0], reverse=True)

    output: list[SearchResultItem] = []
    for score, d in scored_pairs[:limit]:
        ext = d.get_extracted()
        output.append(
            SearchResultItem(
                document_id=d.id,
                filename=d.filename,
                invoice_number=ext.get("invoice_number"),
                supplier_name=ext.get("supplier_name"),
                customer_name=ext.get("customer_name"),
                total=ext.get("total"),
                currency=ext.get("currency"),
                needs_manual_review=d.needs_manual_review,
                score=score,
                snippet=_build_snippet(d, q),
            )
        )
    return output