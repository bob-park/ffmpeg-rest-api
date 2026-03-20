import asyncio
import logging
import os
from typing import Optional

import boto3
from botocore.exceptions import ClientError

from config import settings

logger = logging.getLogger(__name__)


def _make_client():
    kwargs = {
        "region_name": settings.AWS_DEFAULT_REGION,
    }
    if settings.AWS_ACCESS_KEY_ID:
        kwargs["aws_access_key_id"] = settings.AWS_ACCESS_KEY_ID
    if settings.AWS_SECRET_ACCESS_KEY:
        kwargs["aws_secret_access_key"] = settings.AWS_SECRET_ACCESS_KEY
    if settings.AWS_SESSION_TOKEN:
        kwargs["aws_session_token"] = settings.AWS_SESSION_TOKEN
    if settings.S3_ENDPOINT_URL:
        kwargs["endpoint_url"] = settings.S3_ENDPOINT_URL
    return boto3.client("s3", **kwargs)


def get_s3_client():
    return _make_client()


async def get_object_size(bucket: str, key: str) -> int:
    s3 = get_s3_client()
    loop = asyncio.get_event_loop()
    head = await loop.run_in_executor(
        None, lambda: s3.head_object(Bucket=bucket, Key=key)
    )
    return head["ContentLength"]


async def download_chunked(bucket: str, key: str, dest_path: str) -> None:
    """S3 객체를 Range 요청으로 청크 단위 다운로드한다."""
    chunk_bytes = settings.DOWNLOAD_CHUNK_MB * 1024 * 1024
    s3 = get_s3_client()
    loop = asyncio.get_event_loop()

    total_size = await get_object_size(bucket, key)
    max_mb = settings.MAX_INPUT_SIZE_MB * 1024 * 1024
    if total_size > max_mb:
        raise ValueError(
            f"Input file exceeds MAX_INPUT_SIZE_MB: {total_size // (1024*1024)}MB"
        )

    logger.debug(f"S3 download start: s3://{bucket}/{key} ({total_size} bytes)")
    offset = 0
    with open(dest_path, "wb") as f:
        while offset < total_size:
            end = min(offset + chunk_bytes - 1, total_size - 1)
            range_header = f"bytes={offset}-{end}"
            resp = await loop.run_in_executor(
                None,
                lambda rh=range_header: s3.get_object(Bucket=bucket, Key=key, Range=rh),
            )
            chunk = resp["Body"].read()
            f.write(chunk)
            logger.debug(f"S3 download chunk {offset}-{end} / {total_size}")
            offset = end + 1

    logger.debug(f"S3 download complete: {dest_path}")


async def upload(bucket: str, key: str, file_path: str) -> str:
    """파일 크기에 따라 put_object 또는 multipart upload를 선택한다."""
    file_size = os.path.getsize(file_path)
    threshold = settings.MULTIPART_THRESHOLD_MB * 1024 * 1024

    if file_size < threshold:
        await _put_object(bucket, key, file_path)
    else:
        await _multipart_upload(bucket, key, file_path)

    uri = f"s3://{bucket}/{key}"
    logger.debug(f"S3 upload complete: {uri} ({file_size} bytes)")
    return uri


async def _put_object(bucket: str, key: str, file_path: str) -> None:
    s3 = get_s3_client()
    loop = asyncio.get_event_loop()
    with open(file_path, "rb") as f:
        data = f.read()
    await loop.run_in_executor(
        None, lambda: s3.put_object(Bucket=bucket, Key=key, Body=data)
    )
    logger.debug(f"S3 put_object: s3://{bucket}/{key}")


async def _multipart_upload(bucket: str, key: str, file_path: str) -> None:
    part_size = settings.MULTIPART_CHUNK_SIZE_MB * 1024 * 1024
    s3 = get_s3_client()
    loop = asyncio.get_event_loop()
    upload_id: Optional[str] = None

    try:
        resp = await loop.run_in_executor(
            None, lambda: s3.create_multipart_upload(Bucket=bucket, Key=key)
        )
        upload_id = resp["UploadId"]
        logger.debug(f"S3 multipart upload started: upload_id={upload_id}")

        parts = []
        part_num = 1
        with open(file_path, "rb") as f:
            while True:
                chunk = f.read(part_size)
                if not chunk:
                    break
                pn = part_num
                part_resp = await loop.run_in_executor(
                    None,
                    lambda c=chunk, n=pn: s3.upload_part(
                        Bucket=bucket,
                        Key=key,
                        PartNumber=n,
                        UploadId=upload_id,
                        Body=c,
                    ),
                )
                parts.append({"PartNumber": pn, "ETag": part_resp["ETag"]})
                logger.debug(f"S3 multipart part {pn} uploaded")
                part_num += 1

        await loop.run_in_executor(
            None,
            lambda: s3.complete_multipart_upload(
                Bucket=bucket,
                Key=key,
                UploadId=upload_id,
                MultipartUpload={"Parts": parts},
            ),
        )
        logger.debug(f"S3 multipart upload completed: s3://{bucket}/{key}")

    except Exception:
        if upload_id:
            try:
                await loop.run_in_executor(
                    None,
                    lambda: s3.abort_multipart_upload(
                        Bucket=bucket, Key=key, UploadId=upload_id
                    ),
                )
                logger.debug(f"S3 multipart upload aborted: upload_id={upload_id}")
            except ClientError:
                pass
        raise
