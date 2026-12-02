#!/usr/bin/env bash
# Run EvalLab backend (:8080) + frontend (:3030) together in one shell.
# Waits for the API to be healthy before starting the frontend so the first
# page load doesn't race a still-booting backend. Ctrl+C stops both.
# Usage:  bash dev.sh   (from the repo root, in Git Bash)
set -e
cd "$(dirname "$0")"

cleanup() { echo; echo "Stopping..."; kill 0 2>/dev/null; }
trap cleanup EXIT INT TERM

echo "Starting backend on http://localhost:8080 ..."
( cd apps/api && python -m uv run uvicorn src.main:app --host 0.0.0.0 --port 8080 --reload ) &

echo -n "Waiting for backend to be healthy"
for i in $(seq 1 60); do
  if curl -s -m 2 -o /dev/null http://localhost:8080/api/v1/health; then
    echo " ok"
    break
  fi
  echo -n "."
  sleep 1
done

echo "Starting frontend on http://localhost:3030 ..."
( cd apps/web && pnpm dev ) &

wait
