# syntax=docker/dockerfile:1
FROM node:24-alpine AS frontend
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json /web/
RUN npm ci
COPY frontend /web/
RUN npm run build

FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    APP_ENV=production \
    MCP_ENABLED=true

RUN useradd --create-home --uid 1000 appuser
WORKDIR /app

# Package metadata and every importable package must be present before install.
COPY pyproject.toml README.md /app/
COPY app /app/app
COPY eval /app/eval
COPY mcp_servers /app/mcp_servers
COPY mosaa_contracts /app/mosaa_contracts
COPY mosaa_core /app/mosaa_core

# Runtime data: policy corpus, plot fixture and the build script for the SQLite DB.
COPY knowledge /app/knowledge
COPY data /app/data
COPY scripts /app/scripts

RUN pip install --upgrade pip \
    && pip install "." \
    && python scripts/build_spatial_db.py \
    && mkdir -p /app/data/local \
    && chown -R appuser:appuser /app

COPY --from=frontend /web/dist /app/frontend/dist

USER appuser
EXPOSE 8000
CMD ["uvicorn", "app.asgi:app", "--host", "0.0.0.0", "--port", "8000"]
