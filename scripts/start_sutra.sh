#!/usr/bin/env bash
set -euo pipefail

PORT="${PORT:-8000}"
HOST="${HOST:-127.0.0.1}"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --port) PORT="$2"; shift 2 ;;
    --host) HOST="$2"; shift 2 ;;
    -h|--help)
      echo "Usage: ./scripts/start_sutra.sh [--host 127.0.0.1] [--port 8000]"
      exit 0
      ;;
    *) echo "Unknown option: $1" >&2; exit 1 ;;
  esac
done

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "${REPO_ROOT}"

PYTHON_BIN="./venv/bin/python"
if [[ ! -x "${PYTHON_BIN}" ]]; then
  PYTHON_BIN="python3"
fi

if "${PYTHON_BIN}" -c "import socket; s=socket.socket(); rc=s.connect_ex(('${HOST}', ${PORT})); s.close(); raise SystemExit(0 if rc==0 else 1)" 2>/dev/null; then
  echo "ERROR: Port ${PORT} on ${HOST} is already in use." >&2
  echo "Refusing to stop unrelated processes. Re-run with: ./scripts/start_sutra.sh --port 8001" >&2
  exit 1
fi

echo "Starting SŪTRA on http://${HOST}:${PORT} ..."
exec "${PYTHON_BIN}" -m uvicorn api.main:app --host "${HOST}" --port "${PORT}"
