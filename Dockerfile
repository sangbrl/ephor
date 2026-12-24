# Stage 1: Frontend assets (100% local/offline, zero external CDN)
FROM node:22-alpine AS frontend-builder
WORKDIR /build/frontend
COPY frontend/ ./
# Keep precompiled offline app.min.css; optionally run Tailwind build if node_modules provided

# Stage 2: Runtime (Python 3.12-slim, non-root user ephor)
FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DEMO_MODE=false \
    EPHOR_PORT=8000

RUN groupadd --system ephor && useradd --system --gid ephor --home /opt/ephor --shell /usr/sbin/nologin ephor

WORKDIR /opt/ephor

COPY requirements.txt pyproject.toml ./
RUN pip install --no-cache-dir -r requirements.txt

COPY backend/ ./backend/
COPY packs/ ./packs/
COPY templates/ ./templates/
COPY instances.example.yaml ./instances.example.yaml
COPY --from=frontend-builder /build/frontend/ ./frontend/

RUN pip install --no-cache-dir --no-deps . \
    && chown -R ephor:ephor /opt/ephor

USER ephor

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD python3 -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=3)"

CMD ["uvicorn", "backend.app:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "2"]
