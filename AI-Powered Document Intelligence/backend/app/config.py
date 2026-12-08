from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "DocIntelligence"
    env: str = "development"
    database_url: str = f"sqlite:///{(BACKEND_DIR / 'doc_intelligence.db').as_posix()}"
    upload_dir: str = str((BACKEND_DIR / "uploads").as_posix())
    tesseract_cmd: str = r"C:\Program Files\Tesseract-OCR\tesseract.exe"
    llm_provider: str = "gemini"
    gemini_model: str = "gemini-3.5-flash-lite"
    gemini_api_key: str = ""
    openai_api_key: str = ""


settings = Settings()
Path(settings.upload_dir).mkdir(parents=True, exist_ok=True)