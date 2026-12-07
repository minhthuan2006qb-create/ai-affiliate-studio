from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta, timezone

import httpx
from cryptography.fernet import Fernet

from app import facebook_hub as hub
from app import facebook_scheduler as scheduler


def _seed(tmp_path, monkeypatch, hours_ahead=5, auto_publish=True):
    monkeypatch.setenv("META_TOKEN_ENCRYPTION_KEY", Fernet.generate_key().decode())
    monkeypatch.setenv("META_PUBLISHING_ENABLED", "true")
    hub.DB_PATH = tmp_path / "hub.sqlite3"
    from app import facebook_photo_poster as photo
    from app.facebook_meta import encrypt_token
    from app.page_profile import set_profile
    photo.ensure_photo_schema()
    stamp = hub.now()
    planned = (datetime.now(timezone.utc) + timedelta(hours=hours_ahead)).isoformat()
    with hub.connect() as conn:
        conn.execute("""INSERT INTO fb_pages(id,name,meta_page_id,connection_status,auto_publish,created_at,updated_at)
          VALUES('p1','Công Nghệ Mỗi Ngày','111','connected',?,?,?)""", (int(auto_publish), stamp, stamp))
        conn.execute("""INSERT INTO fb_meta_page_tokens(page_id,meta_page_id,token_ciphertext,connected_at,updated_at)
          VALUES('p1','111',?,?,?)""", (encrypt_token("page-token"), stamp, stamp))
        conn.execute("""INSERT INTO fb_drafts(id,page_id,source_name,source_url,title,body,confidence,review_status,created_at,updated_at)
          VALUES('d1','p1','VnExpress','https://vnexpress.net/a','Xiaomi đưa điện thoại về Việt Nam',
          'Máy có hai màn hình. Giá từ 12,99 triệu đồng. Xem https://x.vn',90,'approved',?,?)""", (stamp, stamp))
        draft = conn.execute("SELECT * FROM fb_drafts WHERE id='d1'").fetchone()
        conn.execute("""INSERT INTO fb_publish_schedule(id,page_id,draft_id,planned_at,state,created_at,updated_at,content_hash)
          VALUES('q1','p1','d1',?,'queued',?,?,?)""", (planned, stamp, stamp, scheduler.draft_content_hash(draft)))
    scheduler.write_settings("p1", scheduler.ScheduleSettings(enabled=True, posting_times=["11:30"],
                                                              max_posts_per_day=2, min_interval_minutes=60))
    set_profile("p1", post_format="photo", avatar_slug="cong-nghe")
    return photo, planned


def _client(calls, post_id="111_999"):
    def handler(request: httpx.Request):
        calls.append(request)
        if request.method == "DELETE":
            return httpx.Response(200, json={"success": True})
        return httpx.Response(200, json={"id": "photo1", "post_id": post_id})
    return httpx.Client(transport=httpx.MockTransport(handler))


def _state(qid="q1"):
    with hub.connect() as conn:
        return conn.execute("SELECT state, published_post_id FROM fb_publish_schedule WHERE id=?", (qid,)).fetchone()


def test_photo_post_is_scheduled_on_facebook_without_link(tmp_path, monkeypatch):
    photo, planned = _seed(tmp_path, monkeypatch)
    calls = []
    result = photo.sync_photo_posts(_client(calls))
    assert result["scheduled"] == 1
    assert tuple(_state()) == ("fb_scheduled", "111_999")
    request = calls[0]
    assert request.url.path.endswith("/111/photos")
    body = request.content
    assert b'name="published"\r\n\r\nfalse' in body
    assert str(int(datetime.fromisoformat(planned).timestamp())).encode() in body
    assert b"image/png" in body
    caption = body.split(b'name="caption"\r\n\r\n')[1].split(b"\r\n--")[0].decode()
    assert "Nguồn: VnExpress" in caption and "http" not in caption
    # A second pass does not send it again.
    photo.sync_photo_posts(_client(calls))
    assert len(calls) == 1


def test_scheduled_post_is_withdrawn_when_unapproved(tmp_path, monkeypatch):
    photo, _ = _seed(tmp_path, monkeypatch)
    calls = []
    photo.sync_photo_posts(_client(calls))
    with hub.connect() as conn:
        conn.execute("UPDATE fb_drafts SET review_status='rejected' WHERE id='d1'")
    result = photo.sync_photo_posts(_client(calls))
    assert result["cancelled"] == 1
    assert calls[-1].method == "DELETE" and calls[-1].url.path.endswith("/111_999")
    assert _state()["state"] == "cancelled"


def test_nothing_is_sent_when_publishing_is_off(tmp_path, monkeypatch):
    photo, _ = _seed(tmp_path, monkeypatch)
    monkeypatch.setenv("META_PUBLISHING_ENABLED", "false")
    calls = []
    assert photo.sync_photo_posts(_client(calls))["scheduled"] == 0
    assert calls == [] and _state()["state"] == "queued"


def test_past_slot_is_missed_never_posted_late(tmp_path, monkeypatch):
    photo, _ = _seed(tmp_path, monkeypatch, hours_ahead=-1)
    calls = []
    assert photo.sync_photo_posts(_client(calls))["missed"] == 1
    assert calls == [] and _state()["state"] == "missed"


def test_link_publisher_skips_photo_pages(tmp_path, monkeypatch):
    photo, _ = _seed(tmp_path, monkeypatch, hours_ahead=-1)
    from app import facebook_publisher as publisher
    with hub.connect() as conn:
        conn.execute("UPDATE fb_publish_schedule SET state='ready' WHERE id='q1'")
    assert publisher._claim_due_item("q1") is None
    assert _state()["state"] == "ready"


def test_shopee_signature_and_product_parsing(monkeypatch):
    from app import shopee_api
    monkeypatch.setenv("SHOPEE_AFFILIATE_APP_ID", "123")
    monkeypatch.setenv("SHOPEE_AFFILIATE_SECRET", "secretsecretsecret")
    seen = {}

    def handler(request):
        seen["auth"] = request.headers["Authorization"]
        seen["body"] = request.content.decode()
        return httpx.Response(200, json={"data": {"productOfferV2": {"nodes": [
            {"itemId": 9, "productName": "Ốp lưng iPhone 16", "imageUrl": "https://down-vn.img.susercontent.com/file/a",
             "offerLink": "https://s.shopee.vn/abc", "priceMin": "59000", "sales": 1200}]}}})

    products = shopee_api.search_products("ốp lưng iphone", client=httpx.Client(transport=httpx.MockTransport(handler)))
    assert products[0]["price_vnd"] == 59000 and products[0]["offer_link"] == "https://s.shopee.vn/abc"
    ts = seen["auth"].split("Timestamp=")[1].split(",")[0]
    expected = hashlib.sha256(f"123{ts}{seen['body']}secretsecretsecret".encode()).hexdigest()
    assert seen["auth"].endswith(f"Signature={expected}")
    assert "ốp lưng iphone" in json.loads(seen["body"])["query"]

    def failing(request):
        return httpx.Response(200, json={"errors": [{"message": "Invalid Signature", "extensions": {"code": 10020}}]})
    try:
        shopee_api.search_products("x", client=httpx.Client(transport=httpx.MockTransport(failing)))
    except shopee_api.ShopeeApiError as exc:
        assert "10020" in str(exc)
    else:
        raise AssertionError("expected ShopeeApiError")


def test_product_matching_attaches_safe_related_product(tmp_path, monkeypatch):
    photo, _ = _seed(tmp_path, monkeypatch)
    from app import product_matcher as pm
    from app.page_profile import set_profile
    set_profile("p1", shopee_enabled=1, shopee_keyword="tai nghe bluetooth")
    assert pm.keyword_for("Mẹo dùng iPhone lâu hết pin") == "ốp lưng iphone"
    assert pm.keyword_for("Tin chung chung", "tai nghe bluetooth") == "tai nghe bluetooth"
    asked = []

    def search(keyword):
        asked.append(keyword)
        return [
            {"item_id": "1", "name": "Thực phẩm chức năng bổ não", "image_url": "https://cf.shopee.vn/file/x",
             "offer_link": "https://s.shopee.vn/bad", "price_vnd": 1, "sales": 99999},
            {"item_id": "2", "name": "Tai nghe không dây", "image_url": "https://cf.shopee.vn/file/y",
             "offer_link": "https://s.shopee.vn/good", "price_vnd": 199000, "sales": 500},
        ]
    result = pm.match_products(search=search)
    assert result["matched"] == 1 and asked == ["tai nghe bluetooth"]
    with hub.connect() as conn:
        row = conn.execute("SELECT label, target_url, source, price_vnd FROM fb_affiliate_links WHERE draft_id='d1'").fetchone()
    assert tuple(row) == ("Tai nghe không dây", "https://s.shopee.vn/good", "shopee_api", 199000)
    assert pm.match_products(search=search)["matched"] == 0  # already has one; cache not re-queried
    assert asked == ["tai nghe bluetooth"]


def test_campaign_import_adds_event_with_tracked_link(tmp_path, monkeypatch):
    _seed(tmp_path, monkeypatch)
    from app import product_matcher as pm
    from app.promotions import active_events
    start = int(datetime.now(timezone.utc).timestamp()) - 3600
    fake = lambda: [{"name": "Sale 12.12", "image_url": "", "offer_link": "https://s.shopee.vn/sale",
                     "start": start, "end": start + 86400}]
    assert pm.import_campaigns(fake)["imported"] == 1
    assert pm.import_campaigns(fake)["imported"] == 0
    events = active_events()
    assert events and events[0]["title"] == "Sale 12.12"


def test_post_card_renders_portrait_png():
    from PIL import Image
    import io
    from app.post_card import key_points, render_post_card
    png = render_post_card("Tiêu đề rất dài " * 8, "Câu một đủ dài để hiện. Câu hai cũng đủ dài nhé.",
                           "Mẹo Vặt Nhà Mình", "Dân trí", "tomtattin.id.vn", "#f97316", "#e11d48", "meo-vat")
    assert Image.open(io.BytesIO(png)).size == (1080, 1350)
    assert key_points("Câu một đủ dài để hiện. Câu hai cũng đủ dài nhé. Ngắn.") == [
        "Câu một đủ dài để hiện.", "Câu hai cũng đủ dài nhé."]


def test_card_preview_route(tmp_path, monkeypatch):
    from tests.test_auto_approval import load_hub_app
    from fastapi.testclient import TestClient
    main = load_hub_app(tmp_path, monkeypatch)
    with TestClient(main.app) as client:
        import app.facebook_hub as h
        stamp = h.now()
        with h.connect() as conn:
            conn.execute("INSERT INTO fb_pages(id,name,created_at,updated_at) VALUES('p1','Bóng Đá Việt',?,?)", (stamp, stamp))
            conn.execute("""INSERT INTO fb_drafts(id,page_id,source_name,title,body,review_status,created_at,updated_at)
              VALUES('d1','p1','Tuổi Trẻ','Tuyển Việt Nam thắng','Trận đấu kịch tính diễn ra tối qua.','approved',?,?)""", (stamp, stamp))
        response = client.get("/site/card/d1.png")
        assert response.status_code == 200 and response.headers["content-type"] == "image/png"
        assert client.get("/site/card/nope.png").status_code == 404


def test_deal_post_links_to_deals_page_max_two_a_month(tmp_path, monkeypatch):
    photo, _ = _seed(tmp_path, monkeypatch)
    monkeypatch.setenv("SITE_DOMAIN", "tomtattin.id.vn")
    from app import facebook_deal_poster as deals
    from app import product_matcher as pm
    from app.page_profile import set_profile
    set_profile("p1", shopee_enabled=1, shopee_keyword="tai nghe")
    pm.match_products(search=lambda k: [
        {"item_id": "2", "name": "Tai nghe không dây", "image_url": "https://cf.shopee.vn/file/y",
         "offer_link": "https://s.shopee.vn/good", "price_vnd": 199000, "sales": 5},
        {"item_id": "3", "name": "Tai nghe chụp tai", "image_url": "https://cf.shopee.vn/file/z",
         "offer_link": "https://s.shopee.vn/g2", "price_vnd": 299000, "sales": 4}])
    with hub.connect() as conn:  # a second article gets the other product
        conn.execute("""INSERT INTO fb_affiliate_links(id,code,page_id,label,target_url,created_at,updated_at,
          image_url,price_vnd,source) VALUES('x','abcd2345','p1','Sạc nhanh','https://s.shopee.vn/s',?,?,
          'https://cf.shopee.vn/file/s',99000,'shopee_api')""", (hub.now(), hub.now()))
    slots = []
    monkeypatch.setattr(deals, "_next_slots", lambda stamp, hours: slots)
    soon = datetime.now(timezone.utc) + timedelta(hours=3)
    slots[:] = [soon]
    calls = []
    result = deals.sync_deal_posts(_client(calls, post_id="111_7"))
    assert result["scheduled"] == 1
    body = calls[0].content.decode()
    assert calls[0].url.path.endswith("/111/feed")
    assert "link=https%3A%2F%2Ftomtattin.id.vn%2Fsite%2F&" in body and "published=false" in body
    assert "tomtattin.id.vn" in deals.build_deal_message(hub.connect(), "p1", soon)
    # Same slot is never sent twice; a third slot in the month is refused by the cap.
    deals.sync_deal_posts(_client(calls))
    assert len(calls) == 1
    slots[:] = [soon + timedelta(minutes=1)]
    deals.sync_deal_posts(_client(calls))
    slots[:] = [soon + timedelta(minutes=2)]
    deals.sync_deal_posts(_client(calls))
    assert len([c for c in calls if c.method == "POST"]) == 2
    # Turning the Page's auto-publish off withdraws future deal posts.
    with hub.connect() as conn:
        conn.execute("UPDATE fb_pages SET auto_publish=0")
    assert deals.sync_deal_posts(_client(calls))["cancelled"] == 2


def test_intro_posts_rotate_and_use_real_data(tmp_path, monkeypatch):
    _seed(tmp_path, monkeypatch)
    monkeypatch.setenv("SITE_DOMAIN", "tomtattin.id.vn")
    from app import facebook_deal_poster as deals
    when = datetime.now(timezone.utc)
    with hub.connect() as conn:
        texts = [deals.build_deal_message(conn, "p1", when, variant=i) for i in range(3)]
    assert len(set(texts)) == 3 and all("tomtattin.id.vn" in t for t in texts)
    assert "http" not in texts[0]  # Facebook shows the link card; no raw URL in the text
    assert "hiện có" not in texts[0]  # no voucher count claimed when there are none


def test_home_banner_image(tmp_path, monkeypatch):
    from tests.test_auto_approval import load_hub_app
    from fastapi.testclient import TestClient
    monkeypatch.setenv("SITE_DOMAIN", "tomtattin.id.vn")
    with TestClient(load_hub_app(tmp_path, monkeypatch).app) as client:
        assert client.get("/site/banner.png").headers["content-type"] == "image/png"
        assert "https://tomtattin.id.vn/site/banner.png" in client.get("/site/").text


def test_robots_and_sitemap(tmp_path, monkeypatch):
    from tests.test_auto_approval import load_hub_app
    from fastapi.testclient import TestClient
    monkeypatch.setenv("SITE_DOMAIN", "tomtattin.id.vn")
    main = load_hub_app(tmp_path, monkeypatch)
    with TestClient(main.app) as client:
        import app.facebook_hub as h
        stamp = h.now()
        with h.connect() as conn:
            conn.execute("INSERT INTO fb_pages(id,name,created_at,updated_at) VALUES('p1','Du Lịch',?,?)", (stamp, stamp))
            conn.execute("""INSERT INTO fb_drafts(id,page_id,title,body,review_status,created_at,updated_at)
              VALUES('d1','p1','Đà Lạt mùa hoa','Tóm tắt.','approved',?,?)""", (stamp, stamp))
            conn.execute("""INSERT INTO fb_drafts(id,page_id,title,body,review_status,created_at,updated_at)
              VALUES('d2','p1','Bài chưa duyệt','x','pending',?,?)""", (stamp, stamp))
        robots = client.get("/robots.txt").text
        assert "Disallow: /api/" in robots and "Sitemap: https://tomtattin.id.vn/sitemap.xml" in robots
        xml = client.get("/sitemap.xml").text
        assert "https://tomtattin.id.vn/site/a/da-lat-mua-hoa-" in xml and "chua-duyet" not in xml


def test_list_pages_declare_canonical_url(tmp_path, monkeypatch):
    from tests.test_auto_approval import load_hub_app
    from fastapi.testclient import TestClient
    monkeypatch.setenv("SITE_DOMAIN", "tomtattin.id.vn")
    main = load_hub_app(tmp_path, monkeypatch)
    with TestClient(main.app) as client:
        assert '<link rel="canonical" href="https://tomtattin.id.vn/site/">' in client.get("/site/").text
        assert 'href="https://tomtattin.id.vn/site/uu-dai"' in client.get("/site/uu-dai").text
