# Optional local demo packaging. Build/run is performed by the owner, not Codex.
FROM node:24-bookworm-slim AS frontend
WORKDIR /build/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --ignore-scripts --no-audit --no-fund
COPY frontend/ ./
COPY tools/frontend-assets.mjs /build/tools/frontend-assets.mjs
RUN npm run build

FROM python:3.14-slim-bookworm AS runtime
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUTF8=1 \
    HYPOTHESIS_STORAGE_DIRECTORY=/app/.local/contractlab-container/hypothesis \
    PYTHONPATH=/app/backend/src:/app \
    CONTRACTLAB_CONFIG=/app/.local/contractlab-container/config.json
WORKDIR /app
COPY backend/requirements.lock /tmp/requirements.lock
RUN python -m pip install --no-cache-dir --require-hashes --only-binary=:all: -r /tmp/requirements.lock \
    && groupadd --gid 999 contractlab \
    && useradd --uid 999 --gid 999 --no-create-home --home-dir /app contractlab \
    && mkdir -p /app/.local \
    && chown 999:999 /app/.local
COPY backend/src/ /app/backend/src/
COPY backend/migrations/ /app/backend/migrations/
COPY backend/alembic.ini /app/backend/alembic.ini
COPY demo/ /app/demo/
COPY deploy/docker/runtime.py /app/deploy/docker/runtime.py
COPY --from=frontend /build/frontend/dist/ /app/frontend/dist/
USER 999:999
CMD ["python", "-m", "uvicorn", "contractlab.api.app:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
