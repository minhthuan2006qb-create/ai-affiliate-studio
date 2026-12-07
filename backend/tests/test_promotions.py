from __future__ import annotations

import importlib
from datetime import timedelta

HEADERS = {"Authorization": "Bearer hub-test-key"}
BROWSER = {"User-Agent": "Mozilla/5.0 (Linux; Android 14) Chrome/130 Mobile Safari/537.36"}


def load_hub_app(tmp_path, monkeypatch):
    monkeypatch.setenv("API_KEY", "video-test-key")
    monkeypatch.setenv("FACEBOOK_HUB_API_KEY", "hub-test-key")
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "jobs.sqlite3"))
    monkeypatch.setenv("FACEBOOK_HUB_DB", str(tmp_path / "hub.sqlite3"))
    import app.facebook_hub as hub
    importlib.reload(hub)
    import app.main as main
    importlib.reload(main)
    return main


def seed(hub, n=3):
    with hub.connect() as conn:
        stamp = hub.now()
        conn.execute("INSERT INTO fb_pages(id,name,created_at,updated_at) VALUES('p1','Tin Đà Nẵng',?,?)", (stamp, stamp))
        for i in range(n):
            conn.execute("""INSERT INTO fb_drafts
              (id,page_id,source_name,source_url,title,body,confidence,review_status,created_at,updated_at)
              VALUES(?,?,?,?,?,?,80,'approved',?,?)""",
              (f"d{i}aaaaaaaaaaaa", "p1", "Báo A", f"https://news.example/{i}", f"Tin số {i} tại Đà Nẵng",
               "Nội dung tóm tắt của bài viết đủ dài để hiển thị.", stamp, stamp))


def test_vouchers_events_and_product_card_render_and_expire(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    main = load_hub_app(tmp_path, monkeypatch)
    import app.facebook_hub as hub
    from app import promotions
    with TestClient(main.app) as client:
        seed(hub)
        today = promotions.vn_now()
        link = client.post("/api/facebook-hub/affiliate/links", headers=HEADERS, json={
            "label": "Ống nhòm gấp gọn", "target_url": "https://s.shopee.vn/abc", "code": "ong-nhom",
            "page_id": "p1", "image_url": "https://down-vn.img.susercontent.com/file/abc",
            "price_vnd": 189000, "original_price_vnd": 269000, "note": "Xem pháo hoa rõ hơn"})
        assert link.status_code == 200
        bad = client.post("/api/facebook-hub/affiliate/links", headers=HEADERS, json={
            "label": "Ảnh lạ", "target_url": "https://s.shopee.vn/x", "image_url": "https://evil.example/a.png"})
        assert bad.status_code == 422

        v = client.post("/api/facebook-hub/affiliate/vouchers", headers=HEADERS, json={
            "badge": "-50K", "title": "Giảm 50K", "conditions": "Đơn từ 300K", "code": "vidu50k",
            "link_code": "ong-nhom", "expires_on": (today.date() + timedelta(days=3)).isoformat()})
        assert v.status_code == 200
        assert client.post("/api/facebook-hub/affiliate/vouchers", headers=HEADERS, json={
            "badge": "-1K", "title": "Hết hạn", "expires_on": "2020-01-01"}).status_code == 422
        assert client.post("/api/facebook-hub/affiliate/vouchers", headers=HEADERS, json={
            "badge": "-1K", "title": "Mã xấu", "code": "có dấu!", "expires_on": "2099-01-01"}).status_code == 422

        start = (today - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M")
        end = (today + timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M")
        e = client.post("/api/facebook-hub/affiliate/events", headers=HEADERS, json={
            "kind": "flash", "title": "Flash sale 12.12", "starts_at": start, "ends_at": end, "link_code": "ong-nhom"})
        assert e.status_code == 200

        page = client.get("/site/a/d0aaaaaaaaaaaa", headers=BROWSER).text
        assert "Mã giảm giá Shopee hôm nay" in page and "VIDU50K" in page
        # Order: voucher strip, summary, product card, original-article button.
        assert page.index("VIDU50K") < page.index("Gợi ý cho bạn") < page.index("Đọc bài gốc")
        # The running event shows in the closable banner that slides up after 5 seconds.
        popup = page[page.index('class="pop"'):]
        assert "Flash sale 12.12" in popup and 'for="popx"' in popup and "<script" not in page
        assert "animation:popin .45s ease 5s" in page
        assert "-30%" in page and "189.000đ" in page and "269.000đ" in page and "Tiết kiệm 80K" in page
        assert 'src="https://down-vn.img.susercontent.com/file/abc"' in page
        assert "Bán chạy" not in page  # no invented badges
        assert "Liên kết tiếp thị" in page

        home = client.get("/site/").text
        assert "Flash sale 12.12" in home and "ĐANG DIỄN RA" in home and "Đang hot" in home
        deals = client.get("/site/uu-dai").text
        assert "Săn deal Shopee" in deals and "Ống nhòm gấp gọn" in deals and "VIDU50K" in deals

        # Expired voucher and finished event disappear.
        with hub.connect() as conn:
            conn.execute("UPDATE fb_vouchers SET expires_on='2020-01-01'")
            conn.execute("UPDATE fb_promo_events SET ends_at='2020-01-01T00:00'")
        page = client.get("/site/").text
        assert "VIDU50K" not in page and "Flash sale 12.12" not in page

        # Disabling the link hides vouchers/events that point to it.
        with hub.connect() as conn:
            conn.execute("UPDATE fb_vouchers SET expires_on='2099-01-01'")
            conn.execute("UPDATE fb_affiliate_links SET enabled=0")
        assert "VIDU50K" not in client.get("/site/").text


def test_article_views_drive_hot_list_and_skip_bots(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    main = load_hub_app(tmp_path, monkeypatch)
    import app.facebook_hub as hub
    with TestClient(main.app) as client:
        seed(hub)
        for _ in range(3):
            client.get("/site/a/d2aaaaaaaaaaaa", headers=BROWSER)
        client.get("/site/a/d1aaaaaaaaaaaa", headers={"User-Agent": "facebookexternalhit/1.1"})
        with hub.connect() as conn:
            views = {r["draft_id"]: r["views"] for r in conn.execute("SELECT * FROM fb_article_views")}
        assert views == {"d2aaaaaaaaaaaa": 3}
        page = client.get("/site/a/d0aaaaaaaaaaaa", headers=BROWSER).text
        hot = page[page.index("Đang hot"):]
        assert hot.index("Tin số 2") < hot.index("Tin số 1")
        assert "3 xem" in hot
