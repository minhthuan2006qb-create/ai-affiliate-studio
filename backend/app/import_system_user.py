"""Import every Page of a Meta business portfolio using a System User token.

Run on the server (the token is typed hidden and never printed or stored):
    docker compose exec api python -m app.import_system_user

A System User belongs to the business portfolio (BM), not to a personal
Facebook account, so the connection survives a personal account lock.
Only the per-Page tokens returned by Meta are stored, encrypted.
Publishing stays off until it is enabled per Page and META_PUBLISHING_ENABLED=true.
"""
from __future__ import annotations

import getpass
import sys

from fastapi import HTTPException

from .facebook_meta import (REQUIRED_PERMISSIONS, _fetch_granted_permissions, _fetch_pages,
                            init_meta_oauth_db, store_connected_pages)
from .facebook_hub import init_hub_db


def import_with_token(token: str) -> dict:
    token = token.strip()
    if len(token) < 50 or any(ch.isspace() for ch in token):
        raise ValueError("Token không hợp lệ (quá ngắn hoặc có khoảng trắng).")
    init_hub_db()
    init_meta_oauth_db()
    granted = _fetch_granted_permissions(token)
    missing = REQUIRED_PERMISSIONS - granted
    if missing:
        raise ValueError("Token thiếu quyền: " + ", ".join(sorted(missing))
                         + ". Tạo lại token và tích đủ các quyền này.")
    pages = _fetch_pages(token)
    if not pages:
        raise ValueError("Token không thấy Page nào. Hãy gán Page cho Người dùng hệ thống trong BM.")
    connected, skipped = store_connected_pages(pages, granted, "system_user")
    return {"connected": connected, "skipped": skipped}


def main() -> int:
    print("Dán token của Người dùng hệ thống rồi bấm Enter (chữ sẽ không hiện ra):", flush=True)
    try:
        token = getpass.getpass("")
    except (EOFError, KeyboardInterrupt):
        print("Đã hủy.")
        return 1
    try:
        result = import_with_token(token)
    except HTTPException as exc:
        print(f"Lỗi: {exc.detail}")
        return 1
    except ValueError as exc:
        print(f"Lỗi: {exc}")
        return 1
    finally:
        token = ""
    print(f"Đã kết nối {len(result['connected'])} Page:")
    for page in result["connected"]:
        print(f"  ✅ {page['name']}")
    for name in result["skipped"]:
        print(f"  ⚠️ {name} (token không có quyền tạo bài trên Page này)")
    print("Chưa tự đăng bài: bật 'Tự đăng' cho từng Page khi đã thử nghiệm xong.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
