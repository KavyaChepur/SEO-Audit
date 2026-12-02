#!/usr/bin/env bash
# Start the app (backend + web page) and open it in Chrome once the server is ready.
# Usage: ./run.sh [port]      (default port 8000; Ctrl+C stops the server)
set -e
cd "$(dirname "$0")"
PORT="${1:-8000}"
URL="http://127.0.0.1:${PORT}"

source .venv/bin/activate

# Open the browser in the background as soon as /health answers.
(
  for _ in $(seq 1 30); do
    if curl -s "${URL}/health" >/dev/null; then
      if command -v google-chrome >/dev/null; then google-chrome "${URL}" >/dev/null 2>&1
      else xdg-open "${URL}" >/dev/null 2>&1; fi
      exit 0
    fi
    sleep 0.5
  done
  echo "Server did not start; open ${URL} manually."
) &

exec uvicorn seo_audit.api:app --reload --port "${PORT}"
