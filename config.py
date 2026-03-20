from typing import Literal, Optional
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # 서버
    HOST: str = "0.0.0.0"
    PORT: int = 8000
    TMP_DIR: str = "/tmp/ffmpeg-api"
    MAX_CONCURRENT_JOBS: int = 3
    MAX_INPUT_SIZE_MB: int = 2000

    # Task Queue
    QUEUE_WORKERS: int = 2

    # AWS S3
    AWS_ACCESS_KEY_ID: Optional[str] = None
    AWS_SECRET_ACCESS_KEY: Optional[str] = None
    AWS_DEFAULT_REGION: str = "ap-northeast-2"
    AWS_SESSION_TOKEN: Optional[str] = None
    S3_ENDPOINT_URL: Optional[str] = None
    S3_INPUT_BUCKET: str
    S3_OUTPUT_BUCKET: str

    # S3 전송
    DOWNLOAD_CHUNK_MB: int = 8
    MULTIPART_THRESHOLD_MB: int = 50
    MULTIPART_CHUNK_SIZE_MB: int = 8

    # FFmpeg
    FFMPEG_PATH: Optional[str] = None
    FFMPEG_HW_ACCEL: Literal["none", "nvenc", "amf", "videotoolbox"] = "none"
    FFMPEG_GPU_FALLBACK_TO_CPU: bool = True

    # 로그
    LOG_LEVEL: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    LOG_FORMAT: Literal["text", "json"] = "text"

    # PostgreSQL
    DATABASE_URL: str = "postgresql+asyncpg://user:pass@localhost:5432/ffmpegapi"


settings = Settings()
