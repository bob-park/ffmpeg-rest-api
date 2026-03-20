import asyncio
import logging
import os
import uuid
from pathlib import Path

from config import settings
from db.engine import AsyncSessionLocal
from db import repository as repo
from services import ffmpeg_service, s3_service

logger = logging.getLogger(__name__)


async def _ensure_tmp_dir() -> None:
    Path(settings.TMP_DIR).mkdir(parents=True, exist_ok=True)


def _tmp_path(job_id: str, suffix: str) -> str:
    return os.path.join(settings.TMP_DIR, f"{job_id}{suffix}")


def _remove_if_exists(path: str) -> None:
    try:
        if path and os.path.exists(path):
            os.remove(path)
    except OSError:
        pass


async def handle_transcode(
    job_item: dict,
    semaphore: asyncio.Semaphore,
) -> None:
    job_id: uuid.UUID = job_item["job_id"]
    input_key: str = job_item["input_key"]
    output_key: str = job_item["output_key"]
    params: dict = job_item.get("params", {})

    input_ext = os.path.splitext(input_key)[1] or ".mp4"
    output_ext = f".{params.get('output_format', 'mp4')}"
    tmp_input = _tmp_path(str(job_id), f"_in{input_ext}")
    tmp_output = _tmp_path(str(job_id), f"_out{output_ext}")

    try:
        async with AsyncSessionLocal() as session:
            await repo.update_job(session, job_id, status="processing", progress=0.0)

        # 1. S3 Chunk 다운로드
        await s3_service.download_chunked(settings.S3_INPUT_BUCKET, input_key, tmp_input)

        # 2. FFmpeg 트랜스코딩 (Semaphore로 동시 실행 수 제한)
        async with semaphore:
            async def on_progress(pct: float):
                async with AsyncSessionLocal() as s:
                    await repo.update_job(s, job_id, progress=pct)

            await ffmpeg_service.transcode(tmp_input, tmp_output, params, on_progress)

        # 3. S3 업로드
        output_s3_uri = await s3_service.upload(
            settings.S3_OUTPUT_BUCKET, output_key, tmp_output
        )

        # 4. DB 저장
        async with AsyncSessionLocal() as session:
            await repo.save_transcode_result(session, job_id, output_key, output_s3_uri)
            await repo.update_job(session, job_id, status="done", progress=100.0)

        logger.info(f"Transcode job done: {job_id} → {output_s3_uri}")

    except Exception as e:
        logger.error(f"Transcode job failed: {job_id} — {e}", exc_info=True)
        async with AsyncSessionLocal() as session:
            await repo.update_job(session, job_id, status="failed", error_msg=str(e))
    finally:
        _remove_if_exists(tmp_input)
        _remove_if_exists(tmp_output)


async def handle_mediainfo(job_item: dict) -> None:
    job_id: uuid.UUID = job_item["job_id"]
    input_key: str = job_item["input_key"]

    input_ext = os.path.splitext(input_key)[1] or ".mp4"
    tmp_input = _tmp_path(str(job_id), f"_in{input_ext}")

    try:
        async with AsyncSessionLocal() as session:
            await repo.update_job(session, job_id, status="processing")

        # 1. S3 Chunk 다운로드
        await s3_service.download_chunked(settings.S3_INPUT_BUCKET, input_key, tmp_input)

        # 2. ffprobe 실행
        probe_result = await ffmpeg_service.probe(tmp_input)

        # 3. 결과 파싱
        video, audio = ffmpeg_service.parse_mediainfo(probe_result)

        # 4. DB 저장
        async with AsyncSessionLocal() as session:
            await repo.save_mediainfo_result(session, job_id, video, audio)
            await repo.update_job(session, job_id, status="done")

        logger.info(f"MediaInfo job done: {job_id}")

    except Exception as e:
        logger.error(f"MediaInfo job failed: {job_id} — {e}", exc_info=True)
        async with AsyncSessionLocal() as session:
            await repo.update_job(session, job_id, status="failed", error_msg=str(e))
    finally:
        _remove_if_exists(tmp_input)


async def worker(
    queue: asyncio.Queue,
    semaphore: asyncio.Semaphore,
    worker_id: int,
) -> None:
    """asyncio.Queue에서 Job을 꺼내 처리하는 Worker 루프."""
    await _ensure_tmp_dir()
    logger.info(f"Worker-{worker_id} started")
    while True:
        job_item = await queue.get()
        job_type = job_item.get("type")
        logger.debug(f"Worker-{worker_id} picked up job: {job_item.get('job_id')} type={job_type}")
        try:
            if job_type == "transcode":
                await handle_transcode(job_item, semaphore)
            elif job_type == "mediainfo":
                await handle_mediainfo(job_item)
            else:
                logger.error(f"Unknown job type: {job_type}")
        finally:
            queue.task_done()


async def start_workers(queue: asyncio.Queue) -> list[asyncio.Task]:
    semaphore = asyncio.Semaphore(settings.MAX_CONCURRENT_JOBS)
    tasks = [
        asyncio.create_task(worker(queue, semaphore, i))
        for i in range(settings.QUEUE_WORKERS)
    ]
    logger.info(f"Started {settings.QUEUE_WORKERS} workers")
    return tasks
