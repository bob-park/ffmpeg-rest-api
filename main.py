import asyncio
import logging
import shutil
from contextlib import asynccontextmanager

import boto3
from botocore.exceptions import BotoCoreError, ClientError
from fastapi import FastAPI
from pythonjsonlogger import jsonlogger

from config import settings
from db.engine import AsyncSessionLocal, init_db
from routers import mediainfo, transcode
from services.worker import start_workers


def _setup_logging() -> None:
    handler = logging.StreamHandler()
    if settings.LOG_FORMAT == "json":
        formatter = jsonlogger.JsonFormatter(
            "%(asctime)s %(name)s %(levelname)s %(message)s"
        )
    else:
        formatter = logging.Formatter(
            "%(asctime)s [%(levelname)s] %(name)s: %(message)s",
            datefmt="%Y-%m-%dT%H:%M:%S",
        )
    handler.setFormatter(formatter)
    logging.basicConfig(
        level=getattr(logging, settings.LOG_LEVEL),
        handlers=[handler],
    )


_setup_logging()
logger = logging.getLogger(__name__)

_task_queue: asyncio.Queue = asyncio.Queue()
_worker_tasks: list[asyncio.Task] = []


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Starting ffmpeg-api server")
    await init_db()
    logger.info("Database initialized")

    workers = await start_workers(_task_queue)
    _worker_tasks.extend(workers)

    app.state.task_queue = _task_queue
    yield

    logger.info("Shutting down workers")
    for task in _worker_tasks:
        task.cancel()
    await asyncio.gather(*_worker_tasks, return_exceptions=True)
    logger.info("ffmpeg-api server stopped")


app = FastAPI(
    title="FFmpeg REST API",
    description="비동기 FFmpeg 트랜스코딩 및 MediaInfo 추출 REST API",
    version="1.0.0",
    lifespan=lifespan,
)

app.include_router(transcode.router, prefix="/transcode", tags=["Transcode"])
app.include_router(mediainfo.router, prefix="/mediainfo", tags=["MediaInfo"])


@app.get("/health", tags=["Health"])
async def health_check():
    status = "ok"
    result: dict = {}

    # FFmpeg 확인
    ffmpeg_path = shutil.which("ffmpeg")
    ffprobe_path = shutil.which("ffprobe")
    result["ffmpeg"] = "ok" if ffmpeg_path else "error: ffmpeg not found"
    result["ffprobe"] = "ok" if ffprobe_path else "error: ffprobe not found"

    # S3 연결 확인 (head_bucket)
    try:
        loop = asyncio.get_event_loop()
        s3 = boto3.client(
            "s3",
            region_name=settings.AWS_DEFAULT_REGION,
            **({"aws_access_key_id": settings.AWS_ACCESS_KEY_ID} if settings.AWS_ACCESS_KEY_ID else {}),
            **({"aws_secret_access_key": settings.AWS_SECRET_ACCESS_KEY} if settings.AWS_SECRET_ACCESS_KEY else {}),
            **({"endpoint_url": settings.S3_ENDPOINT_URL} if settings.S3_ENDPOINT_URL else {}),
        )
        await loop.run_in_executor(
            None, lambda: s3.head_bucket(Bucket=settings.S3_INPUT_BUCKET)
        )
        result["s3"] = "ok"
    except (BotoCoreError, ClientError) as e:
        result["s3"] = f"error: {e}"
        status = "degraded"

    # PostgreSQL 확인
    try:
        from sqlalchemy import text
        async with AsyncSessionLocal() as session:
            await session.execute(text("SELECT 1"))
        result["db"] = "ok"
    except Exception as e:
        result["db"] = f"error: {e}"
        status = "degraded"

    if not ffmpeg_path or not ffprobe_path:
        status = "degraded"

    return {"status": status, **result}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "main:app",
        host=settings.HOST,
        port=settings.PORT,
        reload=False,
    )
