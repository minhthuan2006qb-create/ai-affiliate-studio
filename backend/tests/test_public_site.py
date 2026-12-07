from __future__ import annotations

import importlib

HEADERS = {"Authorization": "Bearer hub-test-key"}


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


AI_BODY = (
    "Đà Nẵng chuẩn bị lễ hội <b>pháo hoa</b> với nhiều hoạt động.\n\n"
    "Lịch chi tiết đang được cập nhật.\n\n"
    "Nguồn tham khảo (liên kết gốc):\n- Nguồn A: https://news.example/story\n\n"
    "Lưu ý: Bản viết lại bằng AI từ trích yếu RSS; chưa được xác minh độc lập. "
    "Cần người kiểm tra nội dung và nguồn trước khi đăng."
)


def seed(hub, status="approved"):
    with hub.connect() as conn:
        stamp = hub.now()
        conn.execute("INSERT INTO fb_pages(id,name,created_at,updated_at) VALUES(?,?,?,?)",
                     ("p1", "Tin Đà Nẵng", stamp, stamp))
        conn.execute("""INSERT INTO fb_drafts
          (id,page_id,source_name,source_url,title,body,confidence,review_status,created_at,updated_at)
          VALUES(?,?,?,?,?,?,?,?,?,?)""",
          ("d1", "p1", "Nguồn A", "https://news.example/story", "Lễ hội pháo hoa <script>",
           AI_BODY, 80, status, stamp, stamp))


def test_only_approved_articles_are_public(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    main = load_hub_app(tmp_path, monkeypatch)
    import app.facebook_hub as hub
    with TestClient(main.app) as client:
        seed(hub, status="held")
        assert client.get("/site/a/d1").status_code == 404
        assert "Lễ hội" not in client.get("/site/").text
        with hub.connect() as conn:
            conn.execute("UPDATE fb_drafts SET review_status='approved' WHERE id='d1'")
        assert client.get("/site/a/d1").status_code == 200
        assert "Lễ hội" in client.get("/site/").text
        assert "Lễ hội" in client.get("/site/p/p1").text
        # Revoking approval removes it again.
        res = client.patch("/api/facebook-hub/drafts/d1/review", headers=HEADERS,
                           json={"review_status": "held"})
        assert res.status_code == 200
        assert client.get("/site/a/d1").status_code == 404
        # Paused Pages are hidden.
        with hub.connect() as conn:
            conn.execute("UPDATE fb_drafts SET review_status='approved' WHERE id='d1'")
            conn.execute("UPDATE fb_pages SET enabled=0 WHERE id='p1'")
        assert client.get("/site/a/d1").status_code == 404
        assert client.get("/site/p/p1").status_code == 404


def test_article_escapes_html_and_hides_internal_notes(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    main = load_hub_app(tmp_path, monkeypatch)
    import app.facebook_hub as hub
    with TestClient(main.app) as client:
        seed(hub)
        res = client.get("/site/a/d1")
        page = res.text
        assert "<script>" not in page and "&lt;script&gt;" in page
        assert "<b>pháo hoa</b>" not in page
        assert "chưa được xác minh độc lập" not in page
        assert "Cần người kiểm tra" not in page
        assert "default-src 'none'" in res.headers["content-security-policy"]


def test_read_original_links_directly_and_products_are_separate(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    main = load_hub_app(tmp_path, monkeypatch)
    import app.facebook_hub as hub
    with TestClient(main.app) as client:
        seed(hub)
        no_products = client.get("/site/a/d1").text
        assert "Gợi ý cho bạn" not in no_products

        client.post("/api/facebook-hub/affiliate/links", headers=HEADERS, json={
            "label": "Ống nhòm xem pháo hoa", "target_url": "https://s.shopee.vn/abc",
            "page_id": "p1", "draft_id": "d1", "code": "ong-nhom"})
        page = client.get("/site/a/d1").text
        source_link = page.index('href="https://news.example/story"')
        product_block = page.index("Gợi ý cho bạn")
        # The source is linked directly above the product; the big button sits at the end.
        assert source_link < product_block < page.index("Đọc bài gốc")
        assert "/go/" not in page[page.index('class="meta"'):product_block]
        button = page[page.index('class="btn"'):page.index("Đọc bài gốc")]
        assert "/go/" not in button
        assert 'href="/go/ong-nhom"' in page and 'rel="sponsored nofollow noopener"' in page
        assert "Liên kết tiếp thị" in page

        # A disabled product link disappears from the article.
        link_id = client.get("/api/facebook-hub/affiliate/links", headers=HEADERS).json()["items"][0]["id"]
        client.patch(f"/api/facebook-hub/affiliate/links/{link_id}", headers=HEADERS,
                     json={"enabled": False})
        assert "Gợi ý cho bạn" not in client.get("/site/a/d1").text


def test_non_http_source_urls_are_not_linked(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    main = load_hub_app(tmp_path, monkeypatch)
    import app.facebook_hub as hub
    with TestClient(main.app) as client:
        seed(hub)
        with hub.connect() as conn:
            conn.execute("UPDATE fb_drafts SET source_url='javascript:alert(1)' WHERE id='d1'")
        page = client.get("/site/a/d1").text
        assert "javascript:" not in page
        assert "chưa có liên kết bài gốc" in page


def test_readable_article_urls_and_old_links_redirect(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    main = load_hub_app(tmp_path, monkeypatch)
    import app.facebook_hub as hub
    from app import public_site as ps
    assert ps.slugify("Đà Nẵng chuẩn bị lễ hội pháo hoa!") == "da-nang-chuan-bi-le-hoi-phao-hoa"
    assert ps.slugify("???") == "bai-viet"
    with TestClient(main.app) as client:
        seed(hub)
        long_id = "3f2a9c1b-7d4e-4a1b-9c2d-123456789abc"
        with hub.connect() as conn:
            conn.execute("UPDATE fb_drafts SET id=?, title=? WHERE id='d1'",
                         (long_id, "Đà Nẵng chuẩn bị lễ hội pháo hoa"))
        canonical = "/site/a/da-nang-chuan-bi-le-hoi-phao-hoa-3f2a9c1b7d"
        assert ps.article_path(long_id, "Đà Nẵng chuẩn bị lễ hội pháo hoa") == canonical
        assert client.get(canonical).status_code == 200
        assert f'href="{canonical}"' in client.get("/site/").text

        old = client.get(f"/site/a/{long_id}", follow_redirects=False)
        assert old.status_code == 301 and old.headers["location"] == canonical
        stale = client.get("/site/a/ten-cu-3f2a9c1b7d", follow_redirects=False)
        assert stale.status_code == 301 and stale.headers["location"] == canonical
        assert client.get("/site/a/da-nang-0000000000").status_code == 404

        # Unapproved drafts stay hidden under every URL form.
        with hub.connect() as conn:
            conn.execute("UPDATE fb_drafts SET review_status='held'")
        assert client.get(canonical, follow_redirects=False).status_code == 404
        assert client.get(f"/site/a/{long_id}", follow_redirects=False).status_code == 404


def test_public_body_drops_candidate_system_notes():
    from app.public_site import public_body
    body = ("Ban tổ chức thông báo lễ hội.\n\n"
            "Nguồn tham khảo: Báo A (https://a.example/1).\n"
            "Ghi chú hệ thống: điểm 60. Đây là bản nháp thu thập thông tin, chưa được xác minh độc lập; "
            "không dùng làm thông báo sự kiện hoặc tự động xuất bản.\n"
            "Nguồn đối chiếu bổ sung: Báo B.")
    assert public_body(body) == "Ban tổ chức thông báo lễ hội."


def test_privacy_and_data_deletion_pages(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    monkeypatch.setenv("PUBLIC_CONTACT_EMAIL", "info@example.test")
    import app.public_site as ps
    importlib.reload(ps)
    main = load_hub_app(tmp_path, monkeypatch)
    try:
        with TestClient(main.app) as client:
            privacy = client.get("/site/privacy")
            assert privacy.status_code == 200
            assert "Chính sách quyền riêng tư" in privacy.text
            assert "mailto:info@example.test" in privacy.text
            assert "không lưu địa chỉ IP" in privacy.text
            deletion = client.get("/site/data-deletion")
            assert deletion.status_code == 200 and "Yêu cầu xóa dữ liệu" in deletion.text
            home = client.get("/site/").text
            assert 'href="/site/privacy"' in home
            # The footer must not claim a human reviewed every post.
            assert "đã qua người kiểm duyệt" not in home
    finally:
        monkeypatch.delenv("PUBLIC_CONTACT_EMAIL")
        importlib.reload(ps)
        importlib.reload(main)


def test_hub_admin_page_is_served_from_backend(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    main = load_hub_app(tmp_path, monkeypatch)
    with TestClient(main.app) as client:
        res = client.get("/hub")
        assert res.status_code == 200
        assert "Facebook Hub" in res.text and res.headers["x-frame-options"] == "DENY"
        # The page itself is public, but the API behind it still needs the key.
        assert client.get("/api/facebook-hub/dashboard").status_code == 401


def test_article_cards_have_no_nested_links(tmp_path, monkeypatch):
    import re as _re
    from fastapi.testclient import TestClient
    main = load_hub_app(tmp_path, monkeypatch)
    import app.facebook_hub as hub
    with TestClient(main.app) as client:
        seed(hub)
        home = client.get("/site/").text
        # Each card/feature is one <a>; no other <a> may open before it closes.
        for block in _re.findall(r'<a class="(?:feature|card)"[^>]*>(.*?)</a>', home, flags=_re.S):
            assert "<a " not in block
        assert 'class="chip' in home


def test_link_preview_image_and_og_tags(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    monkeypatch.setenv("SITE_DOMAIN", "tomtattin.id.vn")
    main = load_hub_app(tmp_path, monkeypatch)
    import app.facebook_hub as hub
    with TestClient(main.app) as client:
        seed(hub)
        page = client.get("/site/a/d1").text
        assert 'property="og:image" content="https://tomtattin.id.vn/site/og/' in page
        assert 'property="og:url" content="https://tomtattin.id.vn/site/a/' in page
        image_path = page.split('property="og:image" content="https://tomtattin.id.vn', 1)[1].split('"', 1)[0]
        img = client.get(image_path)
        assert img.status_code == 200 and img.headers["content-type"] == "image/png"
        assert img.content[:8] == b"\x89PNG\r\n\x1a\n"
        from PIL import Image
        import io
        assert Image.open(io.BytesIO(img.content)).size == (1200, 630)
        # Same visibility rules as the article: unapproved -> no image.
        with hub.connect() as conn:
            conn.execute("UPDATE fb_drafts SET review_status='held'")
        assert client.get(image_path).status_code == 404


def test_facebook_post_links_to_article_page_and_credits_source(monkeypatch):
    from app.facebook_publisher import build_post_fields
    from app.public_site import article_path
    item = {"draft_id": "3f2a9c1b7d4e", "title": "Lễ hội pháo hoa", "source_name": "Báo A",
            "source_url": "https://news.example/story",
            "body": "Tóm tắt ngắn.\n\nGhi chú hệ thống: nội bộ."}
    monkeypatch.setenv("SITE_DOMAIN", "tomtattin.id.vn")
    fields = build_post_fields(item)
    assert fields["link"] == "https://tomtattin.id.vn" + article_path("3f2a9c1b7d4e", "Lễ hội pháo hoa")
    assert "Nguồn: Báo A" in fields["message"] and "Ghi chú hệ thống" not in fields["message"]
    assert "/go/" not in fields["link"]  # never an affiliate link
    monkeypatch.delenv("SITE_DOMAIN")
    fallback = build_post_fields(item)
    assert "link" not in fallback and "https://news.example/story" in fallback["message"]
