#!/usr/bin/env bash
# Start RoktoLoop locally: API on :8000 (with the QDPA worker) and the website on :5173.
# Press Ctrl+C to stop both. Nothing here is public.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
mkdir -p "$ROOT/logs"
cd "$ROOT/backend" && source .venv/bin/activate
uvicorn app.main:app --host 127.0.0.1 --port 8000 > "$ROOT/logs/api.log" 2>&1 &
API=$!
trap 'kill $API 2>/dev/null' EXIT
echo "API:      http://127.0.0.1:8000/api/docs   (log: logs/api.log)"
cd "$ROOT/frontend"
echo "Website:  http://localhost:5173"
npx vite --host 127.0.0.1
