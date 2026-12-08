#!/usr/bin/env bash
# Start MOSAA for a browser demo: API on :8002 + Vite dev server on :5173.
#
# Why a copied directory: under WSL the Node.js binary may be a Windows build,
# and Windows processes cannot use a \\wsl.localhost\... path as their working
# directory. The script therefore mirrors the frontend into a Windows-visible
# directory (default /mnt/g/mosaa-web) and runs Vite from there. On a plain
# Linux install with a native node, set MOSAA_WEB_DIR=frontend to run in place.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BACKEND_PORT="${MOSAA_API_PORT:-8002}"
FRONTEND_PORT="${MOSAA_WEB_PORT:-5173}"
WEB_DIR="${MOSAA_WEB_DIR:-/mnt/g/mosaa-web}"
PYTHON="${PYTHON:-$REPO_ROOT/venv/bin/python}"

if ! command -v npm >/dev/null 2>&1; then
  echo "npm not found: install Node.js 20+ to run the web UI." >&2
  exit 1
fi

echo "[1/3] backend http://127.0.0.1:${BACKEND_PORT}"
if curl -sf "http://127.0.0.1:${BACKEND_PORT}/api/v1/health" >/dev/null; then
  echo "      already running"
else
  (cd "$REPO_ROOT" && nohup "$PYTHON" -m uvicorn --factory app.main:create_app \
      --host 127.0.0.1 --port "$BACKEND_PORT" >/tmp/mosaa-backend.log 2>&1 &)
  for _ in $(seq 1 30); do
    curl -sf "http://127.0.0.1:${BACKEND_PORT}/api/v1/health" >/dev/null && break
    sleep 0.5
  done
  curl -sf "http://127.0.0.1:${BACKEND_PORT}/api/v1/health" >/dev/null \
    || { echo "backend failed to start; see /tmp/mosaa-backend.log" >&2; exit 1; }
  echo "      started (log: /tmp/mosaa-backend.log)"
fi

echo "[2/3] frontend mirror ${WEB_DIR}"
mkdir -p "$WEB_DIR"
cp -a "$REPO_ROOT"/frontend/src "$WEB_DIR"/
cp -a "$REPO_ROOT"/frontend/public "$WEB_DIR"/ 2>/dev/null || true
cp -a "$REPO_ROOT"/frontend/index.html "$REPO_ROOT"/frontend/package.json \
      "$REPO_ROOT"/frontend/package-lock.json "$REPO_ROOT"/frontend/tsconfig.json \
      "$REPO_ROOT"/frontend/vite.config.ts "$WEB_DIR"/

if [ ! -d "$WEB_DIR/node_modules" ]; then
  echo "      installing dependencies (one-off)"
  (cd "$WEB_DIR" && npm ci --no-audit --no-fund)
fi

echo "[3/3] web http://127.0.0.1:${FRONTEND_PORT}"
echo "      open the URL above; API calls proxy to :${BACKEND_PORT}"
cd "$WEB_DIR"
VITE_API_BASE="http://127.0.0.1:${BACKEND_PORT}" exec npm run dev -- \
  --host 127.0.0.1 --port "$FRONTEND_PORT"
