"""Set up the first pilot Pages end to end, from one command on the server.

    docker compose exec api python -m app.pilot_setup                 # set up + fetch news
    docker compose exec api python -m app.pilot_setup --profile       # also update Facebook bio/photo
    docker compose exec api python -m app.pilot_setup --post-test     # post ONE test article (asks first)

What it does for each pilot Page (matched by its current Facebook name):
  1. gives it a topic name in the Hub/website and an editorial profile;
  2. tests candidate RSS feeds on this server and adds only those that work,
     marked "established" with a publisher group, assigned to the Page;
  3. turns on the posting schedule and rule-based auto-approval
     (Facebook auto-publishing stays OFF);
  4. runs one news cycle so approved summaries appear on the website.
With --profile it tries to update the Page's "about", website link and
profile picture through the Graph API and reports what Meta accepted.
The Page *name* is never changed here: Meta reviews name changes in its app.
With --post-test it posts one approved article to the first pilot Page after
you type DANG to confirm, and records it so it is never posted twice.
"""
from __future__ import annotations

import argparse
from datetime import datetime
import hashlib
import json
import re
import sys
import uuid
from pathlib import Path

import httpx

from .facebook_hub import connect, init_hub_db, log, now

AVATAR_DIR = Path(__file__).resolve().parent / "static" / "avatars"
SCHEDULE_TIMES = ["11:30", "20:00"]  # start slow: 2 photo posts a day per Page
BRAND = {  # avatar slug -> (colour from, colour to, Shopee fallback keyword, hashtags)
    "cong-nghe": ("#2563eb", "#7c3aed", "tai nghe bluetooth", "#CongNgheMoiNgay #CongNghe"),
    "meo-vat": ("#f97316", "#e11d48", "đồ gia dụng tiện ích", "#MeoVatNhaMinh #MeoHay"),
    "du-lich": ("#0d9488", "#0284c7", "vali kéo du lịch", "#DiDauChoiGi #DuLich"),
    "bong-da": ("#dc2626", "#7f1d1d", "giày đá bóng", "#BongDaViet #BongDa"),
}

PILOTS = [
    {
        "current_name": "John Padilla", "topic": "Công Nghệ Mỗi Ngày", "avatar": "cong-nghe",
        "about": "Tin công nghệ, điện thoại, ứng dụng mới mỗi ngày – tóm tắt ngắn gọn, luôn kèm link bài gốc.",
        "tone": "Trẻ trung, rõ ràng, dễ hiểu với người không rành kỹ thuật",
        "topics": "Công nghệ\nĐiện thoại\nỨng dụng\nThiết bị thông minh",
        "feeds": [
            ("VnExpress Công nghệ", ["https://vnexpress.net/rss/so-hoa.rss",
                                     "https://vnexpress.net/rss/khoa-hoc-cong-nghe.rss",
                                     "https://vnexpress.net/rss/cong-nghe.rss"], "vnexpress"),
            ("Dân trí Công nghệ", ["https://dantri.com.vn/rss/suc-manh-so.rss",
                                   "https://dantri.com.vn/rss/cong-nghe.rss"], "dantri"),
            ("VietNamNet Công nghệ", ["https://vietnamnet.vn/rss/cong-nghe.rss",
                                      "https://vietnamnet.vn/cong-nghe.rss"], "vietnamnet"),
            ("Thanh Niên Công nghệ", "https://thanhnien.vn/rss/cong-nghe.rss", "thanhnien"),
            ("Tuổi Trẻ Nhịp sống số", "https://tuoitre.vn/rss/nhip-song-so.rss", "tuoitre"),
        ],
    },
    {
        "current_name": "Elise Owen", "topic": "Mẹo Vặt Nhà Mình", "avatar": "meo-vat",
        "about": "Mẹo hay cho nhà cửa, bếp núc, tiết kiệm mỗi ngày – tóm tắt từ báo uy tín, kèm link bài gốc.",
        "tone": "Gần gũi, thiết thực, như người nhà chia sẻ",
        "topics": "Đời sống gia đình\nMẹo vặt\nNhà cửa\nTiêu dùng",
        "feeds": [
            ("VnExpress Đời sống", "https://vnexpress.net/rss/gia-dinh.rss", "vnexpress"),
            ("Dân trí Đời sống", "https://dantri.com.vn/rss/doi-song.rss", "dantri"),
            ("Thanh Niên Đời sống", "https://thanhnien.vn/rss/doi-song.rss", "thanhnien"),
            ("Tuổi Trẻ Nhịp sống", "https://tuoitre.vn/rss/nhip-song-tre.rss", "tuoitre"),
        ],
    },
    {
        "current_name": "Mabel Christensen", "topic": "Đi Đâu Chơi Gì", "avatar": "du-lich",
        "about": "Điểm đến đẹp, kinh nghiệm du lịch trong và ngoài nước – tóm tắt nhanh, kèm link bài gốc.",
        "tone": "Hào hứng, truyền cảm hứng nhưng chính xác",
        "topics": "Du lịch\nĐiểm đến\nẨm thực vùng miền\nLễ hội",
        "feeds": [
            ("VnExpress Du lịch", "https://vnexpress.net/rss/du-lich.rss", "vnexpress"),
            ("Dân trí Du lịch", "https://dantri.com.vn/rss/du-lich.rss", "dantri"),
            ("Thanh Niên Du lịch", "https://thanhnien.vn/rss/du-lich.rss", "thanhnien"),
            ("Tuổi Trẻ Du lịch", "https://tuoitre.vn/rss/du-lich.rss", "tuoitre"),
        ],
    },
    {
        "current_name": "Lily Morrison", "topic": "Bóng Đá Việt", "avatar": "bong-da",
        "about": "Tin bóng đá và thể thao nhanh, gọn – tóm tắt từ báo chính thống, luôn kèm link bài gốc.",
        "tone": "Sôi nổi, nhanh gọn, không cổ vũ cá cược",
        "topics": "Bóng đá Việt Nam\nĐội tuyển\nThể thao",
        "feeds": [
            ("VnExpress Thể thao", "https://vnexpress.net/rss/the-thao.rss", "vnexpress"),
            ("Dân trí Thể thao", "https://dantri.com.vn/rss/the-thao.rss", "dantri"),
            ("Thanh Niên Thể thao", "https://thanhnien.vn/rss/the-thao.rss", "thanhnien"),
            ("Tuổi Trẻ Thể thao", "https://tuoitre.vn/rss/the-thao.rss", "tuoitre"),
        ],
    },
]
# A draft must contain one of these words to be auto-approved for the Page (empty = any).
TOPIC_KEYWORDS = {
    "Mẹo Vặt Nhà Mình": ("mẹo, bí quyết, mách, mẹo vặt, cách làm, cách nấu, cách chọn, cách giữ, "
                          "cách bảo quản, cách vệ sinh, cách xử lý, cách khử, cách dùng, cách tiết kiệm, "
                          "hướng dẫn, nhà bếp, làm sạch, vệ sinh nhà, dọn dẹp, giặt, khử mùi, bảo quản, "
                          "đồ gia dụng, gia dụng, tiết kiệm điện, tiết kiệm nước, trồng cây, công thức, món ngon"),
    "Bóng Đá Việt": ("bóng đá, đội tuyển, CLB, V-League, cầu thủ, HLV, World Cup, AFF, ASEAN Cup, U23, U22, "
                     "U20, U19, U17, futsal, trận, ghi bàn, bàn thắng, thủ môn, tiền đạo, hậu vệ, tiền vệ, "
                     "Premier League, Champions League, La Liga, Serie A"),
}
EXTRA_BLOCK_KEYWORDS = {"Bóng Đá Việt": "cá cược, cá độ, nhà cái, soi kèo, tỷ lệ kèo"}


def say(text: str) -> None:
    print(text, flush=True)


def _find_page(conn, current_name: str, topic: str):
    return conn.execute("""SELECT * FROM fb_pages WHERE lower(trim(meta_name))=lower(?)
      OR lower(trim(name)) IN (lower(?), lower(?)) ORDER BY meta_page_id IS NULL LIMIT 1""",
      (current_name, current_name, topic)).fetchone()


def check_feed(url: str, fetch=None, parse=None) -> tuple[str | None, str]:
    """Return (working_url, message). Follows one redirect shown in the error message."""
    from .source_worker import fetch_feed, parse_feed
    fetch = fetch or fetch_feed
    parse = parse or parse_feed
    for _ in range(2):
        try:
            items = parse(fetch(url), url)
        except Exception as exc:  # network, HTTP or XML errors
            match = re.search(r"địa chỉ đích: (\S+)", str(exc))
            if match and match.group(1).startswith("https://"):
                url = match.group(1)
                continue
            return None, str(exc)[:160]
        if not items:
            return None, "không có tin"
        with_summary = sum(1 for i in items if (i.get("summary") or "").strip())
        return url, f"{len(items)} tin, {with_summary} có trích yếu"
    return None, "chuyển hướng nhiều lần"


def _upsert_source(conn, name: str, url: str, group: str) -> str:
    row = conn.execute("SELECT id FROM fb_sources WHERE url=?", (url,)).fetchone()
    if row:
        source_id = row["id"]
    else:
        source_id = str(uuid.uuid4())
        conn.execute("INSERT INTO fb_sources(id,name,url,source_type,created_at) VALUES(?,?,?,?,?)",
                     (source_id, name, url, "rss", now()))
    conn.execute("""UPDATE fb_sources SET name=?, enabled=1, trust_level='established', publisher_group=?,
      trust_notes=? WHERE id=?""", (name, group, "Báo chính thống; thêm bởi pilot_setup", source_id))
    return source_id


def setup_pages(fetch=None, parse=None) -> list[dict]:
    from .auto_approval import AutomationSettings, write_automation
    from .facebook_scheduler import ScheduleSettings, write_settings

    init_hub_db()
    from .source_worker import repair_stored_text
    repaired = repair_stored_text()
    if repaired:
        say(f"Đã sửa chữ bị lỗi mã HTML ở {repaired} tin/bài cũ.")
    done = []
    for pilot in PILOTS:
        with connect() as conn:
            page = _find_page(conn, pilot["current_name"], pilot["topic"])
            if page is None:
                say(f"⚠️  Không thấy Page '{pilot['current_name']}' — bỏ qua.")
                continue
            page_id = page["id"]
            meta_name = page["meta_name"] or page["name"]
            conn.execute("""UPDATE fb_pages SET name=?, meta_name=?, enabled=1, editorial_tone=?,
              editorial_topics=?, editorial_avoid=?, editorial_guidance=?, updated_at=? WHERE id=?""",
              (pilot["topic"], meta_name, pilot["tone"], pilot["topics"],
               "Tin đồn chưa xác minh; giật tít; cá cược; quảng cáo trá hình",
               "Tóm tắt ngắn, trung thực, luôn ghi nguồn; không thêm chi tiết ngoài bài gốc.",
               now(), page_id))
        say(f"\n▶ {meta_name} → {pilot['topic']}")
        working = 0
        for name, urls, group in pilot["feeds"]:
            final_url, message = None, ""
            for url in ([urls] if isinstance(urls, str) else urls):
                final_url, message = check_feed(url, fetch, parse)
                if final_url:
                    break
            if not final_url:
                say(f"   ✗ {name}: {message}")
                continue
            with connect() as conn:
                source_id = _upsert_source(conn, name, final_url, group)
                conn.execute("""INSERT INTO fb_page_sources(page_id,source_id,enabled,created_at)
                  VALUES(?,?,1,?) ON CONFLICT(page_id,source_id) DO UPDATE SET enabled=1""",
                  (page_id, source_id, now()))
            working += 1
            say(f"   ✓ {name}: {message}")
        write_settings(page_id, ScheduleSettings(enabled=True, posting_times=SCHEDULE_TIMES,
                                                 max_posts_per_day=2, min_interval_minutes=240))
        with connect() as conn:  # re-plan local (not yet sent) slots with the new 2-a-day times
            conn.execute("DELETE FROM fb_publish_schedule WHERE page_id=? AND state='queued'", (page_id,))
        from .page_profile import set_profile
        brand_from, brand_to, keyword, tags = BRAND[pilot["avatar"]]
        set_profile(page_id, post_format="photo", brand_from=brand_from, brand_to=brand_to,
                    avatar_slug=pilot["avatar"], shopee_keyword=keyword, shopee_enabled=1, hashtags=tags)
        write_automation(page_id, AutomationSettings(
            auto_approve=True, max_age_hours=24,
            extra_block_keywords=EXTRA_BLOCK_KEYWORDS.get(pilot["topic"], ""),
            topic_keywords=TOPIC_KEYWORDS.get(pilot["topic"], "")))
        with connect() as conn:
            auto = conn.execute("SELECT auto_publish FROM fb_pages WHERE id=?", (page_id,)).fetchone()[0]
        say(f"   Lịch đăng {', '.join(SCHEDULE_TIMES)} (bài ảnh, không link) · tự duyệt BẬT · "
            f"tự đăng Facebook {'BẬT' if auto else 'TẮT'} · {working} nguồn")
        done.append({"page_id": page_id, "topic": pilot["topic"], "sources": working, "pilot": pilot})
    with connect() as conn:
        log(conn, "pilot.setup", f"pages={len(done)}")
    return done


def run_cycle() -> None:
    from .auto_approval import run_automation
    from .content_processor import process_unprocessed
    from .evidence_checker import check_unchecked
    from .source_worker import poll_all
    say("\n▶ Lấy tin và kiểm tra (có thể mất 1–3 phút)…")
    polled = poll_all()
    say(f"   Đọc {len(polled)} nguồn, {sum(int(r.get('new_items', 0)) for r in polled)} tin mới")
    processed = process_unprocessed(limit=500)
    say(f"   Tạo/cập nhật {len(processed)} bản nháp")
    check_unchecked(limit=200)
    result = run_automation(limit_per_page=60)
    say(f"   Tự duyệt {result['approved']} bài · giữ lại {result['held']} · xếp lịch {result['scheduled']}")
    from .shopee_api import ShopeeApiError, configured
    if configured():
        from .product_matcher import import_campaigns, match_products
        try:
            matched = match_products(60)
            say(f"   Shopee: gắn sản phẩm cho {matched['matched']} bài"
                + (f" · lỗi: {matched['errors'][0]}" if matched.get("errors") else ""))
            say(f"   Shopee: thêm {import_campaigns()['imported']} chương trình khuyến mãi")
        except ShopeeApiError as exc:
            say(f"   ✗ Shopee: {exc}")
    else:
        say("   Shopee Open API chưa cấu hình — chưa tự gắn sản phẩm.")


def set_auto_publish(done: list[dict], on: bool) -> None:
    from .facebook_photo_poster import publishing_enabled
    with connect() as conn:
        for entry in done:
            conn.execute("UPDATE fb_pages SET auto_publish=?, updated_at=? WHERE id=?",
                         (int(on), now(), entry["page_id"]))
        log(conn, "pilot.auto_publish", f"{'on' if on else 'off'} for {len(done)} page(s)")
    say(f"\n▶ Tự đăng Facebook: {'BẬT' if on else 'TẮT'} cho {len(done)} Page thử nghiệm.")
    if on and not publishing_enabled():
        say("   ⚠️  META_PUBLISHING_ENABLED chưa bật trong .env nên vẫn CHƯA gửi bài. "
            "Chạy: bash scripts/enable_publishing.sh")


def preview(done: list[dict]) -> None:
    from .facebook_photo_poster import ensure_photo_schema
    from .public_site import article_path, public_base_url
    from zoneinfo import ZoneInfo
    ensure_photo_schema()
    base = public_base_url()
    say("\n▶ Bài sắp đăng (xem ảnh bằng link /site/card/…):")
    for entry in done:
        with connect() as conn:
            rows = conn.execute("""SELECT q.planned_at, q.state, d.id, d.title FROM fb_publish_schedule q
              JOIN fb_drafts d ON d.id=q.draft_id WHERE q.page_id=? AND q.state IN ('queued','fb_scheduled')
              ORDER BY q.planned_at LIMIT 3""", (entry["page_id"],)).fetchall()
        say(f"  {entry['topic']}:")
        for r in rows:
            when = datetime.fromisoformat(r["planned_at"]).astimezone(ZoneInfo("Asia/Ho_Chi_Minh"))
            label = "đã lên lịch trên Facebook" if r["state"] == "fb_scheduled" else "chờ gửi"
            card = base + article_path(r["id"], r["title"]).replace("/site/a/", "/site/card/") + ".png"
            say(f"    {when:%d/%m %H:%M} · {label} · {r['title'][:60]}\n      {card}")


def _graph(method: str, path: str, token: str, data: dict | None = None, files=None) -> tuple[bool, str]:
    from .facebook_meta import GRAPH_BASE
    try:
        with httpx.Client(timeout=30.0, follow_redirects=False) as client:
            response = client.request(method, f"{GRAPH_BASE}/{path}",
                                      data={**(data or {}), "access_token": token}, files=files)
        body = response.json() if response.content else {}
    except (httpx.HTTPError, ValueError) as exc:
        return False, f"lỗi mạng: {str(exc)[:120]}"
    if response.status_code >= 400 or (isinstance(body, dict) and body.get("error")):
        err = body.get("error", {}) if isinstance(body, dict) else {}
        return False, (err.get("message") or f"HTTP {response.status_code}")[:200]
    return True, json.dumps(body, ensure_ascii=False)[:120]


def _page_token(conn, page_id: str) -> tuple[str | None, str | None]:
    from .facebook_meta import decrypt_token
    row = conn.execute("""SELECT p.meta_page_id, t.token_ciphertext FROM fb_pages p
      JOIN fb_meta_page_tokens t ON t.page_id=p.id WHERE p.id=?""", (page_id,)).fetchone()
    if not row:
        return None, None
    return row["meta_page_id"], decrypt_token(row["token_ciphertext"])


def update_profiles(done: list[dict]) -> None:
    from .public_site import public_base_url
    base = public_base_url()
    say("\n▶ Cập nhật hồ sơ Page trên Facebook")
    for entry in done:
        pilot = entry["pilot"]
        with connect() as conn:
            meta_id, token = _page_token(conn, entry["page_id"])
        if not token:
            say(f"   ⚠️  {pilot['topic']}: chưa kết nối Meta")
            continue
        fields = {"about": pilot["about"][:255]}
        if base:
            fields["website"] = f"{base}/site/p/{entry['page_id']}"
        ok, msg = _graph("POST", meta_id, token, fields)
        say(f"   {'✓' if ok else '✗'} {pilot['topic']} – giới thiệu & website: {msg if not ok else 'đã cập nhật'}")
        avatar = AVATAR_DIR / f"{pilot['avatar']}.png"
        if avatar.is_file():
            with avatar.open("rb") as fh:
                ok, msg = _graph("POST", f"{meta_id}/picture", token,
                                 files={"source": (avatar.name, fh, "image/png")})
            say(f"   {'✓' if ok else '✗'} {pilot['topic']} – ảnh đại diện: {msg if not ok else 'đã cập nhật'}")
        with connect() as conn:
            log(conn, "pilot.profile_updated", pilot["topic"])


def post_test(done: list[dict], confirm=input) -> None:
    from .facebook_publisher import build_post_fields, init_publisher_db
    from .facebook_scheduler import draft_content_hash
    from .public_site import public_base_url
    if not done:
        say("Không có Page thử nghiệm.")
        return
    if not public_base_url():
        say("Chưa cấu hình SITE_DOMAIN trong .env — không đăng thử.")
        return
    init_publisher_db()
    entry = done[0]
    with connect() as conn:
        draft = conn.execute("""SELECT d.* FROM fb_drafts d WHERE d.page_id=? AND d.review_status='approved'
          AND NOT EXISTS (SELECT 1 FROM fb_publish_schedule q WHERE q.draft_id=d.id AND q.state='published')
          ORDER BY d.updated_at DESC LIMIT 1""", (entry["page_id"],)).fetchone()
        meta_id, token = _page_token(conn, entry["page_id"])
    if draft is None:
        say(f"Chưa có bài nào được duyệt cho '{entry['topic']}'. Chờ worker chạy thêm rồi thử lại.")
        return
    if not token:
        say("Page chưa kết nối Meta.")
        return
    fields = build_post_fields({**dict(draft), "draft_id": draft["id"]})
    say(f"\n▶ Bài sẽ đăng lên '{entry['topic']}':\n   {draft['title']}\n   Link: {fields.get('link')}")
    if confirm("Gõ DANG rồi Enter để đăng thật (Enter để bỏ qua): ").strip() != "DANG":
        say("Đã bỏ qua, không đăng.")
        return
    ok, msg = _graph("POST", f"{meta_id}/feed", token, fields)
    if not ok:
        say(f"✗ Meta từ chối: {msg}")
        return
    post_id = json.loads(msg).get("id", "") if msg.startswith("{") else ""
    stamp = now()
    with connect() as conn:
        conn.execute("""INSERT INTO fb_publish_schedule
          (id,page_id,draft_id,planned_at,state,created_at,updated_at,content_hash,published_post_id,publish_attempted_at)
          VALUES(?,?,?,?,'published',?,?,?,?,?)
          ON CONFLICT(draft_id) DO UPDATE SET state='published', published_post_id=excluded.published_post_id,
            updated_at=excluded.updated_at""",
          (str(uuid.uuid4()), entry["page_id"], draft["id"], stamp, stamp, stamp,
           draft_content_hash(draft), post_id, stamp))
        log(conn, "pilot.test_post", f"{entry['topic']}: {post_id}")
    say(f"✓ Đã đăng thử. Mã bài: {post_id}. Mở Page '{entry['topic']}' trên Facebook để xem.")


def main() -> int:
    parser = argparse.ArgumentParser(description="Set up pilot Facebook Pages")
    parser.add_argument("--profile", action="store_true", help="also update Facebook about/website/photo")
    parser.add_argument("--post-test", action="store_true", help="post one test article (asks to confirm)")
    parser.add_argument("--skip-fetch", action="store_true", help="do not run a news cycle")
    parser.add_argument("--auto-publish", choices=["on", "off"], help="turn Facebook auto-publishing on/off")
    parser.add_argument("--preview", action="store_true", help="list upcoming posts with image links")
    args = parser.parse_args()
    done = setup_pages()
    if not done:
        say("Không thiết lập được Page nào.")
        return 1
    if not args.skip_fetch:
        run_cycle()
    if args.profile:
        update_profiles(done)
    if args.post_test:
        post_test(done)
    if args.auto_publish:
        set_auto_publish(done, args.auto_publish == "on")
    if args.preview:
        preview(done)
    from .public_site import public_base_url
    base = public_base_url()
    say("\nXong. Xem website: " + (f"{base}/site/" if base else "/site/"))
    for entry in done:
        say(f"   {entry['topic']}: " + (f"{base}/site/p/{entry['page_id']}" if base else entry["page_id"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
