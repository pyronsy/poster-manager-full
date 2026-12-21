#!/usr/bin/env bash
# Send the app to the server and (re)start it. Run it from your own computer, any folder:
#   deploy/deploy.sh deploy@YOUR-SERVER-IP
# The first time, create deploy/.env on the server (HETZNER.md, step 6). Later runs keep it, and never touch the data.
set -euo pipefail

SERVER="${1:?Usage: deploy/deploy.sh deploy@your-server-address}"
HERE="$(cd "$(dirname "$0")/.." && pwd)"

rsync -az --delete \
  --exclude '.git' --exclude 'data' --exclude 'config' --exclude '__pycache__' --exclude '.pytest_cache' \
  --exclude 'deploy/.env' --exclude '*.zip' \
  "$HERE/" "$SERVER:/opt/poster-manager/app/"

ssh "$SERVER" 'cd /opt/poster-manager/app/deploy \
  && test -f .env || { echo "Missing /opt/poster-manager/app/deploy/.env on the server: copy .env.example to .env and fill it in."; exit 1; } \
  && docker compose up -d --build --remove-orphans \
  && sleep 8 && docker compose ps'
echo "Done. Open https://YOUR-DOMAIN/health: it should say {\"ok\":true}."
