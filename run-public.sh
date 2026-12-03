#!/usr/bin/env bash
# Run DressMe on this Mac and share it through a free Cloudflare quick tunnel.
# The public https://….trycloudflare.com URL is printed below; it changes each run.
set -euo pipefail
cd "$(dirname "$0")"

if ! grep -qE '^DRESSME_PASSWORD=.+' .env 2>/dev/null && [ -z "${DRESSME_PASSWORD:-}" ]; then
  echo "Refusing to go public without a password."
  echo "Add a line like  DRESSME_PASSWORD=pick-something-long  to .env, then run this again."
  exit 1
fi

PORT="${PORT:-8000}"
.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port "$PORT" &
SERVER=$!
trap 'kill $SERVER 2>/dev/null' EXIT

echo "Starting tunnel… look for the https://*.trycloudflare.com link below."
echo "Log in with any username and your DRESSME_PASSWORD. Press Ctrl+C to stop."
cloudflared tunnel --no-autoupdate --url "http://127.0.0.1:$PORT"
