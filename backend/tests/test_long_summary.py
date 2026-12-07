from __future__ import annotations

from types import SimpleNamespace

from tests.test_promotions import BROWSER, load_hub_app, seed

SOURCE = ("Ngày 5/12, Bộ Y tế cho biết Hà Nội ghi nhận 1.200 ca sốt xuất huyết trong tuần, tăng 15% so với tuần trước. "
          * 6) + "\n\nCác chuyên gia tại Hà Nội khuyên người dân diệt bọ gậy và ngủ màn mỗi đêm. " * 4


def _summary(extra: str = "") -> str:
    para = ("Bộ Y tế cho biết trong tuần qua Hà Nội ghi nhận 1.200 ca sốt xuất huyết, tăng 15% so với tuần "
            "trước đó và đây là mức cao trong năm. ")
    body = "\n\n".join([para * 3, "Người dân được khuyên diệt bọ gậy và ngủ màn mỗi đêm để phòng bệnh. " * 4,
                        para * 2 + extra])
    return body


def _client(text: str, stop: str = "end_turn", calls=None):
    def create(**kwargs):
        if calls is not None:
            calls.append(kwargs)
        return SimpleNamespace(stop_reason=stop, content=[SimpleNamespace(type="text", text=text)])
    return SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(create=create)))


def test_extract_text_keeps_article_paragraphs_only():
    from app.long_summary import extract_text
    html = ("<html><nav><p>Menu menu menu menu menu menu menu menu menu menu</p></nav><article>"
            "<p>Đoạn một của bài báo có đủ dài để được giữ lại trong kết quả.</p>"
            "<script>var x='<p>không lấy</p>';</script>"
            "<p>Đoạn hai &amp; tiếp theo của bài báo cũng đủ dài để giữ lại.</p><p>Ngắn</p></article>"
            "<footer><p>Bản quyền thuộc về tòa soạn, không sao chép dưới mọi hình thức.</p></footer></html>")
    text = extract_text(html)
    assert text.split("\n\n") == ["Đoạn một của bài báo có đủ dài để được giữ lại trong kết quả.",
                                  "Đoạn hai & tiếp theo của bài báo cũng đủ dài để giữ lại."]


def test_checks_reject_invented_numbers_names_and_links():
    from app.long_summary import check_summary
    assert check_summary(_summary(), SOURCE) is None
    assert "con số" in check_summary(_summary("Có 3.400 người nhập viện."), SOURCE)
    assert "tên riêng" in check_summary(_summary("Thông tin do bác sĩ Nguyễn Văn An đưa ra."), SOURCE)
    assert "link" in check_summary(_summary("Xem tại https://example.com."), SOURCE)
    assert "ngắn" in check_summary("Quá ngắn.", SOURCE)


def test_only_public_named_hosts_are_fetched():
    from app.long_summary import _public_url
    assert _public_url("https://vnexpress.net/abc.html")
    for bad in ("http://127.0.0.1/x", "http://localhost/x", "file:///etc/passwd", "http://intranet/x"):
        assert not _public_url(bad)


def test_generate_and_show_on_article_page(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    main = load_hub_app(tmp_path, monkeypatch)
    import app.facebook_hub as hub
    from app import long_summary as ls
    with TestClient(main.app) as client:
        seed(hub, n=3)
        # Not enabled and no fakes: nothing runs.
        assert ls.generate_long_summaries()["done"] == 0
        calls = []
        sources = {"https://news.example/0": SOURCE, "https://news.example/1": SOURCE, "https://news.example/2": "ngắn"}
        good, bad = _client(_summary(), calls=calls), _client(_summary("Có 9.999 ca tử vong."))
        result = ls.generate_long_summaries(limit=1, fetch=sources.get, client=good)
        assert result["done"] == 1 and calls[0]["output_config"] == {"effort": "low"}
        assert calls[0]["fallbacks"] == "default"
        result = ls.generate_long_summaries(fetch=sources.get, client=bad)
        assert result == {"done": 0, "rejected": 1, "failed": 1, "checked": 2}
        with hub.connect() as conn:
            states = dict(conn.execute("SELECT draft_id, state FROM fb_long_summary").fetchall())
        done = [d for d, s in states.items() if s == "done"][0]
        assert sorted(states.values()) == ["done", "no_source", "rejected"]

        client.post("/api/facebook-hub/affiliate/links", headers={"Authorization": "Bearer hub-test-key"}, json={
            "label": "Màn chống muỗi", "target_url": "https://s.shopee.vn/abc", "page_id": "p1",
            "draft_id": done, "code": "man-muoi"})
        page = client.get(f"/site/a/{done}", headers=BROWSER, follow_redirects=True).text
        assert "1.200 ca sốt xuất huyết" in page and "do AI viết lại từ bài gốc" in page
        # Product in the middle: after the first paragraph, before the last one.
        assert page.index("Bộ Y tế") < page.index("Gợi ý cho bạn") < page.index("diệt bọ gậy") < page.index("Đọc bài gốc")
        rejected = [d for d, s in states.items() if s == "rejected"][0]
        other = client.get(f"/site/a/{rejected}", headers=BROWSER, follow_redirects=True).text
        assert "9.999" not in other and "TÓM TẮT NHANH" in other


def test_refusal_keeps_short_summary():
    from app.long_summary import write_summary
    assert write_summary("t", SOURCE, "claude-opus-5-5", _client("x", stop="refusal")) is None
    assert write_summary("t", SOURCE, "claude-haiku-5-5", _client("KHONG_PHU_HOP")) is None
