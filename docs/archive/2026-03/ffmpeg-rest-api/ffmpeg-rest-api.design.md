# ffmpeg-rest-api Design Document

> **Feature**: ffmpeg-rest-api
> **Plan Reference**: `docs/01-plan/features/ffmpeg-rest-api.plan.md` (v0.8)
> **Version**: 1.0
> **Author**: hwpark
> **Date**: 2026-03-20
> **Status**: Draft

---

## Executive Summary

| Perspective | Content |
|-------------|---------|
| **Problem** | 클라이언트가 S3 키만으로 영상 처리를 요청해도 FFmpeg 트랜스코딩/MediaInfo 추출 결과를 비동기로 얻을 수 없음 |
| **Solution** | FastAPI + asyncio.Queue Worker가 S3 키를 받아 비동기로 처리하고, PostgreSQL에 결과를 영속 저장하는 REST API 서버 |
| **Function/UX Effect** | POST 요청 즉시 job_id 반환 → GET 폴링으로 상태 확인 → 완료 후 result API로 영구 조회 가능 |
| **Core Value** | S3 key만 알면 충분 — 버킷 설정은 서버 .env에서 관리, GPU/CPU 모드도 .env 한 줄로 전환 |

---

## 1. API Specification

### 1.1 공통 규칙

- **Base URL**: `http://{HOST}:{PORT}` (default: `http://0.0.0.0:8000`)
- **Content-Type**: `application/json`
- **응답 에러 형식**:
  ```json
  { "detail": "에러 메시지" }
  ```
- **비동기 작업 흐름**: POST → 202 + job_id → GET 폴링 → 완료 후 result 조회

---

### 1.2 POST /transcode

트랜스코딩 작업을 Task Queue에 제출하고 즉시 job_id를 반환한다.

**Request**
```json
{
  "input_key": "videos/input.mp4",
  "output_key": "outputs/result.mp4",
  "output_format": "mp4",
  "video_codec": "libx264",
  "audio_codec": "aac",
  "resolution": "1920x1080",
  "video_bitrate": "2000k",
  "audio_bitrate": "128k"
}
```

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `input_key` | string | Yes | S3 입력 키 (bucket은 `S3_INPUT_BUCKET` env) |
| `output_key` | string | Yes | S3 출력 키 (bucket은 `S3_OUTPUT_BUCKET` env) |
| `output_format` | string | Yes | `"mp4"` / `"webm"` / `"mkv"` |
| `video_codec` | string | No | `"libx264"` / `"libx265"` / `"libvpx-vp9"` |
| `audio_codec` | string | No | `"aac"` / `"libvorbis"` / `"libopus"` |
| `resolution` | string | No | `"1920x1080"` / `"1280x720"` — height 기준 비율 유지 (width 자동 계산) |
| `video_bitrate` | string | No | `"2000k"` / `"4000k"` |
| `audio_bitrate` | string | No | `"128k"` / `"192k"` |

**Response 202**
```json
{
  "job_id": "550e8400-e29b-41d4-a716-446655440000",
  "status": "queued",
  "progress": 0.0,
  "queue_position": 2,
  "error": null,
  "created_at": "2026-03-20T10:00:00Z",
  "updated_at": "2026-03-20T10:00:00Z"
}
```

**Error Responses**

| Status | Condition |
|--------|-----------|
| 422 | Request body 검증 실패 |
| 500 | DB 저장 실패 |

---

### 1.3 GET /transcode/{job_id}

트랜스코딩 작업 상태 및 진행률을 조회한다.

**Response 200**
```json
{
  "job_id": "550e8400-e29b-41d4-a716-446655440000",
  "status": "processing",
  "progress": 45.2,
  "queue_position": null,
  "error": null,
  "created_at": "2026-03-20T10:00:00Z",
  "updated_at": "2026-03-20T10:00:30Z"
}
```

| Field | Type | Description |
|-------|------|-------------|
| `status` | string | `"queued"` / `"processing"` / `"done"` / `"failed"` |
| `progress` | float | 0.0 ~ 100.0 (FFmpeg stderr 파싱) |
| `queue_position` | int\|null | 큐 대기 중 위치 (1-based), processing/done/failed 시 null |

**Error Responses**

| Status | Condition |
|--------|-----------|
| 404 | job_id 없음 |

---

### 1.4 GET /transcode/{job_id}/result

완료된 트랜스코딩 결과를 조회한다. status=done인 경우에만 200을 반환한다.

**Response 200**
```json
{
  "job_id": "550e8400-e29b-41d4-a716-446655440000",
  "output_key": "outputs/result.mp4",
  "output_s3_uri": "s3://my-output-bucket/outputs/result.mp4",
  "completed_at": "2026-03-20T10:02:30Z"
}
```

**Error Responses**

| Status | Condition |
|--------|-----------|
| 404 | job_id 없음, 또는 아직 완료되지 않음(queued/processing/failed) |

---

### 1.5 POST /mediainfo

MediaInfo 추출 작업을 Task Queue에 제출하고 즉시 job_id를 반환한다.

**Request**
```json
{
  "input_key": "videos/input.mp4"
}
```

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `input_key` | string | Yes | S3 입력 키 (bucket은 `S3_INPUT_BUCKET` env) |

**Response 202**
```json
{
  "job_id": "660e9500-f30c-52e5-b827-557766551111",
  "status": "queued",
  "queue_position": 1,
  "error": null,
  "created_at": "2026-03-20T10:01:00Z",
  "updated_at": "2026-03-20T10:01:00Z"
}
```

---

### 1.6 GET /mediainfo/{job_id}

MediaInfo 작업 상태를 조회한다.

**Response 200**
```json
{
  "job_id": "660e9500-f30c-52e5-b827-557766551111",
  "status": "done",
  "queue_position": null,
  "error": null,
  "created_at": "2026-03-20T10:01:00Z",
  "updated_at": "2026-03-20T10:01:15Z"
}
```

---

### 1.7 GET /mediainfo/{job_id}/result

완료된 MediaInfo 결과를 조회한다.

**Response 200**
```json
{
  "job_id": "660e9500-f30c-52e5-b827-557766551111",
  "video": {
    "format": "h264",
    "resolution": "1920x1080",
    "bitrate": 4500000,
    "frame_count": 3600,
    "duration_seconds": 120.048
  },
  "audio": {
    "format": "aac",
    "channels": 2,
    "bitrate": 128000
  },
  "completed_at": "2026-03-20T10:01:15Z"
}
```

오디오가 없는 파일:
```json
{ "video": { ... }, "audio": null }
```

비디오가 없는 파일 (오디오 전용):
```json
{ "video": null, "audio": { ... } }
```

**Error Responses**

| Status | Condition |
|--------|-----------|
| 404 | job_id 없음, 또는 아직 완료되지 않음 |

---

### 1.8 GET /health

서버, FFmpeg, S3, PostgreSQL 연결 상태를 확인한다.

**Response 200**
```json
{
  "status": "ok",
  "ffmpeg": "ok",
  "ffprobe": "ok",
  "s3": "ok",
  "db": "ok"
}
```

일부 서비스 이상 시:
```json
{
  "status": "degraded",
  "ffmpeg": "ok",
  "ffprobe": "ok",
  "s3": "error: NoCredentialsError",
  "db": "ok"
}
```

---

## 2. Data Models

### 2.1 Pydantic Schemas

#### schemas/transcode.py

```python
from pydantic import BaseModel
from typing import Literal, Optional
from datetime import datetime


class TranscodeRequest(BaseModel):
    input_key: str                       # S3 key; bucket = S3_INPUT_BUCKET env
    output_key: str                      # S3 key; bucket = S3_OUTPUT_BUCKET env
    output_format: Literal["mp4", "webm", "mkv"]
    video_codec: Optional[str] = None    # libx264 | libx265 | libvpx-vp9
    audio_codec: Optional[str] = None    # aac | libvorbis | libopus
    resolution: Optional[str] = None     # "1920x1080"
    video_bitrate: Optional[str] = None  # "2000k"
    audio_bitrate: Optional[str] = None  # "128k"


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
    output_s3_uri: str                   # s3://S3_OUTPUT_BUCKET/output_key
    completed_at: datetime
```

#### schemas/mediainfo.py

```python
from pydantic import BaseModel
from typing import Literal, Optional
from datetime import datetime


class MediaInfoRequest(BaseModel):
    input_key: str                       # S3 key; bucket = S3_INPUT_BUCKET env


class MediaInfoJobResponse(BaseModel):
    job_id: str
    status: Literal["queued", "processing", "done", "failed"]
    queue_position: Optional[int] = None
    error: Optional[str] = None
    created_at: datetime
    updated_at: datetime


class VideoInfo(BaseModel):
    format: str           # h264 | vp9 | hevc | av1
    resolution: str       # "WxH", e.g. "1920x1080"
    bitrate: int          # bps
    frame_count: int      # WebM: nb_frames 우선, 없으면 duration × r_frame_rate
    duration_seconds: float  # ms 포함 소수점


class AudioInfo(BaseModel):
    format: str           # aac | vorbis | opus | mp3
    channels: int         # 2 (stereo), 6 (5.1)
    bitrate: int          # bps


class MediaInfoResult(BaseModel):
    job_id: str
    video: Optional[VideoInfo] = None
    audio: Optional[AudioInfo] = None
    completed_at: datetime
```

---

### 2.2 SQLAlchemy ORM Models (db/models.py)

```python
import uuid
from sqlalchemy import Column, String, Float, Text, DateTime, ForeignKey
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.sql import func
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass


class Job(Base):
    __tablename__ = "jobs"

    id         = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    job_type   = Column(String(20), nullable=False)   # transcode | mediainfo
    status     = Column(String(20), nullable=False, default="queued")
    progress   = Column(Float, default=0.0)
    input_key  = Column(String(1024), nullable=False)  # S3 key (bucket from env)
    error_msg  = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class TranscodeResult(Base):
    __tablename__ = "transcode_results"

    job_id        = Column(UUID(as_uuid=True), ForeignKey("jobs.id"), primary_key=True)
    output_key    = Column(String(1024), nullable=False)  # S3 key (bucket from env)
    output_s3_uri = Column(String(2048), nullable=False)  # s3://bucket/key
    completed_at  = Column(DateTime(timezone=True), server_default=func.now())


class MediaInfoResult(Base):
    __tablename__ = "mediainfo_results"

    job_id       = Column(UUID(as_uuid=True), ForeignKey("jobs.id"), primary_key=True)
    video        = Column(JSONB, nullable=True)   # VideoInfo dict or null
    audio        = Column(JSONB, nullable=True)   # AudioInfo dict or null
    completed_at = Column(DateTime(timezone=True), server_default=func.now())
```

---

### 2.3 PostgreSQL DDL

```sql
-- 통합 Jobs 테이블
CREATE TABLE jobs (
    id         UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    job_type   VARCHAR(20) NOT NULL,          -- 'transcode' | 'mediainfo'
    status     VARCHAR(20) NOT NULL DEFAULT 'queued',
    progress   FLOAT DEFAULT 0.0,
    input_key  VARCHAR(1024) NOT NULL,        -- S3 key; bucket from S3_INPUT_BUCKET env
    error_msg  TEXT,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

-- 트랜스코딩 결과
CREATE TABLE transcode_results (
    job_id        UUID PRIMARY KEY REFERENCES jobs(id),
    output_key    VARCHAR(1024) NOT NULL,     -- S3 key; bucket from S3_OUTPUT_BUCKET env
    output_s3_uri VARCHAR(2048) NOT NULL,     -- s3://S3_OUTPUT_BUCKET/output_key
    completed_at  TIMESTAMPTZ DEFAULT NOW()
);

-- MediaInfo 결과
CREATE TABLE mediainfo_results (
    job_id       UUID PRIMARY KEY REFERENCES jobs(id),
    video        JSONB,                       -- VideoInfo JSON or NULL
    audio        JSONB,                       -- AudioInfo JSON or NULL
    completed_at TIMESTAMPTZ DEFAULT NOW()
);

-- 성능을 위한 인덱스
CREATE INDEX idx_jobs_status ON jobs(status);
CREATE INDEX idx_jobs_job_type ON jobs(job_type);
```

---

## 3. Architecture & Component Design

### 3.1 컴포넌트 구조

```
ffmpeg-api/
├── main.py                  # FastAPI app + lifespan (DB init + Worker 시작)
├── config.py                # pydantic-settings: .env 로딩 및 타입 검증
├── routers/
│   ├── __init__.py
│   ├── transcode.py         # POST /transcode, GET /transcode/{id}, GET /transcode/{id}/result
│   └── mediainfo.py         # POST /mediainfo, GET /mediainfo/{id}, GET /mediainfo/{id}/result
├── services/
│   ├── __init__.py
│   ├── ffmpeg_service.py    # FFmpeg/ffprobe subprocess 실행, 진행률 파싱
│   ├── s3_service.py        # S3 Chunk 다운로드, put_object/multipart 업로드
│   └── worker.py            # asyncio.Queue Worker (Transcode + MediaInfo 통합)
├── db/
│   ├── __init__.py
│   ├── engine.py            # SQLAlchemy async engine + asyncpg
│   ├── models.py            # ORM 모델: Job, TranscodeResult, MediaInfoResult
│   └── repository.py        # DB CRUD: create_job, update_job, save_result, get_job
├── schemas/
│   ├── __init__.py
│   ├── transcode.py         # TranscodeRequest, TranscodeJobResponse, TranscodeResult
│   └── mediainfo.py         # MediaInfoRequest, MediaInfoJobResponse, MediaInfoResult
├── requirements.txt
└── .env
```

---

### 3.2 config.py 상세

```python
from pydantic_settings import BaseSettings
from typing import Literal, Optional


class Settings(BaseSettings):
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
    S3_INPUT_BUCKET: str                     # 필수: 입력 영상 버킷
    S3_OUTPUT_BUCKET: str                    # 필수: 결과물 버킷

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

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"


settings = Settings()
```

---

### 3.3 Worker 처리 흐름 (services/worker.py)

```python
async def worker(queue: asyncio.Queue, semaphore: asyncio.Semaphore):
    while True:
        job_item = await queue.get()
        try:
            if job_item["type"] == "transcode":
                await handle_transcode(job_item, semaphore)
            elif job_item["type"] == "mediainfo":
                await handle_mediainfo(job_item)
        except Exception as e:
            await repo.update_job(job_item["job_id"], status="failed", error_msg=str(e))
        finally:
            queue.task_done()
```

**handle_transcode 처리 순서:**
1. `repo.update_job(job_id, status="processing")`
2. S3 Chunk 다운로드: `s3_service.download_chunked(input_bucket, input_key, tmp_path)`
3. `semaphore` 획득 후 FFmpeg 실행: `ffmpeg_service.transcode(tmp_in, tmp_out, params)`
4. 진행률 파싱: FFmpeg stderr `time=HH:MM:SS.ss` → progress %
5. S3 업로드: 크기 < 50MB → `put_object`, ≥ 50MB → `multipart_upload`
6. `repo.save_transcode_result(job_id, output_key, output_s3_uri)`
7. `repo.update_job(job_id, status="done", progress=100.0)`
8. tmpdir 파일 삭제 (try/finally)

**handle_mediainfo 처리 순서:**
1. `repo.update_job(job_id, status="processing")`
2. S3 Chunk 다운로드: `s3_service.download_chunked(input_bucket, input_key, tmp_path)`
3. ffprobe 실행: `ffmpeg_service.probe(tmp_path)` → JSON 출력
4. 결과 파싱: VideoInfo + AudioInfo 구조화
5. `repo.save_mediainfo_result(job_id, video, audio)`
6. `repo.update_job(job_id, status="done")`
7. tmpdir 파일 삭제 (try/finally)

---

### 3.4 s3_service.py 상세

```python
# S3 Chunk 다운로드 (Range 요청)
async def download_chunked(bucket: str, key: str, dest_path: str) -> None:
    chunk_bytes = settings.DOWNLOAD_CHUNK_MB * 1024 * 1024
    offset = 0
    loop = asyncio.get_event_loop()

    head = await loop.run_in_executor(None, lambda: s3.head_object(Bucket=bucket, Key=key))
    total_size = head["ContentLength"]

    with open(dest_path, "wb") as f:
        while offset < total_size:
            end = min(offset + chunk_bytes - 1, total_size - 1)
            range_header = f"bytes={offset}-{end}"
            resp = await loop.run_in_executor(
                None,
                lambda: s3.get_object(Bucket=bucket, Key=key, Range=range_header)
            )
            chunk = resp["Body"].read()
            f.write(chunk)
            logger.debug(f"S3 download chunk {offset}-{end} / {total_size}")
            offset = end + 1


# S3 업로드 (크기 기반 자동 선택)
async def upload(bucket: str, key: str, file_path: str) -> str:
    file_size = os.path.getsize(file_path)
    threshold = settings.MULTIPART_THRESHOLD_MB * 1024 * 1024

    if file_size < threshold:
        await _put_object(bucket, key, file_path)
    else:
        await _multipart_upload(bucket, key, file_path)

    return f"s3://{bucket}/{key}"


# Multipart Upload (8MB 파트)
async def _multipart_upload(bucket: str, key: str, file_path: str) -> None:
    part_size = settings.MULTIPART_CHUNK_SIZE_MB * 1024 * 1024
    loop = asyncio.get_event_loop()
    upload_id = None
    try:
        resp = await loop.run_in_executor(
            None, lambda: s3.create_multipart_upload(Bucket=bucket, Key=key)
        )
        upload_id = resp["UploadId"]
        parts = []
        with open(file_path, "rb") as f:
            part_num = 1
            while chunk := f.read(part_size):
                part_resp = await loop.run_in_executor(
                    None,
                    lambda: s3.upload_part(
                        Bucket=bucket, Key=key,
                        PartNumber=part_num, UploadId=upload_id, Body=chunk
                    )
                )
                parts.append({"PartNumber": part_num, "ETag": part_resp["ETag"]})
                part_num += 1
        await loop.run_in_executor(
            None,
            lambda: s3.complete_multipart_upload(
                Bucket=bucket, Key=key,
                UploadId=upload_id,
                MultipartUpload={"Parts": parts}
            )
        )
    except Exception:
        if upload_id:
            await loop.run_in_executor(
                None,
                lambda: s3.abort_multipart_upload(Bucket=bucket, Key=key, UploadId=upload_id)
            )
        raise
```

---

### 3.5 ffmpeg_service.py 상세

```python
# GPU 코덱 매핑
GPU_CODEC_MAP = {
    "nvenc":        {"libx264": "h264_nvenc",  "libx265": "hevc_nvenc"},
    "amf":          {"libx264": "h264_amf",    "libx265": "hevc_amf"},
    "videotoolbox": {"libx264": "h264_videotoolbox"},
}


def resolve_video_codec(requested: Optional[str]) -> str:
    """GPU 가속 설정에 따라 실제 사용할 코덱을 결정한다."""
    codec = requested or "libx264"
    hw = settings.FFMPEG_HW_ACCEL
    if hw != "none":
        mapped = GPU_CODEC_MAP.get(hw, {}).get(codec)
        if mapped:
            return mapped
        # 매핑 없으면 폴백
        if settings.FFMPEG_GPU_FALLBACK_TO_CPU:
            logger.warning(f"GPU codec not found for {hw}/{codec}, falling back to CPU")
            return codec
        raise ValueError(f"No GPU codec mapping for {hw}/{codec}")
    return codec


async def transcode(input_path: str, output_path: str, params: dict) -> None:
    video_codec = resolve_video_codec(params.get("video_codec"))
    cmd = [ffmpeg_bin, "-i", input_path, "-c:v", video_codec]
    if params.get("audio_codec"):
        cmd += ["-c:a", params["audio_codec"]]
    if params.get("resolution"):
        height = params["resolution"].split("x")[-1]
        cmd += ["-vf", f"scale=-2:{height}"]  # height 기준 비율 유지, width는 2의 배수로 자동 계산
    if params.get("video_bitrate"):
        cmd += ["-b:v", params["video_bitrate"]]
    if params.get("audio_bitrate"):
        cmd += ["-b:a", params["audio_bitrate"]]
    cmd.append(output_path)

    proc = await asyncio.create_subprocess_exec(
        *cmd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    # stderr를 라인 단위로 읽어 DEBUG 로깅 + 진행률 파싱
    async for line in proc.stderr:
        line_str = line.decode(errors="replace").strip()
        logger.debug(f"[ffmpeg] {line_str}")
        # 진행률 파싱은 콜백(on_progress)으로 외부에 전달
    await proc.wait()
    if proc.returncode != 0:
        raise RuntimeError(f"FFmpeg exited with code {proc.returncode}")


async def probe(file_path: str) -> dict:
    """ffprobe로 미디어 정보를 JSON으로 추출한다."""
    cmd = [
        "ffprobe", "-v", "quiet",
        "-print_format", "json",
        "-show_streams", "-show_format",
        file_path
    ]
    proc = await asyncio.create_subprocess_exec(
        *cmd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    stdout, stderr = await proc.communicate()
    for line in stderr.decode(errors="replace").splitlines():
        logger.debug(f"[ffprobe] {line}")
    if proc.returncode != 0:
        raise RuntimeError(f"ffprobe failed: {stderr.decode()}")
    return json.loads(stdout)
```

---

### 3.6 MediaInfo 결과 파싱 로직

```python
def parse_mediainfo(probe_result: dict) -> tuple[Optional[dict], Optional[dict]]:
    streams = probe_result.get("streams", [])
    video_info = None
    audio_info = None

    for stream in streams:
        codec_type = stream.get("codec_type")

        if codec_type == "video" and video_info is None:
            duration = float(stream.get("duration") or probe_result["format"].get("duration", 0))
            # frame_count: nb_frames 우선, 없으면 duration × r_frame_rate 계산
            nb_frames = stream.get("nb_frames")
            if nb_frames and nb_frames != "N/A":
                frame_count = int(nb_frames)
            else:
                # r_frame_rate: "30000/1001" 형태 → 실수 변환
                r_fps = stream.get("r_frame_rate", "0/1")
                num, den = map(int, r_fps.split("/"))
                fps = num / den if den else 0
                frame_count = int(duration * fps)

            w = stream.get("width", 0)
            h = stream.get("height", 0)
            video_info = {
                "format": stream.get("codec_name", "unknown"),
                "resolution": f"{w}x{h}",
                "bitrate": int(stream.get("bit_rate") or probe_result["format"].get("bit_rate", 0)),
                "frame_count": frame_count,
                "duration_seconds": round(duration, 3),
            }

        elif codec_type == "audio" and audio_info is None:
            audio_info = {
                "format": stream.get("codec_name", "unknown"),
                "channels": stream.get("channels", 0),
                "bitrate": int(stream.get("bit_rate", 0)),
            }

    return video_info, audio_info
```

---

### 3.7 진행률 파싱 로직 (FFmpeg stderr)

FFmpeg stderr에서 `time=` 패턴을 파싱해 진행률을 계산한다.

```python
import re

PROGRESS_RE = re.compile(r"time=(\d+):(\d+):(\d+\.\d+)")


def parse_progress(line: str, total_duration: float) -> Optional[float]:
    """FFmpeg stderr 한 줄에서 현재 처리 시간을 추출하여 진행률(%)을 반환한다."""
    m = PROGRESS_RE.search(line)
    if m and total_duration > 0:
        h, mi, s = int(m.group(1)), int(m.group(2)), float(m.group(3))
        current = h * 3600 + mi * 60 + s
        return min(round(current / total_duration * 100, 1), 100.0)
    return None
```

진행률 흐름:
1. 트랜스코딩 시작 전 `ffprobe`로 total_duration 확인
2. FFmpeg stderr 각 라인 → `parse_progress()` → `repo.update_job(progress=...)`
3. 완료 시 `progress = 100.0`

---

## 4. Sequence Diagrams

### 4.1 트랜스코딩 전체 흐름

```
Client           Router           Worker           S3 Service       DB
  │                │                │                  │              │
  │ POST /transcode│                │                  │              │
  │────────────────>                │                  │              │
  │                │ INSERT jobs    │                  │              │
  │                │────────────────────────────────────────────────>│
  │                │ queue.put(job) │                  │              │
  │                │───────────────>│                  │              │
  │ 202 job_id     │                │                  │              │
  │<───────────────│                │                  │              │
  │                │                │ download_chunked │              │
  │                │                │─────────────────>│              │
  │                │                │  (Range requests) │              │
  │                │                │<─────────────────│              │
  │                │                │ ffmpeg transcode  │              │
  │                │                │─────────────┐    │              │
  │                │                │  (stderr→   │    │              │
  │                │                │  progress%) │    │              │
  │                │                │<────────────┘    │              │
  │                │                │                  │ upload(S3)   │
  │                │                │─────────────────>│              │
  │                │                │                  │              │
  │                │                │ INSERT transcode_results        │
  │                │                │─────────────────────────────── >│
  │                │                │ UPDATE jobs status=done         │
  │                │                │────────────────────────────────>│
  │                │                │                  │              │
  │ GET /transcode/{id}             │                  │              │
  │────────────────>                │                  │              │
  │                │ SELECT jobs    │                  │              │
  │                │────────────────────────────────────────────────>│
  │ 200 {done,100%}│                │                  │              │
  │<───────────────│                │                  │              │
  │                │                │                  │              │
  │ GET /transcode/{id}/result      │                  │              │
  │────────────────>                │                  │              │
  │                │ SELECT transcode_results                         │
  │                │────────────────────────────────────────────────>│
  │ 200 {output_s3_uri, ...}        │                  │              │
  │<───────────────│                │                  │              │
```

### 4.2 MediaInfo 전체 흐름

```
Client           Router           Worker           S3 Service       DB
  │                │                │                  │              │
  │ POST /mediainfo│                │                  │              │
  │────────────────>                │                  │              │
  │                │ INSERT jobs    │                  │              │
  │                │────────────────────────────────────────────────>│
  │                │ queue.put(job) │                  │              │
  │                │───────────────>│                  │              │
  │ 202 job_id     │                │                  │              │
  │<───────────────│                │                  │              │
  │                │                │ download_chunked │              │
  │                │                │─────────────────>│              │
  │                │                │<─────────────────│              │
  │                │                │ ffprobe → parse  │              │
  │                │                │─────────────┐    │              │
  │                │                │<────────────┘    │              │
  │                │                │ INSERT mediainfo_results        │
  │                │                │────────────────────────────────>│
  │                │                │ UPDATE jobs status=done         │
  │                │                │────────────────────────────────>│
  │                │                │                  │              │
  │ GET /mediainfo/{id}/result      │                  │              │
  │────────────────>                │                  │              │
  │                │ SELECT mediainfo_results                         │
  │                │────────────────────────────────────────────────>│
  │ 200 {video, audio}              │                  │              │
  │<───────────────│                │                  │              │
```

---

## 5. main.py 설계

```python
from contextlib import asynccontextmanager
import asyncio
from fastapi import FastAPI
from db.engine import init_db
from services.worker import start_workers
from routers import transcode, mediainfo

task_queue: asyncio.Queue = asyncio.Queue()
worker_tasks: list = []


@asynccontextmanager
async def lifespan(app: FastAPI):
    # 시작: DB 테이블 생성 + Worker 시작
    await init_db()
    workers = await start_workers(task_queue)
    worker_tasks.extend(workers)
    app.state.task_queue = task_queue
    yield
    # 종료: Worker 정리
    for w in worker_tasks:
        w.cancel()


app = FastAPI(
    title="FFmpeg REST API",
    description="비동기 FFmpeg 트랜스코딩 및 MediaInfo 추출 API",
    version="1.0.0",
    lifespan=lifespan,
)

app.include_router(transcode.router, prefix="/transcode", tags=["Transcode"])
app.include_router(mediainfo.router, prefix="/mediainfo", tags=["MediaInfo"])


@app.get("/health")
async def health_check():
    ...
```

---

## 6. Error Handling

### 6.1 에러 응답 표준

모든 에러는 FastAPI의 `HTTPException`을 통해 다음 형식으로 반환한다:
```json
{ "detail": "에러 메시지" }
```

### 6.2 주요 에러 케이스

| 상황 | HTTP Status | detail |
|------|-------------|--------|
| job_id 없음 | 404 | `"Job not found: {job_id}"` |
| 작업 미완료 시 result 조회 | 404 | `"Result not ready. Current status: {status}"` |
| S3 파일 없음 | 500 | `"S3 key not found: {key}"` |
| S3 인증 실패 | 500 | `"S3 authentication failed"` |
| 입력 파일 크기 초과 | 400 | `"Input file exceeds MAX_INPUT_SIZE_MB: {size}MB"` |
| FFmpeg 실행 실패 | (Worker에서 DB 업데이트) | job.status="failed", error_msg에 stderr |
| ffprobe 실패 | (Worker에서 DB 업데이트) | job.status="failed", error_msg에 stderr |

### 6.3 Worker 내 예외 처리

```python
try:
    await handle_transcode(job_item, semaphore)
except Exception as e:
    logger.error(f"Job {job_id} failed: {e}", exc_info=True)
    await repo.update_job(job_id, status="failed", error_msg=str(e))
finally:
    # 임시 파일 정리 (성공/실패 무관)
    for path in [tmp_input, tmp_output]:
        if path and os.path.exists(path):
            os.remove(path)
```

---

## 7. Environment & Dependencies

### 7.1 .env 파일 전체 예시

```dotenv
# 서버
HOST=0.0.0.0
PORT=8000
TMP_DIR=/tmp/ffmpeg-api
MAX_CONCURRENT_JOBS=3
MAX_INPUT_SIZE_MB=2000

# Task Queue
QUEUE_WORKERS=2

# AWS S3 자격증명
AWS_ACCESS_KEY_ID=your-access-key
AWS_SECRET_ACCESS_KEY=your-secret-key
AWS_DEFAULT_REGION=ap-northeast-2
# S3_ENDPOINT_URL=http://localhost:9000  # MinIO 사용 시

# S3 버킷 (API 요청에서 bucket 제거 → .env에서 관리)
S3_INPUT_BUCKET=your-input-bucket
S3_OUTPUT_BUCKET=your-output-bucket

# S3 전송
DOWNLOAD_CHUNK_MB=8
MULTIPART_THRESHOLD_MB=50
MULTIPART_CHUNK_SIZE_MB=8

# FFmpeg / GPU
FFMPEG_PATH=
FFMPEG_HW_ACCEL=none        # none | nvenc | amf | videotoolbox
FFMPEG_GPU_FALLBACK_TO_CPU=true

# 로그
LOG_LEVEL=INFO              # DEBUG | INFO | WARNING | ERROR | CRITICAL
LOG_FORMAT=text             # text | json

# PostgreSQL
DATABASE_URL=postgresql+asyncpg://user:password@localhost:5432/ffmpegapi
```

### 7.2 requirements.txt

```
fastapi>=0.110.0
uvicorn[standard]>=0.27.0
pydantic>=2.6.0
pydantic-settings>=2.2.0
python-dotenv>=1.0.0
boto3>=1.34.0
aiofiles>=23.2.1
python-json-logger>=2.0.7
sqlalchemy[asyncio]>=2.0.0
asyncpg>=0.29.0
```

---

## 8. Implementation Checklist

### Phase 1: 프로젝트 기반
- [ ] Python 3.11+ venv 생성 및 requirements.txt 설치
- [ ] `config.py` 구현 (pydantic-settings, .env 로딩)
- [ ] `db/engine.py` 구현 (SQLAlchemy async engine)
- [ ] `db/models.py` 구현 (Job, TranscodeResult, MediaInfoResult)
- [ ] `db/repository.py` 구현 (create_job, update_job, save_result, get_job)
- [ ] `main.py` 기본 구조 (lifespan, router 등록)

### Phase 2: 서비스 레이어
- [ ] `services/s3_service.py` — Chunk 다운로드, put_object, multipart_upload
- [ ] `services/ffmpeg_service.py` — transcode, probe, GPU 코덱 매핑, 진행률 파싱
- [ ] `services/worker.py` — asyncio.Queue Worker, handle_transcode, handle_mediainfo

### Phase 3: API 라우터
- [ ] `schemas/transcode.py`, `schemas/mediainfo.py` — Pydantic 스키마
- [ ] `routers/transcode.py` — POST /transcode, GET /transcode/{id}, GET /transcode/{id}/result
- [ ] `routers/mediainfo.py` — POST /mediainfo, GET /mediainfo/{id}, GET /mediainfo/{id}/result
- [ ] `GET /health` 구현

### Phase 4: 검증
- [ ] `uvicorn main:app --reload` 기동 확인
- [ ] FastAPI `/docs` 접속 및 Swagger UI 확인
- [ ] POST /transcode → GET 폴링 → GET /result E2E 확인
- [ ] POST /mediainfo → GET /result E2E 확인
- [ ] 50MB+ 파일 Multipart Upload 확인
- [ ] GPU 모드 전환 (.env FFMPEG_HW_ACCEL=nvenc) 확인

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 1.0 | 2026-03-20 | Initial design document | hwpark |
