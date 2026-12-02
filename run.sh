#!/usr/bin/env bash
# Start the app (backend + web page) and open it in Chrome once the server is ready.
# Usage: ./run.sh [port]      (default port 8000; Ctrl+C stops the server)
set -e
cd "$(dirname "$0")"
PORT="${1:-8000}"
URL="http://127.0.0.1:${PORT}"

source .venv/bin/activate

# A server paused with Ctrl+Z keeps the port but never answers: the page then loads forever.
if (ss -ltn 2>/dev/null || netstat -ltn 2>/dev/null) | grep -q ":${PORT} "; then
  echo "Port ${PORT} is already in use (often an old server paused with Ctrl+Z)."
  echo "Stop it with:  pkill -f 'uvicorn seo_audit.api:app'   or use another port:  ./run.sh 8001"
  exit 1
fi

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
