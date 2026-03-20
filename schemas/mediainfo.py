from datetime import datetime
from typing import Literal, Optional
from pydantic import BaseModel


class MediaInfoRequest(BaseModel):
    input_key: str                        # S3 key; bucket = S3_INPUT_BUCKET env


class MediaInfoJobResponse(BaseModel):
    job_id: str
    status: Literal["queued", "processing", "done", "failed"]
    queue_position: Optional[int] = None
    error: Optional[str] = None
    created_at: datetime
    updated_at: datetime


class VideoInfo(BaseModel):
    format: str            # h264 | vp9 | hevc | av1
    resolution: str        # "WxH"
    bitrate: int           # bps
    frame_count: int       # WebM: nb_frames 우선, 없으면 duration × r_frame_rate
    duration_seconds: float


class AudioInfo(BaseModel):
    format: str            # aac | vorbis | opus | mp3
    channels: int
    bitrate: int           # bps


class MediaInfoResult(BaseModel):
    job_id: str
    video: Optional[VideoInfo] = None
    audio: Optional[AudioInfo] = None
    completed_at: datetime
