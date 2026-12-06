"""Application settings loaded from environment variables / .env."""

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# backend/app/core/config.py -> repo root is 3 levels above backend/
BACKEND_DIR = Path(__file__).resolve().parents[2]
REPO_ROOT = BACKEND_DIR.parent


class Settings(BaseSettings):
    """Runtime configuration for CropXchange backend and CLI scripts."""

    model_config = SettingsConfigDict(
        env_file=(str(REPO_ROOT / ".env"), str(BACKEND_DIR / ".env")),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "CropXchange Simulator"
    APP_ENV: str = "development"
    LOG_LEVEL: str = "INFO"

    POSTGRES_USER: str = "cropxchange"
    POSTGRES_PASSWORD: str = "cropxchange_dev_pass"
    POSTGRES_DB: str = "cropxchange"
    POSTGRES_HOST: str = "127.0.0.1"
    POSTGRES_PORT: int = 5432

    DATABASE_URL: str | None = None
    DATABASE_URL_SYNC: str | None = None

    REDIS_URL: str = "redis://127.0.0.1:6379/0"
    KAFKA_BOOTSTRAP_SERVERS: str = "127.0.0.1:19092"

    SEED_DATA_DIR: str = "data/seed"
    MIN_INTRA_TOWN_DISTANCE_KM: float = 5.0
    ADMIN_API_KEY: str = ""
    METRICS_SALT: str = "cropxchange-zero-pii-visitor-salt-v1"
    CORS_ORIGINS: str = ""

    @property
    def async_database_url(self) -> str:
        """Return SQLAlchemy async PostgreSQL URL."""
        if self.DATABASE_URL:
            return self.DATABASE_URL
        return (
            f"postgresql+asyncpg://{self.POSTGRES_USER}:{self.POSTGRES_PASSWORD}"
            f"@{self.POSTGRES_HOST}:{self.POSTGRES_PORT}/{self.POSTGRES_DB}"
        )

    @property
    def sync_database_url(self) -> str:
        """Return SQLAlchemy sync PostgreSQL URL (for Alembic and seed scripts)."""
        if self.DATABASE_URL_SYNC:
            return self.DATABASE_URL_SYNC
        return (
            f"postgresql+psycopg://{self.POSTGRES_USER}:{self.POSTGRES_PASSWORD}"
            f"@{self.POSTGRES_HOST}:{self.POSTGRES_PORT}/{self.POSTGRES_DB}"
        )

    @property
    def resolved_seed_dir(self) -> Path:
        """Resolve SEED_DATA_DIR against repo root when given as a relative path."""
        candidate = Path(self.SEED_DATA_DIR)
        if candidate.is_absolute():
            return candidate
        return REPO_ROOT / candidate


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached Settings singleton."""
    return Settings()


settings = get_settings()
