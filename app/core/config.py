"""Application configuration management using Pydantic Settings."""

from functools import lru_cache
from pathlib import Path
from typing import Literal
from urllib.parse import quote_plus

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


DEFAULT_ALLOWED_EVIDENCE_FORMATS: dict[str, dict[str, list[str]]] = {
    "IMAGE": {
        "jpg": ["image/jpeg"],
        "jpeg": ["image/jpeg"],
        "png": ["image/png"],
        "tiff": ["image/tiff"],
        "tif": ["image/tiff"],
        "bmp": ["image/bmp", "image/x-ms-bmp"],
        "webp": ["image/webp"],
    },
    "VIDEO": {
        "mp4": ["video/mp4", "application/mp4", "video/x-m4v"],
        "mov": ["video/quicktime"],
        "avi": ["video/x-msvideo", "video/avi", "video/msvideo"],
        "mkv": ["video/x-matroska", "application/x-matroska"],
        "webm": ["video/webm"],
    },
    "AUDIO": {
        "wav": ["audio/wav", "audio/x-wav", "audio/wave", "audio/vnd.wave"],
        "mp3": ["audio/mpeg", "audio/mp3"],
        "flac": ["audio/flac", "audio/x-flac"],
        "m4a": ["audio/mp4", "audio/x-m4a", "audio/m4a", "video/mp4"],
        "aac": ["audio/aac", "audio/x-aac", "audio/aacp", "audio/x-hx-aac-adts"],
        "ogg": ["audio/ogg", "application/ogg", "audio/vorbis", "audio/opus"],
    },
    "DOCUMENT": {
        "pdf": ["application/pdf"],
        "doc": ["application/msword", "application/CDFV2", "application/x-ole-storage"],
        "docx": [
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            "application/zip",
        ],
        "txt": ["text/plain"],
    },
}


class Settings(BaseSettings):
    """Centralized runtime settings loaded from environment variables and .env."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Application metadata
    APP_NAME: str = "Intelligent Digital Forensics System"
    APP_VERSION: str = "0.1.0"
    APP_DESCRIPTION: str = (
        "Backend API for forensically sound digital evidence preservation, "
        "integrity verification, metadata analysis, and AI-assisted examination."
    )
    ENVIRONMENT: Literal["development", "testing", "production"] = "development"
    DEBUG: bool = False
    LOG_LEVEL: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"

    # API & Swagger / OpenAPI configuration
    API_V1_PREFIX: str = "/api/v1"
    DOCS_ENABLED: bool = True
    CORS_ORIGINS: list[str] = Field(
        default_factory=lambda: ["http://localhost:3000", "http://localhost:8000"]
    )

    # PostgreSQL database configuration
    POSTGRES_HOST: str = "localhost"
    POSTGRES_PORT: int = Field(default=5432, ge=1, le=65535)
    POSTGRES_USER: str = "forensics_user"
    POSTGRES_PASSWORD: str = "change_me_in_production"
    POSTGRES_DB: str = "forensics_db"
    DATABASE_URL: str | None = None

    # SQLAlchemy pool & connection configuration
    DB_POOL_SIZE: int = Field(default=5, ge=1, le=100)
    DB_MAX_OVERFLOW: int = Field(default=10, ge=0, le=100)
    DB_POOL_TIMEOUT: int = Field(default=30, ge=1, le=300)
    DB_CONNECT_TIMEOUT: int = Field(default=3, ge=1, le=60)
    DB_ECHO: bool = False

    # Phase 2: Evidence ingestion & temporary staging configuration
    EVIDENCE_STAGING_DIR: str = "storage/staging"
    MAX_UPLOAD_SIZE_BYTES: int = Field(default=104_857_600, ge=1)  # 100 MiB
    UPLOAD_CHUNK_SIZE_BYTES: int = Field(default=1_048_576, ge=4096)  # 1 MiB
    ALLOWED_EVIDENCE_FORMATS: dict[str, dict[str, list[str]]] = Field(
        default_factory=lambda: {
            cat: {ext: list(mimes) for ext, mimes in exts.items()}
            for cat, exts in DEFAULT_ALLOWED_EVIDENCE_FORMATS.items()
        }
    )

    @property
    def evidence_staging_path(self) -> Path:
        """Return resolved filesystem path for private temporary evidence staging."""
        return Path(self.EVIDENCE_STAGING_DIR).resolve()

    @field_validator("API_V1_PREFIX")
    @classmethod
    def normalize_api_prefix(cls, value: str) -> str:
        """Ensure API prefix starts with '/' and has no trailing '/'."""
        cleaned = value.strip()
        if not cleaned:
            return "/api/v1"
        if not cleaned.startswith("/"):
            cleaned = f"/{cleaned}"
        return cleaned.rstrip("/") or "/"

    @property
    def sqlalchemy_database_uri(self) -> str:
        """Return explicit DATABASE_URL or construct a PostgreSQL psycopg URI."""
        if self.DATABASE_URL:
            return self.DATABASE_URL
        user = quote_plus(self.POSTGRES_USER)
        password = quote_plus(self.POSTGRES_PASSWORD)
        return (
            f"postgresql+psycopg://{user}:{password}"
            f"@{self.POSTGRES_HOST}:{self.POSTGRES_PORT}/{self.POSTGRES_DB}"
        )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached Settings instance."""
    return Settings()
