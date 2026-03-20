import asyncio
import uuid
from typing import Optional

from fastapi import APIRouter, HTTPException, Request

from db.engine import AsyncSessionLocal
from db import repository as repo
from schemas.transcode import TranscodeJobResponse, TranscodeRequest, TranscodeResult

router = APIRouter()


def _queue_position(queue: asyncio.Queue, job_id: uuid.UUID) -> Optional[int]:
    """Queue 내 job_id의 위치(1-based)를 반환한다. 없으면 None."""
    items = list(queue._queue)  # type: ignore[attr-defined]
    for i, item in enumerate(items):
        if item.get("job_id") == job_id:
            return i + 1
    return None


@router.post("", status_code=202, response_model=TranscodeJobResponse)
async def submit_transcode(body: TranscodeRequest, request: Request):
    queue: asyncio.Queue = request.app.state.task_queue

    async with AsyncSessionLocal() as session:
        job = await repo.create_job(session, job_type="transcode", input_key=body.input_key)

    job_item = {
        "type": "transcode",
        "job_id": job.id,
        "input_key": body.input_key,
        "output_key": body.output_key,
        "params": {
            "output_format": body.output_format,
            "video_codec": body.video_codec,
            "audio_codec": body.audio_codec,
            "resolution": body.resolution,
            "video_bitrate": body.video_bitrate,
            "audio_bitrate": body.audio_bitrate,
        },
    }
    await queue.put(job_item)
    position = _queue_position(queue, job.id)

    return TranscodeJobResponse(
        job_id=str(job.id),
        status=job.status,
        progress=job.progress,
        queue_position=position,
        error=job.error_msg,
        created_at=job.created_at,
        updated_at=job.updated_at,
    )


@router.get("/{job_id}", response_model=TranscodeJobResponse)
async def get_transcode_status(job_id: str, request: Request):
    queue: asyncio.Queue = request.app.state.task_queue

    try:
        uid = uuid.UUID(job_id)
    except ValueError:
        raise HTTPException(status_code=404, detail=f"Job not found: {job_id}")

    async with AsyncSessionLocal() as session:
        job = await repo.get_job(session, uid)

    if job is None or job.job_type != "transcode":
        raise HTTPException(status_code=404, detail=f"Job not found: {job_id}")

    position: Optional[int] = None
    if job.status == "queued":
        position = _queue_position(queue, uid)

    return TranscodeJobResponse(
        job_id=str(job.id),
        status=job.status,
        progress=job.progress,
        queue_position=position,
        error=job.error_msg,
        created_at=job.created_at,
        updated_at=job.updated_at,
    )


@router.get("/{job_id}/result", response_model=TranscodeResult)
async def get_transcode_result(job_id: str):
    try:
        uid = uuid.UUID(job_id)
    except ValueError:
        raise HTTPException(status_code=404, detail=f"Job not found: {job_id}")

    async with AsyncSessionLocal() as session:
        job = await repo.get_job(session, uid)
        if job is None or job.job_type != "transcode":
            raise HTTPException(status_code=404, detail=f"Job not found: {job_id}")

        if job.status != "done":
            raise HTTPException(
                status_code=404,
                detail=f"Result not ready. Current status: {job.status}",
            )

        result = await repo.get_transcode_result(session, uid)

    if result is None:
        raise HTTPException(status_code=404, detail="Result record not found")

    return TranscodeResult(
        job_id=str(result.job_id),
        output_key=result.output_key,
        output_s3_uri=result.output_s3_uri,
        completed_at=result.completed_at,
    )
