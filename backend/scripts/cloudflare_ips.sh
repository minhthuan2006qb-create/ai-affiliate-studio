#!/usr/bin/env bash
# Write the current Cloudflare IP ranges into .env as CLOUDFLARE_IPS, used by
# the Caddyfile to trust the visitor IP that Cloudflare forwards
# (CF-Connecting-IP) only when a request really comes from Cloudflare.
# Run from the backend/ folder:  bash scripts/cloudflare_ips.sh
set -euo pipefail
cd "$(dirname "$0")/.."
[ -f .env ] || { echo "Chưa có .env; chạy scripts/setup_env.sh trước." >&2; exit 1; }

# Fallback copy of Cloudflare's published ranges, used only if download fails.
FALLBACK="173.245.48.0/20 103.21.244.0/22 103.22.200.0/22 103.31.4.0/22 141.101.64.0/18 108.162.192.0/18 190.93.240.0/20 188.114.96.0/20 197.234.240.0/22 198.41.128.0/17 162.158.0.0/15 104.16.0.0/13 104.24.0.0/14 172.64.0.0/13 131.0.72.0/22 2400:cb00::/32 2606:4700::/32 2803:f800::/32 2405:b500::/32 2405:8100::/32 2a06:98c0::/29 2c0f:f248::/32"

fetched=""
for url in https://www.cloudflare.com/ips-v4/ https://www.cloudflare.com/ips-v6/; do
  part=$(curl -fsS --max-time 20 "$url" 2>/dev/null || true)
  fetched="$fetched $part"
done
# Keep only tokens that look like CIDR ranges.
ranges=$(echo "$fetched" | tr -s ' \n\r\t' '\n' | { grep -E '^[0-9a-fA-F:.]+/[0-9]{1,3}$' || true; } | tr '\n' ' ' | sed 's/ $//')
if [ "$(echo "$ranges" | wc -w)" -lt 10 ]; then
  echo "Không tải được danh sách IP Cloudflare; dùng danh sách dự phòng." >&2
  ranges="$FALLBACK"
fi

python3 - "$ranges" <<'PY'
import re, sys
value = sys.argv[1]
text = open(".env", encoding="utf-8").read()
line = f"CLOUDFLARE_IPS={value}"
if re.search(r"^CLOUDFLARE_IPS=.*$", text, flags=re.M):
    text = re.sub(r"^CLOUDFLARE_IPS=.*$", lambda m: line, text, flags=re.M)
else:
    text = text.rstrip("\n") + "\n" + line + "\n"
open(".env", "w", encoding="utf-8").write(text)
PY
echo "Đã ghi $(echo "$ranges" | wc -w) dải IP Cloudflare vào .env"
