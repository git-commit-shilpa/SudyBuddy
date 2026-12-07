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
    default_vision_model: str = "qwen2.5vl:3b"  # reads images / video frames (any Ollama vision model works)
    vision_timeout_s: float = 900.0  # CPU-only machines with little RAM can need minutes per image
    vision_max_px: int = 1280  # longest side sent to the vision model; smaller = much faster, still legible
    whisper_model: str = "base"  # faster-whisper size: tiny | base | small | medium (downloaded once from Hugging Face)
    whisper_device: str = "cpu"
    max_media_items: int = 150  # images + videos read per file (the rest are skipped with a warning)
    min_image_px: int = 48  # smaller images (icons, bullets) are skipped
    max_video_minutes: int = 45
    video_frame_every_s: int = 10
    max_video_frames: int = 24
    llm_timeout_s: float = 600.0
    num_ctx: int = 8192
    max_upload_mb: int = 50
    max_uncompressed_mb: int = 300  # zip-bomb guard for pptx/docx
    max_pdf_pages: int = 2000  # PDFs with more pages are refused (the user can split them)
    max_pdf_content_mb: int = 32  # decompression-bomb guard: all page content of one PDF, once inflated
    min_unit_chars: int = 40  # below this a page/slide is treated as having no usable text
    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]
    # Host names the API answers to (port ignored). Anything else is refused, which blocks DNS-rebinding
    # attacks from web pages. Set STUDYBUDDY_ALLOWED_HOSTS='["myhost"]' to serve it under another name.
    allowed_hosts: list[str] = ["localhost", "127.0.0.1"]

    @property
    def models_dir(self) -> Path:
        return self.data_dir / "models"

    @property
    def uploads_dir(self) -> Path:
        return self.data_dir / "uploads"

    @property
    def db_url(self) -> str:
        return self.database_url or f"sqlite:///{(self.data_dir / 'studybuddy.db').as_posix()}"


@lru_cache
def get_settings() -> Settings:
    return Settings()
