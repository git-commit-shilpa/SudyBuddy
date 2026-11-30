from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", env_prefix="STUDYBUDDY_", extra="ignore")

    data_dir: Path = ROOT / "data"
    frontend_dist: Path = ROOT / "frontend" / "dist"  # set explicitly when the package is pip-installed (Docker)
    database_url: str | None = None
    ollama_url: str = "http://127.0.0.1:11434"
    default_model: str = "qwen2.5:3b"
    llm_provider: str = "ollama"  # "ollama" | "fake" (fake is for automated tests only)
    llm_timeout_s: float = 600.0
    num_ctx: int = 8192
    max_upload_mb: int = 50
    max_uncompressed_mb: int = 300  # zip-bomb guard for pptx/docx
    min_unit_chars: int = 40  # below this a page/slide is treated as having no usable text
    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]

    @property
    def uploads_dir(self) -> Path:
        return self.data_dir / "uploads"

    @property
    def db_url(self) -> str:
        return self.database_url or f"sqlite:///{(self.data_dir / 'studybuddy.db').as_posix()}"


@lru_cache
def get_settings() -> Settings:
    return Settings()
