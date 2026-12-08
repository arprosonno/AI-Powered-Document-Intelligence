from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any, Generator

from sqlalchemy import Boolean, DateTime, Integer, String, Text, create_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

from app.config import settings

connect_args = {"check_same_thread": False} if settings.database_url.startswith("sqlite") else {}
engine = create_engine(settings.database_url, connect_args=connect_args)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
    pass


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class DocumentRecord(Base):
    __tablename__ = "documents"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    stored_path: Mapped[str] = mapped_column(String(512), nullable=False)
    file_type: Mapped[str] = mapped_column(String(32), nullable=False)
    file_hash: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    page_or_sheet_count: Mapped[int] = mapped_column(Integer, default=1)
    ocr_used: Mapped[bool] = mapped_column(Boolean, default=False)

    status: Mapped[str] = mapped_column(String(32), default="queued", index=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    needs_manual_review: Mapped[bool] = mapped_column(Boolean, default=False, index=True)

    raw_text: Mapped[str] = mapped_column(Text, default="")
    extracted_json: Mapped[str] = mapped_column(Text, default="{}")
    validation_json: Mapped[str] = mapped_column(Text, default="{}")
    history_json: Mapped[str] = mapped_column(Text, default="[]")

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)

    def get_extracted(self) -> dict[str, Any]:
        try:
            return json.loads(self.extracted_json or "{}")
        except json.JSONDecodeError:
            return {}

    def set_extracted(self, data: dict[str, Any]) -> None:
        self.extracted_json = json.dumps(data, default=str)

    def get_validation(self) -> dict[str, Any]:
        try:
            return json.loads(self.validation_json or "{}")
        except json.JSONDecodeError:
            return {}

    def set_validation(self, data: dict[str, Any]) -> None:
        self.validation_json = json.dumps(data, default=str)

    def get_history(self) -> list[dict[str, Any]]:
        try:
            return json.loads(self.history_json or "[]")
        except json.JSONDecodeError:
            return []

    def append_history(self, event: str, detail: str = "") -> None:
        history = self.get_history()
        history.append(
            {
                "timestamp": utc_now().isoformat(),
                "event": event,
                "detail": detail,
            }
        )
        self.history_json = json.dumps(history, default=str)


def init_db() -> None:
    Base.metadata.create_all(bind=engine)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()