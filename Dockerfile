# Runs the whole app (web UI + API + background parsing) as one long-running service.
FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends libreoffice-writer antiword \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
ENV PORT=8000 UPLOAD_DIR=/data/uploads COOKIE_SECURE=1
VOLUME /data
# ONE worker with several threads: parsing runs in this process' worker pool
CMD ["sh", "-c", "gunicorn -w 1 --threads 8 --timeout 300 -b 0.0.0.0:${PORT} app:app"]
