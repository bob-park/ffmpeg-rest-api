from datetime import datetime
from typing import Literal, Optional
from pydantic import BaseModel


class TranscodeRequest(BaseModel):
    input_key: str                        # S3 key; bucket = S3_INPUT_BUCKET env
    output_key: str                       # S3 key; bucket = S3_OUTPUT_BUCKET env
    output_format: Literal["mp4", "webm", "mkv"]
    video_codec: Optional[str] = None     # libx264 | libx265 | libvpx-vp9
    audio_codec: Optional[str] = None     # aac | libvorbis | libopus
    resolution: Optional[str] = None      # "WxH" e.g. "1920x1080"; height 기준으로 비율 유지 (width 자동 계산)
    video_bitrate: Optional[str] = None   # "2000k"
    audio_bitrate: Optional[str] = None   # "128k"


class TranscodeJobResponse(BaseModel):
    job_id: str
    status: Literal["queued", "processing", "done", "failed"]
    progress: float = 0.0
    queue_position: Optional[int] = None
    error: Optional[str] = None
    created_at: datetime
    updated_at: datetime


class TranscodeResult(BaseModel):
    job_id: str
    output_key: str
    output_s3_uri: str                    # s3://S3_OUTPUT_BUCKET/output_key
    completed_at: datetime
