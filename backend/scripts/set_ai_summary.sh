#!/usr/bin/env bash
# Turn on longer AI summaries for the website: stores the Anthropic API key in .env
# without echoing it. Run from backend/:  bash scripts/set_ai_summary.sh
# Turn off again:                          bash scripts/set_ai_summary.sh off
set -euo pipefail
cd "$(dirname "$0")/.."
[ -f .env ] || { echo "Chưa có .env; chạy scripts/setup_env.sh trước." >&2; exit 1; }
set_line() {
python3 - "$1" "$2" <<'PY'
import re, sys
key, value = sys.argv[1], sys.argv[2]
text = open(".env", encoding="utf-8").read()
line = f"{key}={value}"
if re.search(rf"^{key}=.*$", text, flags=re.M):
    text = re.sub(rf"^{key}=.*$", lambda m: line, text, flags=re.M)
else:
    text = text.rstrip("\n") + "\n" + line + "\n"
open(".env", "w", encoding="utf-8").write(text)
PY
}
if [ "${1:-}" = "off" ]; then
  set_line LONG_SUMMARY_ENABLED false
  echo "Đã tắt tóm tắt dài. Áp dụng: docker compose --profile https up -d"
  exit 0
fi
read -r -s -p "Dán Anthropic API key (chữ sẽ không hiện ra): " KEY; echo
if ! [[ "$KEY" =~ ^sk-ant-[A-Za-z0-9_-]{20,200}$ ]]; then echo "Key không hợp lệ (phải bắt đầu bằng sk-ant-)." >&2; exit 1; fi
set_line ANTHROPIC_API_KEY "$KEY"
set_line LONG_SUMMARY_ENABLED true
grep -q '^LONG_SUMMARY_MODEL=' .env || set_line LONG_SUMMARY_MODEL claude-opus-5-5
grep -q '^LONG_SUMMARY_DAILY_LIMIT=' .env || set_line LONG_SUMMARY_DAILY_LIMIT 40
chmod 600 .env
echo "Đã lưu key (ẩn) và bật tóm tắt dài. Áp dụng: docker compose --profile https up -d --build"
