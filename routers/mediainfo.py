import asyncio
import uuid
from typing import Optional

from fastapi import APIRouter, HTTPException, Request

from db.engine import AsyncSessionLocal
from db import repository as repo
from schemas.mediainfo import (
    AudioInfo,
    MediaInfoJobResponse,
    MediaInfoRequest,
    MediaInfoResult,
    VideoInfo,
)

router = APIRouter()


def _queue_position(queue: asyncio.Queue, job_id: uuid.UUID) -> Optional[int]:
    items = list(queue._queue)  # type: ignore[attr-defined]
    for i, item in enumerate(items):
        if item.get("job_id") == job_id:
            return i + 1
    return None


@router.post("", status_code=202, response_model=MediaInfoJobResponse)
async def submit_mediainfo(body: MediaInfoRequest, request: Request):
    queue: asyncio.Queue = request.app.state.task_queue

    async with AsyncSessionLocal() as session:
        job = await repo.create_job(session, job_type="mediainfo", input_key=body.input_key)

    job_item = {
        "type": "mediainfo",
        "job_id": job.id,
        "input_key": body.input_key,
    }
    await queue.put(job_item)
    position = _queue_position(queue, job.id)

    return MediaInfoJobResponse(
        job_id=str(job.id),
        status=job.status,
        queue_position=position,
        error=job.error_msg,
        created_at=job.created_at,
        updated_at=job.updated_at,
    )


@router.get("/{job_id}", response_model=MediaInfoJobResponse)
async def get_mediainfo_status(job_id: str, request: Request):
    queue: asyncio.Queue = request.app.state.task_queue

    try:
        uid = uuid.UUID(job_id)
    except ValueError:
        raise HTTPException(status_code=404, detail=f"Job not found: {job_id}")

    async with AsyncSessionLocal() as session:
        job = await repo.get_job(session, uid)

    if job is None or job.job_type != "mediainfo":
        raise HTTPException(status_code=404, detail=f"Job not found: {job_id}")

    position: Optional[int] = None
    if job.status == "queued":
        position = _queue_position(queue, uid)

    return MediaInfoJobResponse(
        job_id=str(job.id),
        status=job.status,
        queue_position=position,
        error=job.error_msg,
        created_at=job.created_at,
        updated_at=job.updated_at,
    )


@router.get("/{job_id}/result", response_model=MediaInfoResult)
async def get_mediainfo_result(job_id: str):
    try:
        uid = uuid.UUID(job_id)
    except ValueError:
        raise HTTPException(status_code=404, detail=f"Job not found: {job_id}")

    async with AsyncSessionLocal() as session:
        job = await repo.get_job(session, uid)
        if job is None or job.job_type != "mediainfo":
            raise HTTPException(status_code=404, detail=f"Job not found: {job_id}")

        if job.status != "done":
            raise HTTPException(
                status_code=404,
                detail=f"Result not ready. Current status: {job.status}",
            )

        result = await repo.get_mediainfo_result(session, uid)

    if result is None:
        raise HTTPException(status_code=404, detail="Result record not found")

    video = VideoInfo(**result.video) if result.video else None
    audio = AudioInfo(**result.audio) if result.audio else None

    return MediaInfoResult(
        job_id=str(result.job_id),
        video=video,
        audio=audio,
        completed_at=result.completed_at,
    )
