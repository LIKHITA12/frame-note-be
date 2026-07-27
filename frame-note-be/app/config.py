"""Application configuration loaded from environment variables."""
from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime settings; values in .env are only for local development."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    gemini_api_key: str = Field(validation_alias="GEMINI_API_KEY")
    gemini_model: str = Field(default="gemini-2.5-flash", validation_alias="GEMINI_MODEL")
    max_upload_bytes: int = Field(default=10 * 1024 * 1024, validation_alias="MAX_UPLOAD_BYTES")
    max_video_bytes: int = Field(default=500 * 1024 * 1024, validation_alias="MAX_VIDEO_BYTES")
    data_dir: Path = Field(default=Path("data"), validation_alias="FRAME_NOTE_DATA_DIR")
    gemini_file_wait_seconds: int = Field(
        default=300, validation_alias="GEMINI_FILE_WAIT_SECONDS"
    )
    jwt_secret_key: str = Field(default="please_change_me", validation_alias="JWT_SECRET_KEY")
    jwt_exp_seconds: int = Field(default=3600, validation_alias="JWT_EXP_SECONDS")

    @property
    def database_path(self) -> Path:
        return self.data_dir / "framenote.db"

    @property
    def videos_dir(self) -> Path:
        return self.data_dir / "videos"

    @property
    def frames_dir(self) -> Path:
        return self.data_dir / "frames"

    def ensure_data_directories(self) -> None:
        """Create local-development storage directories if they do not exist."""
        self.videos_dir.mkdir(parents=True, exist_ok=True)
        self.frames_dir.mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    """Cache settings so every request uses one validated configuration."""
    return Settings()
