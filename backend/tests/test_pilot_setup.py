from __future__ import annotations

import importlib

from tests.test_auto_approval import load_hub_app


def _load(tmp_path, monkeypatch):
    main = load_hub_app(tmp_path, monkeypatch)
    import app.pilot_setup as pilot
    importlib.reload(pilot)
    import app.facebook_hub as hub
    from fastapi.testclient import TestClient
    TestClient(main.app).__enter__()  # run startup migrations
    return pilot, hub


def test_check_feed_follows_one_redirect():
    from app.pilot_setup import check_feed
    calls = []

    def fetch(url):
        calls.append(url)
        if url.startswith("https://old."):
            raise ValueError("Nguồn RSS chuyển hướng; hãy dùng thẳng địa chỉ đích: https://new.example/rss")
        return b"x"

    url, message = check_feed("https://old.example/rss", fetch,
                             lambda raw, u: [{"title": "t", "summary": "s", "url": "https://n/1"}])
    assert url == "https://new.example/rss"
    assert calls == ["https://old.example/rss", "https://new.example/rss"]
    assert "1 tin" in message

    url, message = check_feed("https://bad.example/rss", lambda u: (_ for _ in ()).throw(ValueError("HTTP 404")),
                             lambda raw, u: [])
    assert url is None and "404" in message


def test_setup_pages_keeps_facebook_name_and_adds_sources(tmp_path, monkeypatch):
    pilot, hub = _load(tmp_path, monkeypatch)
    with hub.connect() as conn:
        stamp = hub.now()
        conn.execute("""INSERT INTO fb_pages(id,name,meta_name,meta_page_id,created_at,updated_at)
          VALUES('p1','John Padilla','John Padilla','111',?,?)""", (stamp, stamp))

    def fetch(url):
        if "dantri" in url:
            raise ValueError("HTTP 403")
        return b"x"

    done = pilot.setup_pages(fetch, lambda raw, u: [{"title": "t", "summary": "s", "url": "https://n/1"}])
    assert [d["topic"] for d in done] == ["Công Nghệ Mỗi Ngày"]
    assert done[0]["sources"] == 3
    with hub.connect() as conn:
        page = conn.execute("SELECT * FROM fb_pages WHERE id='p1'").fetchone()
        assert page["name"] == "Công Nghệ Mỗi Ngày" and page["meta_name"] == "John Padilla"
        sources = conn.execute("""SELECT s.trust_level, s.publisher_group FROM fb_page_sources ps
          JOIN fb_sources s ON s.id=ps.source_id WHERE ps.page_id='p1'""").fetchall()
        assert {r["trust_level"] for r in sources} == {"established"}
        assert len({r["publisher_group"] for r in sources}) == 3
        assert conn.execute("SELECT auto_approve FROM fb_page_automation WHERE page_id='p1'").fetchone()[0] == 1
        assert conn.execute("SELECT enabled FROM fb_page_schedule_settings WHERE page_id='p1'").fetchone()[0] == 1
        assert conn.execute("SELECT auto_publish FROM fb_pages WHERE id='p1'").fetchone()[0] == 0
    # Running again is safe: matched by the stored Facebook name, nothing duplicated.
    again = pilot.setup_pages(fetch, lambda raw, u: [{"title": "t", "summary": "s", "url": "https://n/1"}])
    assert again[0]["page_id"] == "p1"
    with hub.connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM fb_page_sources WHERE page_id='p1'").fetchone()[0] == 3


def test_post_test_requires_typed_confirmation(tmp_path, monkeypatch):
    pilot, hub = _load(tmp_path, monkeypatch)
    monkeypatch.setenv("SITE_DOMAIN", "tomtattin.id.vn")
    with hub.connect() as conn:
        stamp = hub.now()
        conn.execute("""INSERT INTO fb_pages(id,name,meta_page_id,created_at,updated_at)
          VALUES('p1','Công Nghệ Mỗi Ngày','111',?,?)""", (stamp, stamp))
        conn.execute("""INSERT INTO fb_drafts(id,page_id,source_name,source_url,title,body,review_status,created_at,updated_at)
          VALUES('d1','p1','VnExpress','https://vnexpress.net/a','Tiêu đề','Tóm tắt','approved',?,?)""", (stamp, stamp))
    sent = []
    monkeypatch.setattr(pilot, "_page_token", lambda conn, pid: ("111", "tok"))
    monkeypatch.setattr(pilot, "_graph", lambda *a, **k: sent.append(a) or (True, '{"id": "111_9"}'))
    entry = {"page_id": "p1", "topic": "Công Nghệ Mỗi Ngày"}
    pilot.post_test([entry], confirm=lambda prompt: "")
    assert sent == []
    pilot.post_test([entry], confirm=lambda prompt: "DANG")
    assert len(sent) == 1 and sent[0][1] == "111/feed"
    assert sent[0][3]["link"].startswith("https://tomtattin.id.vn/site/a/")
    with hub.connect() as conn:
        row = conn.execute("SELECT state, published_post_id FROM fb_publish_schedule WHERE draft_id='d1'").fetchone()
        assert tuple(row) == ("published", "111_9")
    # A second run finds nothing new to post.
    pilot.post_test([entry], confirm=lambda prompt: "DANG")
    assert len(sent) == 1
