import uuid
from typing import Optional
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from db.models import Job, TranscodeResult, MediaInfoResult


async def create_job(
    session: AsyncSession,
    job_type: str,
    input_key: str,
) -> Job:
    job = Job(
        id=uuid.uuid4(),
        job_type=job_type,
        status="queued",
        progress=0.0,
        input_key=input_key,
    )
    session.add(job)
    await session.commit()
    await session.refresh(job)
    return job


async def get_job(session: AsyncSession, job_id: uuid.UUID) -> Optional[Job]:
    result = await session.execute(select(Job).where(Job.id == job_id))
    return result.scalar_one_or_none()


async def update_job(
    session: AsyncSession,
    job_id: uuid.UUID,
    status: Optional[str] = None,
    progress: Optional[float] = None,
    error_msg: Optional[str] = None,
) -> None:
    values: dict = {}
    if status is not None:
        values["status"] = status
    if progress is not None:
        values["progress"] = progress
    if error_msg is not None:
        values["error_msg"] = error_msg
    if not values:
        return
    await session.execute(update(Job).where(Job.id == job_id).values(**values))
    await session.commit()


async def save_transcode_result(
    session: AsyncSession,
    job_id: uuid.UUID,
    output_key: str,
    output_s3_uri: str,
) -> TranscodeResult:
    result = TranscodeResult(
        job_id=job_id,
        output_key=output_key,
        output_s3_uri=output_s3_uri,
    )
    session.add(result)
    await session.commit()
    await session.refresh(result)
    return result


async def get_transcode_result(
    session: AsyncSession, job_id: uuid.UUID
) -> Optional[TranscodeResult]:
    result = await session.execute(
        select(TranscodeResult).where(TranscodeResult.job_id == job_id)
    )
    return result.scalar_one_or_none()


async def save_mediainfo_result(
    session: AsyncSession,
    job_id: uuid.UUID,
    video: Optional[dict],
    audio: Optional[dict],
) -> MediaInfoResult:
    result = MediaInfoResult(
        job_id=job_id,
        video=video,
        audio=audio,
    )
    session.add(result)
    await session.commit()
    await session.refresh(result)
    return result


async def get_mediainfo_result(
    session: AsyncSession, job_id: uuid.UUID
) -> Optional[MediaInfoResult]:
    result = await session.execute(
        select(MediaInfoResult).where(MediaInfoResult.job_id == job_id)
    )
    return result.scalar_one_or_none()
