"""Per-Page presentation settings: post format, brand colours, Shopee search keyword."""
from __future__ import annotations

import re

from .facebook_hub import connect, init_hub_db, now

DEFAULT_FROM, DEFAULT_TO = "#7c3aed", "#db2777"
HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


def ensure_page_profile_schema() -> None:
    init_hub_db()
    with connect() as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS fb_page_profile (
          page_id TEXT PRIMARY KEY REFERENCES fb_pages(id) ON DELETE CASCADE,
          post_format TEXT NOT NULL DEFAULT 'photo',
          brand_from TEXT NOT NULL DEFAULT '#7c3aed',
          brand_to TEXT NOT NULL DEFAULT '#db2777',
          avatar_slug TEXT NOT NULL DEFAULT '',
          shopee_keyword TEXT NOT NULL DEFAULT '',
          shopee_enabled INTEGER NOT NULL DEFAULT 0,
          hashtags TEXT NOT NULL DEFAULT '',
          updated_at TEXT NOT NULL
        )""")


def get_profile(conn, page_id: str) -> dict:
    row = conn.execute("SELECT * FROM fb_page_profile WHERE page_id=?", (page_id,)).fetchone()
    if row is None:
        return {"page_id": page_id, "post_format": "photo", "brand_from": DEFAULT_FROM,
                "brand_to": DEFAULT_TO, "avatar_slug": "", "shopee_keyword": "",
                "shopee_enabled": 0, "hashtags": ""}
    return dict(row)


def set_profile(page_id: str, **fields) -> None:
    ensure_page_profile_schema()
    allowed = {"post_format", "brand_from", "brand_to", "avatar_slug", "shopee_keyword",
               "shopee_enabled", "hashtags"}
    unknown = set(fields) - allowed
    if unknown:
        raise ValueError(f"Trường không hợp lệ: {', '.join(sorted(unknown))}")
    if fields.get("post_format", "photo") not in ("photo", "link"):
        raise ValueError("post_format phải là 'photo' hoặc 'link'.")
    for key in ("brand_from", "brand_to"):
        if key in fields and not HEX.match(fields[key]):
            raise ValueError(f"{key} phải là mã màu dạng #rrggbb.")
    with connect() as conn:
        conn.execute("INSERT OR IGNORE INTO fb_page_profile(page_id, updated_at) VALUES(?,?)",
                     (page_id, now()))
        for key, value in fields.items():
            conn.execute(f"UPDATE fb_page_profile SET {key}=?, updated_at=? WHERE page_id=?",
                         (value, now(), page_id))
