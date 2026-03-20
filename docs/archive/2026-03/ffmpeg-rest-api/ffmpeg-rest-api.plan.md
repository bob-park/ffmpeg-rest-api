# ffmpeg-rest-api Planning Document

> **Summary**: Python FastAPI + FFmpeg 기반 영상 트랜스코딩 REST API 및 MediaInfo 추출 REST API 구현
>
> **Project**: ffmpeg-api
> **Version**: 0.1.0
> **Author**: hwpark
> **Date**: 2026-03-20
> **Status**: Draft

---

## Executive Summary

| Perspective | Content |
|-------------|---------|
| **Problem** | AWS S3에 저장된 영상의 트랜스코딩/MediaInfo 추출을 위해 클라이언트가 직접 FFmpeg와 S3 SDK를 다뤄야 하는 복잡성 존재 |
| **Solution** | FastAPI + asyncio.Queue로 Transcode/MediaInfo 모두 비동기 처리, 결과를 PostgreSQL에 영속 저장하고 결과 조회 API 제공 |
| **Function/UX Effect** | 어떤 작업이든 즉시 job_id 수신 → 폴링으로 상태 확인 → 완료 후 결과 조회 API로 영속된 결과 재조회 가능 |
| **Core Value** | 서버 재시작 후에도 PostgreSQL로 결과 보존, Transcode/MediaInfo 통합 Job 관리 REST API 제공 |

---

## 1. Overview

### 1.1 Purpose

FFmpeg를 활용한 두 가지 비동기 REST API를 제공한다:
1. **Transcoding API**: AWS S3 영상을 비동기 트랜스코딩, 결과 S3 업로드 후 PostgreSQL 저장
2. **MediaInfo API**: ffprobe로 미디어 정보 추출, 대용량 파일도 Task Queue로 비동기 처리, 결과 PostgreSQL 저장
3. **결과 조회 API**: Job ID로 Transcode/MediaInfo 결과를 PostgreSQL에서 조회

### 1.2 Background

- FFmpeg는 영상 처리의 사실상 표준 도구이나 직접 사용하기 복잡함
- Python은 subprocess/asyncio로 FFmpeg를 제어하기에 적합하며, FastAPI는 자동 OpenAPI 문서 생성 지원
- 입력 영상은 AWS S3에 저장되어 있으며, boto3(AWS SDK for Python)으로 다운로드
- 트랜스코딩 결과물도 AWS S3에 업로드 (50MB 미만: put_object, 50MB 이상: multipart_upload)
- Transcode/MediaInfo 모두 asyncio.Queue + Worker로 비동기 처리, 즉시 202 응답
- Job 상태 및 결과는 PostgreSQL에 영속 저장 (서버 재시작 후에도 결과 조회 가능)
- SQLAlchemy(async) + asyncpg 드라이버로 비동기 DB 연동

### 1.3 Related Documents

- 프로젝트 초기화: `CLAUDE.md`
- 아키텍처: Python 독립 서버 (FastAPI + Uvicorn + boto3 + PostgreSQL)

---

## 2. Scope

### 2.1 In Scope

- [x] **POST /transcode** - 트랜스코딩 작업 제출 (비동기, jobId 반환)
- [x] **GET /transcode/{job_id}** - 트랜스코딩 작업 상태 및 진행률 조회
- [x] **GET /transcode/{job_id}/result** - 트랜스코딩 완료 결과 조회 (PostgreSQL)
- [x] **POST /mediainfo** - MediaInfo 추출 작업 제출 (비동기, jobId 반환)
- [x] **GET /mediainfo/{job_id}** - MediaInfo 작업 상태 조회
- [x] **GET /mediainfo/{job_id}/result** - MediaInfo 완료 결과 조회 (PostgreSQL)
- [x] **GET /health** - 서버, FFmpeg, AWS S3, PostgreSQL 연결 상태 확인
- [x] **AWS S3 입력**: S3 key만 요청에 포함, bucket은 .env `S3_INPUT_BUCKET`에서 로드, boto3로 로컬 tmpdir에 다운로드
- [x] **AWS S3 출력 (일반)**: 50MB 미만 파일 → `put_object`로 S3 업로드
- [x] **AWS S3 출력 (Multipart)**: 50MB 이상 파일 → `create_multipart_upload` → `upload_part` → `complete_multipart_upload`
- [x] **Task Queue (통합)**: POST /transcode, POST /mediainfo 모두 동일한 asyncio.Queue에 Job 유형(type) 구분하여 적재, Worker가 처리
- [x] **PostgreSQL 영속화**: 모든 Job(Transcode/MediaInfo) 상태와 결과를 PostgreSQL에 저장, 서버 재시작 후 결과 조회 가능
- [x] **결과 조회 API**: GET /transcode/{job_id}/result, GET /mediainfo/{job_id}/result — PostgreSQL에서 결과 반환
- [x] **S3 Chunk 다운로드**: boto3 `get_object` Range 요청으로 청크 단위(기본 8MB) 스트리밍 다운로드, 전체 파일 적재 없이 처리
- [x] **FFmpeg 로그 DEBUG 기록**: FFmpeg/ffprobe의 모든 stdout/stderr 출력을 logger.debug()로 기록
- [x] **AWS S3 설정 .env 관리**: AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY, AWS_DEFAULT_REGION, S3_ENDPOINT_URL 등 모든 S3 설정을 .env로 관리
- [x] **CPU 트랜스코딩**: libx264, libx265, libvpx-vp9 등 소프트웨어 코덱
- [x] **GPU 트랜스코딩**: NVIDIA h264_nvenc/hevc_nvenc, AMD h264_amf/hevc_amf, Apple videotoolbox 지원 (.env `FFMPEG_HW_ACCEL` 설정)
- [x] **로그 레벨 .env 설정**: LOG_LEVEL (DEBUG/INFO/WARNING/ERROR/CRITICAL) .env로 제어
- [x] FFmpeg stderr 파싱을 통한 실시간 진행률 추적
- [x] Job 상태 인메모리 관리 (dict + asyncio.Lock)
- [x] 기본 입력 포맷: MP4, MOV, AVI, MKV, WebM
- [x] 기본 출력 포맷: MP4(H.264/H.265), WebM(VP9)
- [x] 트랜스코딩 완료 후 로컬 임시 파일 자동 삭제

### 2.2 Out of Scope

- 실시간 스트리밍 (HLS/DASH 라이브)
- 영상 편집 (자르기, 합치기, 필터 적용)
- 썸네일/스틸 이미지 추출 (향후 확장)
- 사용자 인증/권한 (1차 버전)
- 웹 UI (API Only)
- S3 이외의 스토리지 (로컬 업로드, GCS, Azure Blob)
- DB 마이그레이션 관리 도구 (Alembic — 1차 버전 제외, 테이블 자동 생성만)

---

## 3. Requirements

### 3.1 Functional Requirements

| ID | Requirement | Priority | Status |
|----|-------------|----------|--------|
| FR-01 | POST /transcode: S3 input_key + output_key + format 파라미터를 받아 Job 생성 후 job_id 반환; bucket은 .env S3_INPUT_BUCKET / S3_OUTPUT_BUCKET에서 로드 | High | Pending |
| FR-02 | GET /transcode/{job_id}: Job 상태(pending/processing/done/failed) 및 진행률(0-100) 반환 | High | Pending |
| FR-03 | POST /mediainfo: S3 input_key만 받아 Task Queue에 적재 후 202 + job_id 즉시 반환 (비동기); bucket은 .env S3_INPUT_BUCKET에서 로드 | High | Pending |
| FR-03a | MediaInfo Worker: S3 Chunk 다운로드 → ffprobe 실행 → 결과 파싱 → PostgreSQL 저장 | High | Pending |
| FR-03b | GET /mediainfo/{job_id}: MediaInfo Job 상태(queued/processing/done/failed) 조회 | High | Pending |
| FR-03c | GET /mediainfo/{job_id}/result: 완료된 MediaInfo 결과를 PostgreSQL에서 조회 반환 | High | Pending |
| FR-03d | MediaInfo video 필드: format, resolution(WxH), bitrate(bps), frame_count(WebM 포함), duration_seconds(ms 소수점) | High | Pending |
| FR-03e | MediaInfo audio 필드: format, channels, bitrate(bps) | High | Pending |
| FR-03f | 비디오 없는 파일: video=null, 오디오 없는 파일: audio=null | Medium | Pending |
| FR-03g | WebM frame_count: nb_frames 우선, 없으면 duration×r_frame_rate 계산 | Medium | Pending |
| FR-04 | 입력 파일: S3 Range Chunk 다운로드 (DOWNLOAD_CHUNK_MB 단위, get_object Range) | High | Pending |
| FR-05 | 출력 파일 S3 업로드 (일반): 파일 크기 < 50MB → `put_object` 단일 업로드 | High | Pending |
| FR-06 | 출력 파일 S3 업로드 (Multipart): 파일 크기 ≥ 50MB → Multipart Upload (create → upload_parts → complete) | High | Pending |
| FR-07 | Multipart 파트 크기: 8MB (AWS 최소 5MB 이상, 마지막 파트 제외) | Medium | Pending |
| FR-08 | 트랜스코딩 파라미터: output_format, video_codec, audio_codec, resolution, video_bitrate, audio_bitrate | Medium | Pending |
| FR-09 | FFmpeg stderr에서 시간 정보 파싱으로 진행률(%) 계산 및 Job 상태 업데이트 | Medium | Pending |
| FR-10 | GET /health: FFmpeg/ffprobe 설치 확인 및 S3 연결(버킷 접근) 확인 | Low | Pending |
| FR-11 | 실패 시 에러 메시지 및 FFmpeg stderr 로그 반환, Multipart 실패 시 `abort_multipart_upload` 호출 | Medium | Pending |
| FR-12 | 완료/실패 후 로컬 임시 파일(입력/출력) 자동 삭제 | Medium | Pending |
| FR-13 | 동시 실행 Job 수 제한 (설정 가능, 기본 3, asyncio.Semaphore) | Medium | Pending |
| FR-14 | 모든 AWS S3 설정(.env): AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY, AWS_DEFAULT_REGION, S3_ENDPOINT_URL (MinIO 등 호환), S3_INPUT_BUCKET (입력 버킷), S3_OUTPUT_BUCKET (출력 버킷) | High | Pending |
| FR-15 | GPU 트랜스코딩 지원: FFMPEG_HW_ACCEL .env 설정으로 활성화 (none/nvenc/amf/videotoolbox) | High | Pending |
| FR-16 | GPU 코덱 자동 매핑: libx264→h264_nvenc, libx265→hevc_nvenc (NVENC), h264_amf/hevc_amf (AMD), h264_videotoolbox (Apple) | Medium | Pending |
| FR-17 | GPU 미사용 가능 시 CPU로 자동 폴백 (FFMPEG_GPU_FALLBACK_TO_CPU=true) | Medium | Pending |
| FR-18 | LOG_LEVEL .env 설정: DEBUG/INFO/WARNING/ERROR/CRITICAL, Python logging 모듈 적용 | Medium | Pending |
| FR-19 | 로그 포맷 .env 설정: LOG_FORMAT (json/text), JSON 로그는 구조화 출력 | Low | Pending |
| FR-20 | Task Queue: asyncio.Queue + Worker coroutine, POST /transcode는 큐에 적재 후 즉시 202 반환 | High | Pending |
| FR-21 | Queue Worker: 서버 시작 시 asyncio.create_task로 N개 Worker 생성 (QUEUE_WORKERS .env 설정, 기본 2) | High | Pending |
| FR-22 | Queue 상태 조회: GET /transcode/{job_id}에서 queue_position 필드 추가 (큐 대기 중인 경우) | Medium | Pending |
| FR-23 | S3 Chunk 다운로드: boto3 get_object Range 헤더로 청크 단위 스트리밍 다운로드 (DOWNLOAD_CHUNK_MB .env, 기본 8MB) | High | Pending |
| FR-24 | Chunk 다운로드 중 진행률 로깅: logger.debug()로 각 청크 다운로드 진행 상황 기록 | Low | Pending |
| FR-25 | FFmpeg stdout/stderr 전체를 logger.debug()로 기록 (각 라인 단위) | High | Pending |
| FR-26 | ffprobe 출력 전체를 logger.debug()로 기록 | Medium | Pending |
| FR-27 | PostgreSQL: jobs 테이블 (id, job_type, status, progress, input_key, created_at, updated_at); input_bucket은 .env에서 결정되므로 DB 저장 불필요 | High | Pending |
| FR-28 | PostgreSQL: transcode_results 테이블 (job_id FK, output_key, output_s3_uri, completed_at); output_bucket은 .env S3_OUTPUT_BUCKET에서 결정 | High | Pending |
| FR-29 | PostgreSQL: mediainfo_results 테이블 (job_id FK, video JSONB, audio JSONB, completed_at) | High | Pending |
| FR-30 | GET /transcode/{job_id}/result: PostgreSQL transcode_results에서 결과 조회, 미완료 시 404 반환 | High | Pending |
| FR-31 | DB 연결: SQLAlchemy async engine + asyncpg, DATABASE_URL .env 설정 | High | Pending |
| FR-32 | 서버 시작 시 테이블 자동 생성 (create_all), .env DB 설정으로 연결 | Medium | Pending |
| FR-33 | GET /health: PostgreSQL 연결 상태 확인 (SELECT 1 쿼리) | Low | Pending |

### 3.2 Non-Functional Requirements

| Category | Criteria | Measurement Method |
|----------|----------|-------------------|
| Performance | MediaInfo 추출 < 3초 (100MB 파일 기준) | curl 응답 시간 측정 |
| Performance | FastAPI 응답 시간 < 100ms (트랜스코딩 제외) | curl -w "%{time_total}" |
| Reliability | 동시 트랜스코딩 작업 최대 3개 (단일 서버) | 동시 요청 테스트 |
| Compatibility | Python 3.11+, FFmpeg 6.0+ | 버전 체크 |
| API | RESTful JSON, HTTP 상태코드 표준, OpenAPI 자동 문서화 | /docs 접속 확인 |

---

## 4. Success Criteria

### 4.1 Definition of Done

- [ ] POST /transcode 엔드포인트 구현 및 job_id 반환 확인
- [ ] GET /transcode/{job_id} 상태/진행률 조회 동작 확인
- [ ] POST /mediainfo 엔드포인트 구현 및 ffprobe 결과 반환 확인
- [ ] GET /health FFmpeg 설치 및 S3 연결 상태 확인
- [ ] S3 → tmpdir 다운로드 동작 확인
- [ ] 50MB 미만 출력: S3 put_object 업로드 확인
- [ ] 50MB 이상 출력: S3 Multipart Upload 완료 확인
- [ ] Multipart 실패 시 abort_multipart_upload 호출 확인
- [ ] curl로 E2E 흐름 테스트 완료 (S3 입력 → 트랜스코딩 → S3 출력)
- [ ] 에러 케이스 처리 (S3 접근 불가, 잘못된 키, FFmpeg 실패)
- [ ] FastAPI /docs (OpenAPI UI) 정상 접속 확인

### 4.2 Quality Criteria

- [ ] Python type hints 적용 (mypy 호환)
- [ ] Pydantic 모델로 요청/응답 검증
- [ ] 에러 응답 일관성 (표준 JSON 에러 형식)
- [ ] uvicorn 실행 성공 (`uvicorn main:app --reload`)

---

## 5. Risks and Mitigation

| Risk | Impact | Likelihood | Mitigation |
|------|--------|------------|------------|
| FFmpeg 미설치 또는 PATH 미등록 | High | Medium | 시작 시 `shutil.which('ffmpeg')` 체크, /health 엔드포인트로 확인 |
| S3 인증 실패 (IAM 권한 부족) | High | Medium | 최소 권한: `s3:GetObject`, `s3:PutObject`, `s3:CreateMultipartUpload` 명시 |
| 대용량 S3 파일 다운로드 중 디스크 부족 | High | Medium | S3 파일 크기 사전 확인 (`head_object`), 최대 파일 크기 제한 설정 |
| Multipart Upload 도중 실패 시 불완전 업로드 비용 발생 | Medium | Medium | 예외 발생 시 `abort_multipart_upload` 반드시 호출 (try/finally) |
| asyncio에서 boto3 블로킹 호출 | Medium | High | `loop.run_in_executor(None, boto3_func)` 로 스레드풀 실행 |
| asyncio에서 FFmpeg subprocess 블로킹 | Medium | High | `asyncio.create_subprocess_exec` 사용 |
| 동시 FFmpeg 프로세스 CPU 포화 | Medium | Medium | `asyncio.Semaphore(MAX_CONCURRENT_JOBS)` 로 동시 실행 수 제한 |
| 장시간 트랜스코딩 작업 중 서버 재시작 | Medium | Low | Job 상태 SQLite 영속화 (1.1 버전에서 추가) |
| 임시 파일 누적으로 디스크 부족 | Low | Medium | 완료/실패 Job 처리 후 입출력 임시 파일 자동 삭제 (try/finally) |

---

## 6. Architecture Considerations

### 6.1 Project Level Selection

| Level | Characteristics | Recommended For | Selected |
|-------|-----------------|-----------------|:--------:|
| **Starter** | Simple structure | Static sites | ☐ |
| **Dynamic** | Feature-based modules | Web apps with backend | ☑ |
| **Enterprise** | Microservices, Kubernetes | High-traffic systems | ☐ |

### 6.2 Key Architectural Decisions

| Decision | Options | Selected | Rationale |
|----------|---------|----------|-----------|
| API Framework | FastAPI / Flask / Django REST | **FastAPI** | 비동기 지원, 자동 OpenAPI 문서, Pydantic 통합 |
| ASGI Server | Uvicorn / Hypercorn / Daphne | **Uvicorn** | FastAPI 공식 권장, 고성능 |
| FFmpeg 실행 | subprocess / asyncio.subprocess / ffmpeg-python | **asyncio.create_subprocess_exec** | 비동기 네이티브, 진행률 스트림 처리 |
| AWS SDK | boto3 / aiobotocore / s3transfer | **boto3 + run_in_executor** | 공식 SDK, Multipart 지원, asyncio 래핑 |
| S3 업로드 방식 | put_object / multipart | **크기 기준 자동 선택** | < 50MB: put_object, ≥ 50MB: multipart |
| Multipart 파트 크기 | 5MB / 8MB / 16MB | **8MB** | AWS 최소(5MB) 이상, 적당한 파트 수 유지 |
| HW 가속 | CPU only / GPU 선택 / GPU 자동감지 | **FFMPEG_HW_ACCEL .env 설정** | none/nvenc/amf/videotoolbox, 미설정 시 CPU |
| GPU 폴백 | GPU 실패 시 오류 / CPU 폴백 | **FFMPEG_GPU_FALLBACK_TO_CPU** | .env true/false, GPU 불가 시 안전하게 CPU 전환 |
| 설정 관리 | 환경변수 직접 / .env 파일 / config.py | **.env + pydantic-settings** | 모든 설정 .env 중앙화, 타입 검증 자동화 |
| 로그 레벨 | 하드코딩 / .env 설정 | **LOG_LEVEL .env** | DEBUG/INFO/WARNING/ERROR/CRITICAL |
| 로그 포맷 | text only / json 선택 | **LOG_FORMAT .env** | text(개발) / json(운영) |
| Task Queue | asyncio.Queue / Celery / RQ / ARQ | **asyncio.Queue + Worker** | 외부 브로커 불필요, 단일 프로세스 내 비동기 처리 |
| Queue Workers | 1개 / 설정 가능 N개 | **QUEUE_WORKERS .env** | 기본 2, 서버 CPU 코어 수에 맞게 조정 가능 |
| S3 다운로드 방식 | 전체 다운로드 / Chunk 스트리밍 | **Chunk 스트리밍** (Range 요청) | 대용량 파일 메모리 효율, DOWNLOAD_CHUNK_MB .env |
| Job 상태/결과 저장 | 인메모리 dict / SQLite / PostgreSQL | **PostgreSQL** (SQLAlchemy async + asyncpg) | 영속성, 재시작 후 결과 조회, 결과 조회 API 지원 |
| MediaInfo 처리 방식 | 동기(즉시 처리) / 비동기(Queue) | **비동기 Queue** (Transcode와 동일) | 대용량 파일 다운로드 시간 고려, 즉시 202 응답 |
| FFmpeg 로그 | INFO 이상만 기록 / 전체 DEBUG | **FFmpeg 전체 → logger.debug()** | 운영 시 INFO 레벨이면 출력 억제, DEBUG 시 전체 노출 |
| 진행률 추적 | Polling / WebSocket / SSE | **Polling** (GET /transcode/{id}) | 단순성, 1차 버전 |

### 6.3 프로젝트 구조

```
ffmpeg-api/
├── main.py                  # FastAPI app 진입점, lifespan(DB init + Worker 시작)
├── routers/
│   ├── __init__.py
│   ├── transcode.py         # POST /transcode, GET /transcode/{id}, GET /transcode/{id}/result
│   └── mediainfo.py         # POST /mediainfo, GET /mediainfo/{id}, GET /mediainfo/{id}/result
├── services/
│   ├── __init__.py
│   ├── ffmpeg_service.py    # FFmpeg subprocess 실행, 진행률 파싱
│   ├── s3_service.py        # S3 Chunk 다운로드, put_object/multipart 업로드
│   └── worker.py            # asyncio.Queue Worker (Transcode + MediaInfo 통합 처리)
├── db/
│   ├── __init__.py
│   ├── engine.py            # SQLAlchemy async engine + asyncpg
│   ├── models.py            # ORM 모델: Job, TranscodeResult, MediaInfoResult
│   └── repository.py        # DB CRUD 함수 (create_job, update_job, save_result 등)
├── schemas/
│   ├── __init__.py
│   ├── transcode.py         # Pydantic 스키마: TranscodeRequest, TranscodeJobResponse
│   └── mediainfo.py         # Pydantic 스키마: MediaInfoRequest, MediaInfoJobResponse, MediaInfoResult
├── config.py                # 환경변수 설정 (pydantic-settings)
├── requirements.txt
└── .env
```

### 6.4 API Flow (통합 Task Queue + PostgreSQL)

```
[클라이언트]
  │
  ├─ POST /transcode  { input_key, output_key, output_format, ... }
  │    → input_bucket = config.S3_INPUT_BUCKET
  │    → output_bucket = config.S3_OUTPUT_BUCKET
  │    → PostgreSQL: INSERT jobs (type=transcode, status=queued, input_key)
  │    → task_queue.put({job_id, type="transcode", input_bucket, input_key, output_bucket, output_key, ...})
  │    ← 202: { job_id, status: "queued", queue_position: N }
  │
  ├─ GET /transcode/{job_id}
  │    → PostgreSQL: SELECT jobs WHERE id=job_id
  │    ← 200: { job_id, status, progress, queue_position?, error? }
  │
  ├─ GET /transcode/{job_id}/result
  │    → PostgreSQL: SELECT transcode_results WHERE job_id=?
  │    ← 200: { output_s3_uri, output_key, completed_at }
  │    ← 404: 미완료 또는 실패 시
  │
  ├─ POST /mediainfo  { input_key }
  │    → input_bucket = config.S3_INPUT_BUCKET
  │    → PostgreSQL: INSERT jobs (type=mediainfo, status=queued, input_key)
  │    → task_queue.put({job_id, type="mediainfo", input_bucket, input_key})
  │    ← 202: { job_id, status: "queued", queue_position: N }
  │
  ├─ GET /mediainfo/{job_id}
  │    → PostgreSQL: SELECT jobs WHERE id=job_id
  │    ← 200: { job_id, status, queue_position?, error? }
  │
  └─ GET /mediainfo/{job_id}/result
       → PostgreSQL: SELECT mediainfo_results WHERE job_id=?
       ← 200: { video: {...}, audio: {...}, completed_at }
       ← 404: 미완료 또는 실패 시

[서버 내부 - 통합 Queue Worker]
  asyncio.Queue (FIFO, Transcode + MediaInfo 통합)
    ↓
  Worker-1 ... Worker-N (QUEUE_WORKERS)
    │
    ├─ job.type == "transcode":
    │    1. S3 Chunk 다운로드 (Range, DOWNLOAD_CHUNK_MB)
    │       → logger.debug() per chunk
    │    2. Semaphore → FFmpeg subprocess
    │       → stderr: logger.debug() + 진행률 파싱
    │       → PostgreSQL: UPDATE jobs SET progress=?
    │    3. S3 upload (put_object or multipart, try/finally abort)
    │    4. PostgreSQL: INSERT transcode_results
    │       UPDATE jobs SET status=done
    │
    └─ job.type == "mediainfo":
         1. S3 Chunk 다운로드 → tmpdir
            → logger.debug() per chunk
         2. ffprobe subprocess
            → stdout/stderr: logger.debug()
         3. 결과 파싱 (video/audio 구조화)
         4. PostgreSQL: INSERT mediainfo_results
            UPDATE jobs SET status=done
         (tmpdir 파일 삭제 try/finally)
```

### 6.5 PostgreSQL 스키마

```sql
-- jobs 테이블 (Transcode + MediaInfo 통합)
CREATE TABLE jobs (
    id        UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    job_type  VARCHAR(20) NOT NULL,   -- 'transcode' | 'mediainfo'
    status    VARCHAR(20) NOT NULL DEFAULT 'queued',
              -- queued | processing | done | failed
    progress  FLOAT DEFAULT 0.0,
    input_key VARCHAR(1024) NOT NULL,  -- S3 key only; bucket from S3_INPUT_BUCKET env
    error_msg TEXT,
    created_at  TIMESTAMPTZ DEFAULT NOW(),
    updated_at  TIMESTAMPTZ DEFAULT NOW()
);

-- 트랜스코딩 결과
CREATE TABLE transcode_results (
    job_id        UUID PRIMARY KEY REFERENCES jobs(id),
    output_key    VARCHAR(1024) NOT NULL,  -- S3 key only; bucket from S3_OUTPUT_BUCKET env
    output_s3_uri VARCHAR(2048) NOT NULL,  -- s3://S3_OUTPUT_BUCKET/output_key
    completed_at  TIMESTAMPTZ DEFAULT NOW()
);

-- MediaInfo 결과
CREATE TABLE mediainfo_results (
    job_id       UUID PRIMARY KEY REFERENCES jobs(id),
    video        JSONB,   -- VideoInfo or null
    audio        JSONB,   -- AudioInfo or null
    completed_at TIMESTAMPTZ DEFAULT NOW()
);
```

### 6.5 Pydantic 데이터 모델

```python
# models/transcode.py
class TranscodeRequest(BaseModel):
    input_key: str                 # S3 입력 키 (예: "videos/input.mp4"); bucket = S3_INPUT_BUCKET env
    output_key: str                # S3 출력 키 (예: "outputs/result.mp4"); bucket = S3_OUTPUT_BUCKET env
    output_format: str             # "mp4", "webm", "mkv"
    video_codec: Optional[str] = None   # "libx264", "libvpx-vp9", "libx265"
    audio_codec: Optional[str] = None   # "aac", "libvorbis", "libopus"
    resolution: Optional[str] = None    # "1920x1080", "1280x720"
    video_bitrate: Optional[str] = None # "2000k"
    audio_bitrate: Optional[str] = None # "128k"

class TranscodeJobResponse(BaseModel):
    job_id: str
    status: Literal["queued", "processing", "done", "failed"]
    progress: float = 0.0          # 0.0 ~ 100.0
    queue_position: Optional[int] = None  # 큐 대기 중인 경우 위치 (1-based)
    error: Optional[str] = None
    created_at: datetime
    updated_at: datetime

class TranscodeResult(BaseModel):
    job_id: str
    output_key: str
    output_s3_uri: str             # "s3://S3_OUTPUT_BUCKET/output_key"
    completed_at: datetime

# models/mediainfo.py
class MediaInfoRequest(BaseModel):
    input_key: str                 # S3 키만 지정; bucket = S3_INPUT_BUCKET env

class VideoInfo(BaseModel):
    format: str          # 코덱명, 예: "h264", "vp9", "hevc"
    resolution: str      # "WxH" 형식, 예: "1920x1080"
    bitrate: int         # bps 단위, 예: 4500000
    frame_count: int     # 총 프레임 수 (WebM: duration×fps 계산)
    duration_seconds: float  # ms 포함 소수점, 예: 123.456

class AudioInfo(BaseModel):
    format: str          # 코덱명, 예: "aac", "vorbis", "opus", "mp3"
    channels: int        # 채널 수, 예: 2 (stereo), 6 (5.1)
    bitrate: int         # bps 단위, 예: 128000

class MediaInfoJobResponse(BaseModel):
    job_id: str
    status: Literal["queued", "processing", "done", "failed"]
    queue_position: Optional[int] = None
    error: Optional[str] = None
    created_at: datetime
    updated_at: datetime

class MediaInfoResult(BaseModel):
    job_id: str
    video: Optional[VideoInfo] = None   # 비디오 스트림 없으면 null
    audio: Optional[AudioInfo] = None   # 오디오 스트림 없으면 null
    completed_at: datetime

# 응답 예시 (MP4)
# {
#   "video": {
#     "format": "h264",
#     "resolution": "1920x1080",
#     "bitrate": 4500000,
#     "frame_count": 3600,
#     "duration_seconds": 120.048
#   },
#   "audio": {
#     "format": "aac",
#     "channels": 2,
#     "bitrate": 128000
#   }
# }

# 응답 예시 (WebM)
# {
#   "video": {
#     "format": "vp9",
#     "resolution": "1280x720",
#     "bitrate": 2000000,
#     "frame_count": 1800,        ← nb_frames 없으면 duration(60.0) × fps(30) 계산
#     "duration_seconds": 60.033
#   },
#   "audio": {
#     "format": "opus",
#     "channels": 2,
#     "bitrate": 96000
#   }
# }
```

---

## 7. Convention Prerequisites

### 7.1 Existing Project Conventions

- [x] `CLAUDE.md` 있음
- [ ] Python 프로젝트 구조 미설정
- [ ] `requirements.txt` 미생성
- [ ] `.env` 미생성

### 7.2 Environment Variables Needed (.env)

**서버 설정**

| Variable | Purpose | Default |
|----------|---------|---------|
| `HOST` | 서버 바인딩 주소 | `0.0.0.0` |
| `PORT` | 서버 포트 | `8000` |
| `TMP_DIR` | 임시 파일 저장 경로 | `/tmp/ffmpeg-api` |
| `MAX_CONCURRENT_JOBS` | 최대 동시 트랜스코딩 수 | `3` |
| `MAX_INPUT_SIZE_MB` | S3 입력 파일 크기 제한 | `2000` |

**AWS S3 설정**

| Variable | Purpose | Default |
|----------|---------|---------|
| `AWS_ACCESS_KEY_ID` | AWS 액세스 키 | (IAM Role 권장, 미설정 가능) |
| `AWS_SECRET_ACCESS_KEY` | AWS 시크릿 키 | (IAM Role 권장, 미설정 가능) |
| `AWS_DEFAULT_REGION` | AWS 리전 | `ap-northeast-2` |
| `AWS_SESSION_TOKEN` | 임시 자격증명 토큰 | (선택, STS 사용 시) |
| `S3_ENDPOINT_URL` | S3 호환 엔드포인트 (MinIO 등) | (선택, AWS S3 기본값) |
| `S3_INPUT_BUCKET` | 입력 영상 S3 버킷명 (API 요청에서 bucket 생략, 여기서 결정) | (필수) |
| `S3_OUTPUT_BUCKET` | 트랜스코딩 결과물 S3 버킷명 | (필수) |

**S3 업로드/다운로드 설정**

| Variable | Purpose | Default |
|----------|---------|---------|
| `DOWNLOAD_CHUNK_MB` | S3 Chunk 다운로드 청크 크기 | `8` |
| `MULTIPART_THRESHOLD_MB` | Multipart 업로드 기준 크기 | `50` |
| `MULTIPART_CHUNK_SIZE_MB` | Multipart 업로드 파트 크기 | `8` |

**Task Queue 설정**

| Variable | Purpose | Default |
|----------|---------|---------|
| `QUEUE_WORKERS` | 동시 처리 Worker 수 | `2` |

**PostgreSQL 설정**

| Variable | Purpose | Default |
|----------|---------|---------|
| `DATABASE_URL` | PostgreSQL 연결 문자열 (asyncpg) | `postgresql+asyncpg://user:pass@localhost:5432/ffmpegapi` |

**FFmpeg / GPU 설정**

| Variable | Purpose | Default | 허용값 |
|----------|---------|---------|--------|
| `FFMPEG_PATH` | FFmpeg 실행 파일 경로 | (PATH 자동 탐색) | 절대경로 또는 빈값 |
| `FFMPEG_HW_ACCEL` | 하드웨어 가속 모드 | `none` | `none` / `nvenc` / `amf` / `videotoolbox` |
| `FFMPEG_GPU_FALLBACK_TO_CPU` | GPU 실패 시 CPU 폴백 | `true` | `true` / `false` |

**로그 설정**

| Variable | Purpose | Default | 허용값 |
|----------|---------|---------|--------|
| `LOG_LEVEL` | 로그 레벨 | `INFO` | `DEBUG` / `INFO` / `WARNING` / `ERROR` / `CRITICAL` |
| `LOG_FORMAT` | 로그 포맷 | `text` | `text` / `json` |

### 7.3 Dependencies (requirements.txt)

```
fastapi>=0.110.0
uvicorn[standard]>=0.27.0
pydantic>=2.6.0
pydantic-settings>=2.2.0   # .env 파일 로딩 및 타입 검증
python-dotenv>=1.0.0        # .env 파일 지원
boto3>=1.34.0               # AWS S3 SDK (Chunk 다운로드, Multipart 업로드)
aiofiles>=23.2.1            # 비동기 파일 I/O
python-json-logger>=2.0.7   # JSON 로그 포맷 지원
sqlalchemy[asyncio]>=2.0.0  # SQLAlchemy async ORM
asyncpg>=0.29.0             # PostgreSQL 비동기 드라이버
```

### 7.4 .env 파일 예시

```dotenv
# 서버 설정
HOST=0.0.0.0
PORT=8000
TMP_DIR=/tmp/ffmpeg-api
MAX_CONCURRENT_JOBS=3
MAX_INPUT_SIZE_MB=2000

# Task Queue
QUEUE_WORKERS=2                       # 동시 처리 Worker 수

# AWS S3
AWS_ACCESS_KEY_ID=your-access-key
AWS_SECRET_ACCESS_KEY=your-secret-key
AWS_DEFAULT_REGION=ap-northeast-2
S3_INPUT_BUCKET=your-input-bucket     # 입력 영상 버킷 (API 요청에 bucket 불필요)
S3_OUTPUT_BUCKET=your-output-bucket   # 트랜스코딩 결과 버킷
# S3_ENDPOINT_URL=http://localhost:9000  # MinIO 사용 시 주석 해제

# S3 다운로드 (Chunk)
DOWNLOAD_CHUNK_MB=8                   # S3 Range 다운로드 청크 크기

# S3 업로드 (Multipart)
MULTIPART_THRESHOLD_MB=50             # 이 크기 이상이면 Multipart 업로드
MULTIPART_CHUNK_SIZE_MB=8             # Multipart 파트 크기

# FFmpeg / GPU
FFMPEG_PATH=                          # 비워두면 PATH에서 자동 탐색
FFMPEG_HW_ACCEL=none                  # none | nvenc | amf | videotoolbox
FFMPEG_GPU_FALLBACK_TO_CPU=true

# 로그
LOG_LEVEL=INFO                        # DEBUG | INFO | WARNING | ERROR | CRITICAL
LOG_FORMAT=text                       # text | json
# 참고: FFmpeg 관련 로그는 항상 DEBUG 레벨로 기록됨
#       LOG_LEVEL=DEBUG 설정 시 FFmpeg stdout/stderr 전체 확인 가능

# PostgreSQL
DATABASE_URL=postgresql+asyncpg://user:password@localhost:5432/ffmpegapi
```

---

## 8. Next Steps

1. [ ] Python 3.11+ 환경 확인 및 가상환경 생성
   ```bash
   python3 -m venv venv && source venv/bin/activate
   ```
2. [ ] requirements.txt 작성 및 패키지 설치
   ```bash
   pip install -r requirements.txt
   ```
3. [ ] FFmpeg 설치 확인
   ```bash
   ffmpeg -version && ffprobe -version
   ```
4. [ ] AWS 자격증명 설정 확인
   ```bash
   aws s3 ls s3://your-bucket --region ap-northeast-2
   ```
5. [ ] Design 문서 작성: `/pdca design ffmpeg-rest-api`
6. [ ] API 구현: `/pdca do ffmpeg-rest-api`

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-03-20 | Initial draft (Next.js) | hwpark |
| 0.2 | 2026-03-20 | Tech stack 변경: Python + FastAPI + Uvicorn | hwpark |
| 0.3 | 2026-03-20 | AWS S3 연동 추가: S3 입력, S3 출력 (50MB+ Multipart) | hwpark |
| 0.4 | 2026-03-20 | .env 설정 강화, CPU/GPU 지원, LOG_LEVEL .env 설정 추가 | hwpark |
| 0.5 | 2026-03-20 | Task Queue(asyncio.Queue+Worker), S3 Chunk 다운로드, FFmpeg 로그 DEBUG 기록 추가 | hwpark |
| 0.6 | 2026-03-20 | MediaInfo 응답 스펙 확정: video(format/resolution/bitrate/frame_count/duration_seconds), audio(format/channels/bitrate) | hwpark |
| 0.7 | 2026-03-20 | MediaInfo 비동기화(Queue), 결과 조회 API 추가, Job 상태/결과 PostgreSQL 영속화 | hwpark |
| 0.8 | 2026-03-20 | API 요청에서 S3 bucket 제거 → S3_INPUT_BUCKET / S3_OUTPUT_BUCKET .env 설정으로 통합 | hwpark |
