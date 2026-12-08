CREATE TABLE IF NOT EXISTS documents (
    id VARCHAR(36) PRIMARY KEY,
    filename VARCHAR(255) NOT NULL,
    stored_path VARCHAR(512) NOT NULL,
    file_type VARCHAR(32) NOT NULL,
    file_hash VARCHAR(128) NOT NULL,
    page_or_sheet_count INTEGER NOT NULL DEFAULT 1,
    ocr_used BOOLEAN NOT NULL DEFAULT FALSE,
    status VARCHAR(32) NOT NULL DEFAULT 'queued',
    error_message TEXT,
    needs_manual_review BOOLEAN NOT NULL DEFAULT FALSE,
    raw_text TEXT NOT NULL DEFAULT '',
    extracted_json TEXT NOT NULL DEFAULT '{}',
    validation_json TEXT NOT NULL DEFAULT '{}',
    history_json TEXT NOT NULL DEFAULT '[]',
    created_at TIMESTAMP NOT NULL,
    updated_at TIMESTAMP NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_documents_file_hash ON documents(file_hash);
CREATE INDEX IF NOT EXISTS idx_documents_status ON documents(status);
CREATE INDEX IF NOT EXISTS idx_documents_needs_review ON documents(needs_manual_review);