FROM linuxserver/ffmpeg:8.0.1

# Python 3 및 pip 설치 (linuxserver 이미지는 Ubuntu 기반)
RUN apt-get update && apt-get install -y --no-install-recommends \
    python3 \
    python3-pip \
    python3-venv \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# venv 생성 (시스템 Python 충돌 방지)
RUN python3 -m venv /app/.venv
ENV PATH="/app/.venv/bin:$PATH"

# 의존성 먼저 설치 (레이어 캐시 활용)
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 앱 소스 복사
COPY . .

EXPOSE 8000

ENTRYPOINT ["python", "-m", "uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
