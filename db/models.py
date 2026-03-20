import uuid
from sqlalchemy import Column, String, Float, Text, DateTime, ForeignKey
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.sql import func
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass


class Job(Base):
    __tablename__ = "jobs"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    job_type = Column(String(20), nullable=False)       # transcode | mediainfo
    status = Column(String(20), nullable=False, default="queued")
    progress = Column(Float, default=0.0)
    input_key = Column(String(1024), nullable=False)    # S3 key; bucket from S3_INPUT_BUCKET env
    error_msg = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class TranscodeResult(Base):
    __tablename__ = "transcode_results"

    job_id = Column(UUID(as_uuid=True), ForeignKey("jobs.id"), primary_key=True)
    output_key = Column(String(1024), nullable=False)       # S3 key; bucket from S3_OUTPUT_BUCKET env
    output_s3_uri = Column(String(2048), nullable=False)    # s3://S3_OUTPUT_BUCKET/output_key
    completed_at = Column(DateTime(timezone=True), server_default=func.now())


class MediaInfoResult(Base):
    __tablename__ = "mediainfo_results"

    job_id = Column(UUID(as_uuid=True), ForeignKey("jobs.id"), primary_key=True)
    video = Column(JSONB, nullable=True)    # VideoInfo dict or null
    audio = Column(JSONB, nullable=True)    # AudioInfo dict or null
    completed_at = Column(DateTime(timezone=True), server_default=func.now())
