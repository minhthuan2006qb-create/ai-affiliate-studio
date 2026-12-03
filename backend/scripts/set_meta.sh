#!/usr/bin/env bash
# Store the Meta App ID and App Secret in .env without echoing the secret.
# Run from backend/:  bash scripts/set_meta.sh
set -euo pipefail
cd "$(dirname "$0")/.."
[ -f .env ] || { echo "Chưa có .env; chạy scripts/setup_env.sh trước." >&2; exit 1; }
read -r -p "Dán App ID (chỉ gồm số): " APP_ID
read -r -s -p "Dán App Secret (chữ sẽ không hiện ra): " APP_SECRET; echo
if ! [[ "$APP_ID" =~ ^[0-9]{5,25}$ ]]; then echo "App ID không hợp lệ (phải là dãy số)." >&2; exit 1; fi
if ! [[ "$APP_SECRET" =~ ^[0-9a-fA-F]{20,64}$ ]]; then echo "App Secret không hợp lệ (dãy chữ số và a-f)." >&2; exit 1; fi
python3 - "$APP_ID" "$APP_SECRET" <<'PY'
import re, sys
app_id, secret = sys.argv[1], sys.argv[2]
text = open(".env", encoding="utf-8").read()
for key, value in (("META_APP_ID", app_id), ("META_APP_SECRET", secret)):
    line = f"{key}={value}"
    if re.search(rf"^{key}=.*$", text, flags=re.M):
        text = re.sub(rf"^{key}=.*$", lambda m: line, text, flags=re.M)
    else:
        text = text.rstrip("\n") + "\n" + line + "\n"
open(".env", "w", encoding="utf-8").write(text)
PY
chmod 600 .env
echo "Đã lưu App ID ${APP_ID} và App Secret (ẩn). Khởi động lại để áp dụng:"
echo "  docker compose --profile https up -d"
