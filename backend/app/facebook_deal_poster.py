"""Website intro posts: the few link posts a Page may make each month.

Facebook limits how many link posts a Page may make each month (LINK_POSTS_PER_MONTH),
so they are spent on introducing the website itself: busy people can read short
summaries of news from mainstream papers, each with its source and a link to the
original article, plus a corner with Shopee vouchers.
- planned on DEAL_DAYS of each month at DEAL_TIME (Vietnam time, morning commute),
  scheduled ahead on Facebook (visible in Business Suite > Planner);
- the text rotates between a few hand-written versions so the Page never repeats itself;
- facts in it come from the data: newspaper names from recently published articles,
  the number of vouchers only when there are some;
- same gates as other posts; withdrawn on Facebook if the Page's auto-publish is turned off.
"""
from __future__ import annotations

import os
import uuid
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

import httpx

from .facebook_hub import connect, log, now

VN = ZoneInfo("Asia/Ho_Chi_Minh")
DEAL_DAYS = (5, 20)
DEAL_TIME = time(7, 30)
LINK_POSTS_PER_MONTH = int(os.getenv("FB_LINK_POSTS_PER_MONTH", "2"))


def ensure_deal_schema() -> None:
    from .facebook_photo_poster import ensure_photo_schema
    from .product_matcher import ensure_matcher_schema
    ensure_photo_schema()
    ensure_matcher_schema()
    with connect() as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS fb_deal_posts (
          id TEXT PRIMARY KEY,
          page_id TEXT NOT NULL REFERENCES fb_pages(id) ON DELETE CASCADE,
          slot_key TEXT NOT NULL,
          planned_at TEXT NOT NULL,
          state TEXT NOT NULL,
          post_id TEXT,
          error TEXT,
          created_at TEXT NOT NULL,
          UNIQUE(page_id, slot_key))""")


INTRO_TEMPLATES = (
    ("📰 Đi làm, đi học bận rộn nhưng vẫn muốn nắm tin tức mỗi ngày?\n"
     "Đừng lo, đã có {domain}!\n\n"
     "✅ Chỉ lấy tin từ báo chính thống: {papers}\n"
     "✅ Tóm tắt phần trọng tâm, đọc khoảng 1 phút là nắm được\n"
     "✅ Bài nào cũng ghi nguồn, có link bài gốc để bạn đọc kỹ hơn\n"
     "🎟️ {deals}\n\n"
     "👉 Lưu lại {domain} để đọc tin nhanh mỗi ngày nhé!"),
    ("⏱️ Không có thời gian đọc hết những bài báo dài?\n\n"
     "{domain} đọc giúp bạn: lấy tin từ {papers}, rồi tóm lại những ý chính "
     "để bạn lướt nhanh trên đường đi làm, đi học hay lúc nghỉ trưa.\n\n"
     "📌 Luôn ghi rõ nguồn và có link về bài gốc\n"
     "🎟️ {deals}\n\n"
     "👉 Ghé {domain} ngay hôm nay!"),
    ("☕ Sáng vội đi làm, trưa nghỉ ngắn, tối thì mệt… đọc tin lúc nào?\n\n"
     "Thử {domain} nhé: tin tức từ {papers} được tóm tắt gọn, "
     "đọc nhanh mà vẫn nắm được trọng tâm.\n\n"
     "🔗 Mỗi bài đều có nguồn và link bài gốc\n"
     "🎟️ {deals}\n\n"
     "👉 Mở {domain} bất cứ khi nào bạn rảnh vài phút!"),
)
INTRO_HASHTAGS = "#tomtattin #tintuc #tinnhanh"


def _papers(conn) -> str:
    """Newspaper names of recently published summaries (real sources only)."""
    since = (datetime.now(timezone.utc) - timedelta(days=30)).isoformat()
    rows = conn.execute("""SELECT TRIM(source_name) AS name, COUNT(*) AS n FROM fb_drafts
      WHERE review_status='approved' AND TRIM(COALESCE(source_name,''))!='' AND updated_at>=?
      GROUP BY TRIM(source_name) ORDER BY n DESC LIMIT 4""", (since,)).fetchall()
    names = [r["name"] for r in rows]
    return ", ".join(names) + "…" if names else "các báo chính thống"


def build_deal_message(conn, page_id: str, when: datetime, variant: int = 0) -> str:
    """Intro post for the website (kept under its old name: same slots and cap)."""
    from .promotions import active_vouchers
    from .public_site import public_base_url
    domain = public_base_url().removeprefix("https://").removeprefix("http://") or "tomtattin.id.vn"
    count = len(active_vouchers(50))
    deals = (f"Thêm góc săn mã giảm giá Shopee: hiện có {count} mã đang dùng được" if count
             else "Thêm góc săn mã giảm giá và sự kiện sale Shopee, cập nhật khi có chương trình mới")
    text = INTRO_TEMPLATES[variant % len(INTRO_TEMPLATES)].format(
        domain=domain, papers=_papers(conn), deals=deals)
    return f"{text}\n\n{INTRO_HASHTAGS}"


def _next_slots(stamp: datetime, ahead_hours: int) -> list[datetime]:
    slots = []
    local = stamp.astimezone(VN)
    for month_offset in (0, 1):
        year = local.year + (local.month + month_offset - 1) // 12
        month = (local.month + month_offset - 1) % 12 + 1
        for day in DEAL_DAYS:
            slot = datetime.combine(datetime(year, month, day).date(), DEAL_TIME, tzinfo=VN)
            if stamp + timedelta(minutes=20) < slot <= stamp + timedelta(hours=ahead_hours):
                slots.append(slot)
    return slots


def sync_deal_posts(client: httpx.Client | None = None, ahead_hours: int = 48) -> dict:
    from .facebook_meta import decrypt_token
    from .facebook_photo_poster import _graph, publishing_enabled
    from .public_site import public_base_url
    ensure_deal_schema()
    stamp = datetime.now(timezone.utc)
    summary = {"scheduled": 0, "skipped": 0, "cancelled": 0, "failed": 0}
    own = client is None
    client = client or httpx.Client(timeout=30.0, follow_redirects=False)
    try:
        with connect() as conn:
            conn.execute("UPDATE fb_deal_posts SET state='published' WHERE state='fb_scheduled' AND planned_at<=?",
                         (stamp.isoformat(),))
            pages = [dict(r) for r in conn.execute("""
              SELECT p.id, p.meta_page_id, p.enabled, p.auto_publish, p.connection_status,
                     t.meta_page_id AS token_meta_page_id, t.token_ciphertext, COALESCE(ss.enabled,0) AS sched
              FROM fb_pages p JOIN fb_page_profile pp ON pp.page_id=p.id AND pp.post_format='photo'
              LEFT JOIN fb_meta_page_tokens t ON t.page_id=p.id
              LEFT JOIN fb_page_schedule_settings ss ON ss.page_id=p.id""")]
        for page in pages:
            gates = (page["enabled"] and page["auto_publish"] and page["sched"]
                     and page["connection_status"] == "connected" and page["token_ciphertext"]
                     and page["token_meta_page_id"] == page["meta_page_id"])
            if not gates:  # withdraw future deal posts of a stopped Page
                with connect() as conn:
                    future = conn.execute("""SELECT * FROM fb_deal_posts WHERE page_id=? AND state='fb_scheduled'
                      AND planned_at>?""", (page["id"], stamp.isoformat())).fetchall()
                for row in future:
                    try:
                        _graph(client, "DELETE", row["post_id"], decrypt_token(page["token_ciphertext"]))
                        state = "cancelled"
                    except Exception:  # noqa: BLE001
                        state = "cancel_failed"
                    with connect() as conn:
                        conn.execute("UPDATE fb_deal_posts SET state=? WHERE id=?", (state, row["id"]))
                    summary["cancelled"] += int(state == "cancelled")
                continue
            base = public_base_url()
            if not publishing_enabled() or not base:
                continue
            for slot in _next_slots(stamp, ahead_hours):
                key = slot.astimezone(VN).strftime("%Y-%m-%dT%H:%M")
                month_prefix = slot.astimezone(VN).strftime("%Y-%m")
                with connect() as conn:
                    if conn.execute("SELECT 1 FROM fb_deal_posts WHERE page_id=? AND slot_key=?",
                                    (page["id"], key)).fetchone():
                        continue
                    used = conn.execute("""SELECT COUNT(*) FROM fb_deal_posts WHERE page_id=?
                      AND slot_key LIKE ? AND state IN ('fb_scheduled','published','unknown')""",
                      (page["id"], month_prefix + "%")).fetchone()[0]
                    sent = conn.execute("""SELECT COUNT(*) FROM fb_deal_posts WHERE page_id=?
                      AND state IN ('fb_scheduled','published','unknown')""", (page["id"],)).fetchone()[0]
                    message = (build_deal_message(conn, page["id"], slot, variant=sent)
                               if used < LINK_POSTS_PER_MONTH else None)
                    row_id = str(uuid.uuid4())
                    state = "skipped" if message is None else "publishing"
                    conn.execute("""INSERT INTO fb_deal_posts(id,page_id,slot_key,planned_at,state,created_at)
                      VALUES(?,?,?,?,?,?)""", (row_id, page["id"], key, slot.astimezone(timezone.utc).isoformat(),
                                               state, now()))
                if message is None:
                    summary["skipped"] += 1
                    continue
                post_id, error, state = None, None, "unknown"
                try:
                    body = _graph(client, "POST", f"{page['meta_page_id']}/feed",
                                  decrypt_token(page["token_ciphertext"]),
                                  data={"message": message, "link": f"{base}/site/",
                                        "published": "false",
                                        "scheduled_publish_time": str(int(slot.timestamp()))})
                    post_id = body.get("id") if isinstance(body, dict) else None
                    state = "fb_scheduled" if post_id else "unknown"
                except (httpx.TimeoutException, httpx.TransportError):
                    error = "Kết quả gửi không xác định; kiểm tra Lịch đăng trong Business Suite."
                except Exception as exc:  # noqa: BLE001
                    state, error = "failed", str(exc)[:300]
                with connect() as conn:
                    conn.execute("UPDATE fb_deal_posts SET state=?, post_id=?, error=? WHERE id=?",
                                 (state, post_id, error, row_id))
                    log(conn, f"meta.deal_{state}", f"{page['id']} {key}: {post_id or error}")
                summary["scheduled" if state == "fb_scheduled" else "failed"] += 1
    finally:
        if own:
            client.close()
    return summary
