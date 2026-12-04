"""Photo posts (image + text, no link), scheduled ahead on Facebook itself.

For Pages whose post_format is 'photo':
- queued slots planned 20 minutes to SCHEDULE_AHEAD_HOURS ahead are sent to Facebook as
  *scheduled* photo posts (published=false + scheduled_publish_time). They then appear
  in Meta Business Suite > Planner, where the owner can see, edit or delete them;
- a scheduled post is deleted on Facebook again if its article is no longer approved,
  its text changed, or the Page's auto-publish / schedule was turned off;
- slots whose time already passed without being sent are marked 'missed' (never
  posted late, never posted twice).
Same gates as link posts: META_PUBLISHING_ENABLED=true, Page enabled, auto_publish on,
schedule on, Page token connected. A send with an unclear result is marked 'unknown'
and never retried automatically.
"""
from __future__ import annotations

import json
import os
import re
import uuid
from datetime import datetime, timedelta, timezone

import httpx

from .facebook_hub import connect, log, now

SCHEDULE_AHEAD_HOURS = int(os.getenv("FB_SCHEDULE_AHEAD_HOURS", "48"))
MIN_LEAD_MINUTES = 20
URL_RE = re.compile(r"https?://\S+|www\.\S+", re.I)


def publishing_enabled() -> bool:
    return os.getenv("META_PUBLISHING_ENABLED", "").strip().lower() in {"1", "true", "yes"}


def ensure_photo_schema() -> None:
    from .facebook_publisher import init_publisher_db
    from .page_profile import ensure_page_profile_schema
    init_publisher_db()
    ensure_page_profile_schema()
    with connect() as conn:
        cols = {row[1] for row in conn.execute("PRAGMA table_info(fb_publish_schedule)")}
        if "post_kind" not in cols:
            conn.execute("ALTER TABLE fb_publish_schedule ADD COLUMN post_kind TEXT NOT NULL DEFAULT ''")


def build_caption(item: dict, hashtags: str = "") -> str:
    """Title, short summary, source credit. Links are removed (photo posts carry none)."""
    from .public_site import public_body
    body = URL_RE.sub("", public_body(item["body"] or "")).strip()
    parts = [item["title"].strip(), body]
    source = (item.get("source_name") or "").strip()
    if source:
        parts.append(f"Nguồn: {source}")
    parts.append("👉 Xem thêm tin tóm tắt và ưu đãi: trang web ở phần Giới thiệu của Page.")
    if hashtags.strip():
        parts.append(hashtags.strip())
    return "\n\n".join(p for p in parts if p)


def render_for(item: dict, profile: dict) -> bytes:
    from .post_card import render_post_card
    from .public_site import public_base_url, public_body
    domain = public_base_url().removeprefix("https://") or "tomtattin.id.vn"
    return render_post_card(item["title"], public_body(item["body"] or ""), item["page_name"],
                            (item.get("source_name") or "báo chính thống").strip(), domain,
                            profile["brand_from"], profile["brand_to"], profile["avatar_slug"])


def _rows(conn, where: str, params: tuple) -> list[dict]:
    rows = conn.execute(f"""
      SELECT q.*, d.title, d.body, d.source_url, d.source_name, d.review_status,
             d.page_id AS draft_page_id, p.name AS page_name, p.meta_page_id, p.enabled AS page_enabled,
             p.auto_publish, p.connection_status, t.meta_page_id AS token_meta_page_id,
             t.token_ciphertext, COALESCE(ss.enabled,0) AS schedule_enabled
      FROM fb_publish_schedule q
      JOIN fb_drafts d ON d.id=q.draft_id
      JOIN fb_pages p ON p.id=q.page_id
      JOIN fb_page_profile pp ON pp.page_id=q.page_id AND pp.post_format='photo'
      LEFT JOIN fb_meta_page_tokens t ON t.page_id=p.id
      LEFT JOIN fb_page_schedule_settings ss ON ss.page_id=p.id
      WHERE {where} ORDER BY q.planned_at""", params).fetchall()
    return [dict(r) for r in rows]


def _gates_open(item: dict) -> bool:
    return bool(item["page_enabled"] and item["auto_publish"] and item["schedule_enabled"]
                and item["connection_status"] == "connected" and item["meta_page_id"]
                and item["token_meta_page_id"] == item["meta_page_id"] and item["token_ciphertext"])


def _content_ok(conn, item: dict, check_duplicate: bool = True) -> str | None:
    from .duplicate_guard import find_duplicate
    from .facebook_scheduler import draft_content_hash
    if item["review_status"] != "approved" or item["draft_page_id"] != item["page_id"]:
        return "Bản nháp không còn được duyệt."
    if not item["content_hash"] or draft_content_hash(item) != item["content_hash"]:
        return "Nội dung đã thay đổi sau khi xếp lịch."
    if check_duplicate and find_duplicate(conn, item["page_id"], item["title"], item["body"], item["source_url"],
                      exclude_draft_id=item["draft_id"]):
        return "Có khả năng trùng bài đã đăng."
    return None


def _graph(client, method: str, path: str, token: str, data=None, files=None):
    from .facebook_meta import GRAPH_BASE
    response = client.request(method, f"{GRAPH_BASE}/{path}",
                              data={**(data or {}), "access_token": token}, files=files)
    try:
        body = response.json()
    except ValueError:
        body = {}
    if response.status_code >= 400 or (isinstance(body, dict) and body.get("error")):
        err = body.get("error", {}) if isinstance(body, dict) else {}
        raise RuntimeError((err.get("message") or f"HTTP {response.status_code}")[:300])
    return body


def _cancel_on_facebook(client, item: dict, reason: str) -> str:
    from .facebook_meta import decrypt_token
    post_id = item["published_post_id"]
    try:
        if post_id and item["token_ciphertext"]:
            _graph(client, "DELETE", post_id, decrypt_token(item["token_ciphertext"]))
        state, note = "cancelled", reason
    except Exception as exc:  # noqa: BLE001 - message only, never the token
        state, note = "cancel_failed", f"{reason} Xóa trên Facebook lỗi: {str(exc)[:200]}"
    with connect() as conn:
        conn.execute("UPDATE fb_publish_schedule SET state=?, publish_error=?, updated_at=? WHERE id=?",
                     (state, note[:500], now(), item["id"]))
        log(conn, "meta.photo_schedule_cancelled", f"{item['id']}: {note[:200]}",
            "warning" if state == "cancel_failed" else "info")
    return state


def sync_photo_posts(client: httpx.Client | None = None, ahead_hours: int | None = None) -> dict:
    """One pass: cancel stale Facebook schedules, mark finished/missed slots, send new ones."""
    from .facebook_meta import decrypt_token
    from .page_profile import get_profile
    ensure_photo_schema()
    ahead = SCHEDULE_AHEAD_HOURS if ahead_hours is None else ahead_hours
    stamp = datetime.now(timezone.utc)
    summary = {"scheduled": 0, "cancelled": 0, "missed": 0, "published": 0, "failed": 0,
               "disabled": not publishing_enabled()}
    own = client is None
    client = client or httpx.Client(timeout=60.0, follow_redirects=False)
    try:
        # 1. Facebook-scheduled posts whose time has passed are live now.
        with connect() as conn:
            summary["published"] = conn.execute("""UPDATE fb_publish_schedule SET state='published', updated_at=?
              WHERE state='fb_scheduled' AND planned_at<=?""", (now(), stamp.isoformat())).rowcount
            future = _rows(conn, "q.state='fb_scheduled' AND q.planned_at>?", (stamp.isoformat(),))
        # 2. Withdraw future posts that should no longer go out (deleting is always allowed).
        for item in future:
            with connect() as conn:
                problem = _content_ok(conn, item, check_duplicate=False)
            if not _gates_open(item):
                problem = "Page đã tắt tự đăng/lịch hoặc mất kết nối."
            if problem:
                summary["cancelled"] += int(_cancel_on_facebook(client, item, problem) == "cancelled")
        # 3. Slots that passed without being sent are not posted late.
        with connect() as conn:
            for item in _rows(conn, "q.state IN ('queued','ready') AND q.planned_at<=?",
                              ((stamp + timedelta(minutes=MIN_LEAD_MINUTES)).isoformat(),)):
                conn.execute("""UPDATE fb_publish_schedule SET state='missed', publish_error=?, updated_at=?
                  WHERE id=? AND state IN ('queued','ready')""",
                  ("Chưa kịp lên lịch trước trên Facebook; không đăng muộn.", now(), item["id"]))
                summary["missed"] += 1
        if not publishing_enabled():
            return summary
        # 4. Send new slots as scheduled photo posts.
        with connect() as conn:
            pending = _rows(conn, "q.state='queued' AND q.planned_at>? AND q.planned_at<=?",
                            ((stamp + timedelta(minutes=MIN_LEAD_MINUTES)).isoformat(),
                             (stamp + timedelta(hours=ahead)).isoformat()))
        for item in pending:
            if not _gates_open(item):
                continue
            with connect() as conn:
                conn.execute("BEGIN IMMEDIATE")
                problem = _content_ok(conn, item)
                if problem:
                    conn.execute("""UPDATE fb_publish_schedule SET state='blocked', publish_error=?, updated_at=?
                      WHERE id=? AND state='queued'""", (problem, now(), item["id"]))
                    continue
                attempt = str(uuid.uuid4())
                claimed = conn.execute("""UPDATE fb_publish_schedule SET state='publishing', post_kind='photo',
                  publish_attempt_id=?, publish_attempted_at=?, publish_error=NULL, updated_at=?
                  WHERE id=? AND state='queued'""", (attempt, now(), now(), item["id"])).rowcount
                profile = get_profile(conn, item["page_id"])
            if not claimed:
                continue
            result_state, post_id, error = "unknown", None, None
            try:
                image = render_for(item, profile)
                planned = int(datetime.fromisoformat(item["planned_at"]).timestamp())
                body = _graph(client, "POST", f"{item['meta_page_id']}/photos",
                              decrypt_token(item["token_ciphertext"]),
                              data={"caption": build_caption(item, profile["hashtags"]),
                                    "published": "false", "scheduled_publish_time": str(planned),
                                    "unpublished_content_type": "SCHEDULED"},
                              files={"source": ("post.png", image, "image/png")})
                post_id = (body.get("post_id") or body.get("id")) if isinstance(body, dict) else None
                result_state = "fb_scheduled" if post_id else "unknown"
                if not post_id:
                    error = "Meta không trả về mã bài; kiểm tra Lịch đăng trong Business Suite."
            except (httpx.TimeoutException, httpx.TransportError):
                error = "Kết quả gửi không xác định; kiểm tra Lịch đăng trong Business Suite."
            except Exception as exc:  # noqa: BLE001
                result_state, error = "failed", str(exc)[:300]
            with connect() as conn:
                conn.execute("""UPDATE fb_publish_schedule SET state=?, published_post_id=?, publish_error=?,
                  updated_at=? WHERE id=? AND publish_attempt_id=?""",
                  (result_state, post_id, error, now(), item["id"], attempt))
                log(conn, f"meta.photo_{result_state}", f"{item['id']}: {post_id or error}",
                    "info" if result_state == "fb_scheduled" else "warning")
            summary["scheduled" if result_state == "fb_scheduled" else "failed"] += 1
    finally:
        if own:
            client.close()
    return summary


def cancel_all_future(reason: str = "Dừng khẩn cấp.") -> int:
    """Delete every not-yet-published scheduled photo post on Facebook."""
    ensure_photo_schema()
    with connect() as conn:
        future = _rows(conn, "q.state='fb_scheduled' AND q.planned_at>?",
                       (datetime.now(timezone.utc).isoformat(),))
    with httpx.Client(timeout=30.0, follow_redirects=False) as client:
        return sum(int(_cancel_on_facebook(client, item, reason) == "cancelled") for item in future)


def main() -> None:
    print(json.dumps(sync_photo_posts(), ensure_ascii=False))


if __name__ == "__main__":
    main()
