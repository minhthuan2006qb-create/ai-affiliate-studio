#!/usr/bin/env bash
# Store the Shopee Affiliate Open API App ID and Secret in .env without echoing the secret.
# Run from backend/:  bash scripts/set_shopee.sh
set -euo pipefail
cd "$(dirname "$0")/.."
[ -f .env ] || { echo "Chưa có .env; chạy scripts/setup_env.sh trước." >&2; exit 1; }
read -r -p "Dán App ID của Shopee Open API (chỉ gồm số): " APP_ID
read -r -s -p "Dán Secret (chữ sẽ không hiện ra): " SECRET; echo
if ! [[ "$APP_ID" =~ ^[0-9]{3,25}$ ]]; then echo "App ID không hợp lệ (phải là dãy số)." >&2; exit 1; fi
if ! [[ "$SECRET" =~ ^[A-Za-z0-9]{16,128}$ ]]; then echo "Secret không hợp lệ (chỉ gồm chữ và số)." >&2; exit 1; fi
python3 - "$APP_ID" "$SECRET" <<'PY'
import re, sys
app_id, secret = sys.argv[1], sys.argv[2]
text = open(".env", encoding="utf-8").read()
for key, value in (("SHOPEE_AFFILIATE_APP_ID", app_id), ("SHOPEE_AFFILIATE_SECRET", secret)):
    line = f"{key}={value}"
    if re.search(rf"^{key}=.*$", text, flags=re.M):
        text = re.sub(rf"^{key}=.*$", lambda m: line, text, flags=re.M)
    else:
        text = text.rstrip("\n") + "\n" + line + "\n"
open(".env", "w", encoding="utf-8").write(text)
PY
chmod 600 .env
echo "Đã lưu App ID ${APP_ID} và Secret (ẩn). Áp dụng bằng:"
echo "  docker compose up -d"
