import asyncio
import json
import logging
import re
import shutil
from typing import Callable, Optional

from config import settings

logger = logging.getLogger(__name__)

# GPU 코덱 매핑: (hw_accel, cpu_codec) → gpu_codec
GPU_CODEC_MAP: dict[str, dict[str, str]] = {
    "nvenc": {
        "libx264": "h264_nvenc",
        "libx265": "hevc_nvenc",
    },
    "amf": {
        "libx264": "h264_amf",
        "libx265": "hevc_amf",
    },
    "videotoolbox": {
        "libx264": "h264_videotoolbox",
        "libx265": "hevc_videotoolbox",
    },
}

PROGRESS_RE = re.compile(r"time=(\d+):(\d+):(\d+(?:\.\d+)?)")


def _ffmpeg_bin() -> str:
    if settings.FFMPEG_PATH:
        return settings.FFMPEG_PATH
    path = shutil.which("ffmpeg")
    if not path:
        raise RuntimeError("ffmpeg not found in PATH")
    return path


def _ffprobe_bin() -> str:
    path = shutil.which("ffprobe")
    if not path:
        raise RuntimeError("ffprobe not found in PATH")
    return path


def resolve_video_codec(requested: Optional[str]) -> str:
    """GPU 가속 설정에 따라 실제 사용할 비디오 코덱을 결정한다."""
    codec = requested or "libx264"
    hw = settings.FFMPEG_HW_ACCEL
    if hw != "none":
        mapped = GPU_CODEC_MAP.get(hw, {}).get(codec)
        if mapped:
            return mapped
        if settings.FFMPEG_GPU_FALLBACK_TO_CPU:
            logger.warning(
                f"GPU codec not found for hw={hw} codec={codec}, falling back to CPU"
            )
            return codec
        raise ValueError(f"No GPU codec mapping for hw={hw} codec={codec}")
    return codec


def _parse_progress(line: str, total_duration: float) -> Optional[float]:
    """FFmpeg stderr 한 줄에서 현재 처리 시간을 추출해 진행률(%)을 반환한다."""
    m = PROGRESS_RE.search(line)
    if m and total_duration > 0:
        h = int(m.group(1))
        mi = int(m.group(2))
        s = float(m.group(3))
        current = h * 3600 + mi * 60 + s
        return min(round(current / total_duration * 100, 1), 100.0)
    return None


async def get_duration(file_path: str) -> float:
    """ffprobe로 파일의 총 재생 시간(초)을 반환한다."""
    cmd = [
        _ffprobe_bin(),
        "-v", "error",
        "-show_entries", "format=duration",
        "-of", "json",
        file_path,
    ]
    proc = await asyncio.create_subprocess_exec(
        *cmd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    stdout, _ = await proc.communicate()
    try:
        data = json.loads(stdout)
        return float(data["format"]["duration"])
    except (KeyError, ValueError):
        return 0.0


async def transcode(
    input_path: str,
    output_path: str,
    params: dict,
    on_progress: Optional[Callable[[float], None]] = None,
) -> None:
    """FFmpeg로 트랜스코딩을 실행한다. stderr를 실시간 DEBUG 로깅하고 진행률을 콜백으로 전달한다."""
    video_codec = resolve_video_codec(params.get("video_codec"))
    total_duration = await get_duration(input_path)

    cmd = [_ffmpeg_bin(), "-y", "-i", input_path, "-c:v", video_codec]

    if params.get("audio_codec"):
        cmd += ["-c:a", params["audio_codec"]]
    if params.get("resolution"):
        height = params["resolution"].split("x")[-1]
        cmd += ["-vf", f"scale=-2:{height}"]
    if params.get("video_bitrate"):
        cmd += ["-b:v", params["video_bitrate"]]
    if params.get("audio_bitrate"):
        cmd += ["-b:a", params["audio_bitrate"]]

    cmd.append(output_path)
    logger.debug(f"FFmpeg command: {' '.join(cmd)}")

    proc = await asyncio.create_subprocess_exec(
        *cmd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )

    async def _read_stderr():
        assert proc.stderr
        async for raw_line in proc.stderr:
            line = raw_line.decode(errors="replace").rstrip()
            logger.debug(f"[ffmpeg] {line}")
            if on_progress and total_duration > 0:
                pct = _parse_progress(line, total_duration)
                if pct is not None:
                    on_progress(pct)

    await asyncio.gather(_read_stderr(), proc.wait())

    if proc.returncode != 0:
        raise RuntimeError(f"FFmpeg exited with code {proc.returncode}")


async def probe(file_path: str) -> dict:
    """ffprobe로 미디어 스트림 정보를 JSON으로 추출한다."""
    cmd = [
        _ffprobe_bin(),
        "-v", "quiet",
        "-print_format", "json",
        "-show_streams",
        "-show_format",
        file_path,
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
        raise RuntimeError(f"ffprobe failed: {stderr.decode(errors='replace')}")

    return json.loads(stdout)


def parse_mediainfo(probe_result: dict) -> tuple[Optional[dict], Optional[dict]]:
    """ffprobe JSON 결과를 VideoInfo / AudioInfo dict로 변환한다."""
    streams = probe_result.get("streams", [])
    fmt = probe_result.get("format", {})
    video_info: Optional[dict] = None
    audio_info: Optional[dict] = None

    for stream in streams:
        codec_type = stream.get("codec_type")

        if codec_type == "video" and video_info is None:
            duration = float(stream.get("duration") or fmt.get("duration") or 0)

            # frame_count: nb_frames 우선, 없으면 duration × r_frame_rate
            nb_frames = stream.get("nb_frames")
            if nb_frames and str(nb_frames) not in ("N/A", ""):
                frame_count = int(nb_frames)
            else:
                r_fps_str = stream.get("r_frame_rate", "0/1")
                try:
                    num, den = map(int, r_fps_str.split("/"))
                    fps = num / den if den else 0
                except (ValueError, ZeroDivisionError):
                    fps = 0
                frame_count = int(duration * fps)

            # bitrate: 스트림 우선, 없으면 포맷 전체
            bitrate_str = stream.get("bit_rate") or fmt.get("bit_rate") or "0"
            try:
                bitrate = int(bitrate_str)
            except ValueError:
                bitrate = 0

            video_info = {
                "format": stream.get("codec_name", "unknown"),
                "resolution": f"{stream.get('width', 0)}x{stream.get('height', 0)}",
                "bitrate": bitrate,
                "frame_count": frame_count,
                "duration_seconds": round(duration, 3),
            }

        elif codec_type == "audio" and audio_info is None:
            bitrate_str = stream.get("bit_rate") or "0"
            try:
                bitrate = int(bitrate_str)
            except ValueError:
                bitrate = 0

            audio_info = {
                "format": stream.get("codec_name", "unknown"),
                "channels": stream.get("channels", 0),
                "bitrate": bitrate,
            }

    return video_info, audio_info
