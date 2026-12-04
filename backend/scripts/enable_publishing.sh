#!/usr/bin/env bash
# Turn the global Facebook publishing switch on (or off with: bash scripts/enable_publishing.sh off).
# Pages still only post when their own auto_publish is on.
set -euo pipefail
cd "$(dirname "$0")/.."
[ -f .env ] || { echo "Chưa có .env." >&2; exit 1; }
VALUE=true; [ "${1:-on}" = "off" ] && VALUE=false
if grep -q '^META_PUBLISHING_ENABLED=' .env; then
  sed -i "s/^META_PUBLISHING_ENABLED=.*/META_PUBLISHING_ENABLED=${VALUE}/" .env
else
  printf '\nMETA_PUBLISHING_ENABLED=%s\n' "$VALUE" >> .env
fi
chmod 600 .env
docker compose up -d
echo "META_PUBLISHING_ENABLED=${VALUE} (đã khởi động lại)."
