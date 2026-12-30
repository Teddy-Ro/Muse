FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 WAVE_HOST=0.0.0.0 WAVE_DATA=/data
WORKDIR /srv/wave
COPY requirements.txt .
RUN apt-get update && apt-get install -y --no-install-recommends rclone ca-certificates && rm -rf /var/lib/apt/lists/* \
    && pip install --no-cache-dir -r requirements.txt && useradd -r -u 10001 wave && mkdir -p /data && chown wave /data
COPY app.py library.py engine.py ./
COPY muse/ muse/
COPY static/ static/
COPY samples/ samples/
USER wave
EXPOSE 8765
CMD ["python", "app.py"]
