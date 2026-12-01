"""Shopee vouchers and sale events shown on the public site.

Everything here is entered by the site owner. Nothing is invented or fetched:
- a voucher must have an expiry date and disappears after it;
- an event (flash sale, mega sale) has a start and end time and disappears after it.
No fake countdowns or "only N left" claims are rendered from this data.
Clicks go through the Hub short links (/go/{code}) so they are counted.
"""
from __future__ import annotations

import re
import uuid
from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator

from .affiliate_tracking import ensure_affiliate_schema
from .facebook_hub import connect, log, now, require_hub_key

router = APIRouter(prefix="/api/facebook-hub/affiliate", tags=["Shopee promotions"],
                   dependencies=[Depends(require_hub_key)])

VN_TZ = timezone(timedelta(hours=7))
VOUCHER_CODE = re.compile(r"^[A-Za-z0-9]{3,30}$")
LOCAL_TIME_FORMAT = "%Y-%m-%dT%H:%M"


def ensure_promotions_schema() -> None:
    ensure_affiliate_schema()
    with connect() as conn:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS fb_vouchers (
          id TEXT PRIMARY KEY,
          badge TEXT NOT NULL,
          title TEXT NOT NULL,
          conditions TEXT NOT NULL DEFAULT '',
          code TEXT NOT NULL DEFAULT '',
          link_code TEXT,
          expires_on TEXT NOT NULL,
          enabled INTEGER NOT NULL DEFAULT 1,
          created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS fb_promo_events (
          id TEXT PRIMARY KEY,
          kind TEXT NOT NULL,
          title TEXT NOT NULL,
          subtitle TEXT NOT NULL DEFAULT '',
          starts_at TEXT NOT NULL,
          ends_at TEXT NOT NULL,
          link_code TEXT,
          enabled INTEGER NOT NULL DEFAULT 1,
          created_at TEXT NOT NULL
        );
        """)


def vn_now() -> datetime:
    return datetime.now(VN_TZ).replace(tzinfo=None)


def _check_link_code(conn, code: str | None) -> str | None:
    if not code:
        return None
    code = code.strip().lower()
    if not conn.execute("SELECT 1 FROM fb_affiliate_links WHERE code=?", (code,)).fetchone():
        raise HTTPException(404, f"Không có link rút gọn '{code}'. Tạo link trước rồi gắn vào.")
    return code


class VoucherCreate(BaseModel):
    badge: str = Field(min_length=1, max_length=12, description="Ví dụ: -50K, -15%, FREESHIP")
    title: str = Field(min_length=2, max_length=60)
    conditions: str = Field(default="", max_length=100)
    code: str = Field(default="", max_length=30)
    link_code: str | None = Field(default=None, max_length=40)
    expires_on: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")

    @field_validator("code")
    @classmethod
    def valid_code(cls, value: str) -> str:
        value = value.strip()
        if value and not VOUCHER_CODE.match(value):
            raise ValueError("Mã giảm giá chỉ gồm chữ và số (3-30 ký tự).")
        return value.upper()

    @field_validator("expires_on")
    @classmethod
    def valid_date(cls, value: str) -> str:
        datetime.strptime(value, "%Y-%m-%d")
        return value


class EventCreate(BaseModel):
    kind: Literal["flash", "event"] = "flash"
    title: str = Field(min_length=2, max_length=80)
    subtitle: str = Field(default="", max_length=120)
    starts_at: str = Field(description="Giờ Việt Nam, dạng YYYY-MM-DDTHH:MM")
    ends_at: str
    link_code: str | None = Field(default=None, max_length=40)

    @field_validator("starts_at", "ends_at")
    @classmethod
    def valid_time(cls, value: str) -> str:
        value = value.strip()[:16]
        datetime.strptime(value, LOCAL_TIME_FORMAT)
        return value


class Toggle(BaseModel):
    enabled: bool


@router.post("/vouchers")
def create_voucher(payload: VoucherCreate):
    ensure_promotions_schema()
    if payload.expires_on < vn_now().date().isoformat():
        raise HTTPException(422, "Ngày hết hạn đã qua.")
    with connect() as conn:
        link_code = _check_link_code(conn, payload.link_code)
        voucher_id = str(uuid.uuid4())
        conn.execute("""INSERT INTO fb_vouchers
          (id,badge,title,conditions,code,link_code,expires_on,enabled,created_at)
          VALUES(?,?,?,?,?,?,?,1,?)""",
          (voucher_id, payload.badge.strip(), payload.title.strip(), payload.conditions.strip(),
           payload.code, link_code, payload.expires_on, now()))
        log(conn, "promo.voucher_created", f"{payload.title.strip()[:60]} · HSD {payload.expires_on}")
    return {"id": voucher_id}


@router.get("/vouchers")
def list_vouchers():
    ensure_promotions_schema()
    today = vn_now().date().isoformat()
    with connect() as conn:
        rows = conn.execute("SELECT * FROM fb_vouchers ORDER BY expires_on DESC, created_at DESC LIMIT 200").fetchall()
    items = []
    for row in rows:
        item = dict(row)
        item["enabled"] = bool(item["enabled"])
        item["expired"] = item["expires_on"] < today
        items.append(item)
    return {"items": items}


@router.patch("/vouchers/{voucher_id}")
def toggle_voucher(voucher_id: str, payload: Toggle):
    ensure_promotions_schema()
    with connect() as conn:
        cur = conn.execute("UPDATE fb_vouchers SET enabled=? WHERE id=?", (int(payload.enabled), voucher_id))
        if not cur.rowcount:
            raise HTTPException(404, "Không tìm thấy mã.")
    return {"ok": True}


@router.delete("/vouchers/{voucher_id}")
def delete_voucher(voucher_id: str):
    ensure_promotions_schema()
    with connect() as conn:
        if not conn.execute("DELETE FROM fb_vouchers WHERE id=?", (voucher_id,)).rowcount:
            raise HTTPException(404, "Không tìm thấy mã.")
    return {"ok": True}


@router.post("/events")
def create_event(payload: EventCreate):
    ensure_promotions_schema()
    if payload.ends_at <= payload.starts_at:
        raise HTTPException(422, "Giờ kết thúc phải sau giờ bắt đầu.")
    if payload.ends_at < vn_now().strftime(LOCAL_TIME_FORMAT):
        raise HTTPException(422, "Sự kiện đã kết thúc.")
    with connect() as conn:
        link_code = _check_link_code(conn, payload.link_code)
        event_id = str(uuid.uuid4())
        conn.execute("""INSERT INTO fb_promo_events
          (id,kind,title,subtitle,starts_at,ends_at,link_code,enabled,created_at)
          VALUES(?,?,?,?,?,?,?,1,?)""",
          (event_id, payload.kind, payload.title.strip(), payload.subtitle.strip(),
           payload.starts_at, payload.ends_at, link_code, now()))
        log(conn, "promo.event_created", f"{payload.title.strip()[:60]} · {payload.starts_at}→{payload.ends_at}")
    return {"id": event_id}


@router.get("/events")
def list_events():
    ensure_promotions_schema()
    current = vn_now().strftime(LOCAL_TIME_FORMAT)
    with connect() as conn:
        rows = conn.execute("SELECT * FROM fb_promo_events ORDER BY starts_at DESC LIMIT 200").fetchall()
    items = []
    for row in rows:
        item = dict(row)
        item["enabled"] = bool(item["enabled"])
        item["finished"] = item["ends_at"] < current
        items.append(item)
    return {"items": items}


@router.patch("/events/{event_id}")
def toggle_event(event_id: str, payload: Toggle):
    ensure_promotions_schema()
    with connect() as conn:
        if not conn.execute("UPDATE fb_promo_events SET enabled=? WHERE id=?",
                            (int(payload.enabled), event_id)).rowcount:
            raise HTTPException(404, "Không tìm thấy sự kiện.")
    return {"ok": True}


@router.delete("/events/{event_id}")
def delete_event(event_id: str):
    ensure_promotions_schema()
    with connect() as conn:
        if not conn.execute("DELETE FROM fb_promo_events WHERE id=?", (event_id,)).rowcount:
            raise HTTPException(404, "Không tìm thấy sự kiện.")
    return {"ok": True}


# ---- read helpers for the public site (no auth) ----

def active_vouchers(limit: int = 8) -> list[dict]:
    ensure_promotions_schema()
    today = vn_now().date().isoformat()
    with connect() as conn:
        rows = conn.execute("""SELECT v.* FROM fb_vouchers v
          LEFT JOIN fb_affiliate_links l ON l.code=v.link_code
          WHERE v.enabled=1 AND v.expires_on>=? AND (v.link_code IS NULL OR l.enabled=1)
          ORDER BY v.expires_on ASC, v.created_at DESC LIMIT ?""", (today, limit)).fetchall()
    return [dict(r) for r in rows]


def active_events(limit: int = 4) -> list[dict]:
    """Running events first, then ones starting within the next 3 days."""
    ensure_promotions_schema()
    current = vn_now()
    now_s = current.strftime(LOCAL_TIME_FORMAT)
    soon = (current + timedelta(days=3)).strftime(LOCAL_TIME_FORMAT)
    with connect() as conn:
        rows = conn.execute("""SELECT e.* FROM fb_promo_events e
          LEFT JOIN fb_affiliate_links l ON l.code=e.link_code
          WHERE e.enabled=1 AND e.ends_at>=? AND e.starts_at<=? AND (e.link_code IS NULL OR l.enabled=1)
          ORDER BY e.starts_at ASC LIMIT ?""", (now_s, soon, limit)).fetchall()
    items = []
    for row in rows:
        item = dict(row)
        item["running"] = item["starts_at"] <= now_s
        items.append(item)
    return items
