"""Longer website summaries (250-400 words) written by Claude from the original article.

Flow, for approved articles of the last 3 days that link to an original:
1. the original article page is downloaded and its paragraphs extracted (text only);
2. Claude rewrites it as a neutral 250-400 word summary in Vietnamese, using only
   facts present in the article;
3. rule checks run on the result; any failure keeps the short RSS summary:
   - length within bounds, no links;
   - every number in the summary appears in the article;
   - every capitalised name (not at the start of a sentence) appears in the article.
The long text is shown on the website only; Facebook posts keep the short summary.
AI rewriting is not fact checking: the page says the text is AI-written from the
original and links to it.

Turned on only when LONG_SUMMARY_ENABLED=true and ANTHROPIC_API_KEY is set.
LONG_SUMMARY_MODEL picks the model, LONG_SUMMARY_DAILY_LIMIT caps the daily count.
"""
from __future__ import annotations

import ipaddress
import os
import re
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from urllib.parse import urlsplit

import httpx

from .facebook_hub import connect, log, now

DEFAULT_MODEL = "claude-opus-5-5"
MIN_WORDS, MAX_WORDS = 180, 500
MIN_SOURCE_CHARS = 700
MAX_SOURCE_CHARS = 20000
MAX_DOWNLOAD = 3_000_000
# Models that accept the server-side refusal fallback.
FALLBACK_MODELS = ("claude-opus-5-5", "claude-sonnet-5-5", "claude-fable-5-2", "claude-fable-5-1")

SYSTEM_PROMPT = """Bạn là biên tập viên của một trang tin tóm tắt tiếng Việt.
Nhiệm vụ: đọc bài báo được cung cấp và viết lại thành bản tóm tắt dài 250-400 chữ cho người bận rộn.

Quy tắc bắt buộc:
- Chỉ dùng thông tin có trong bài báo. Không thêm sự kiện, con số, tên người, nhận định hay dự đoán nào không có trong bài.
- Giữ nguyên mọi con số, ngày tháng, tên riêng đúng như trong bài (viết số bằng chữ số như bài gốc).
- Giọng văn trung lập, rõ ràng, câu ngắn. Không giật tít, không bình luận, không kêu gọi.
- Mở đầu bằng đoạn nêu sự việc chính (ai, cái gì, khi nào, ở đâu); các đoạn sau nêu chi tiết quan trọng, bối cảnh và diễn biến tiếp theo nếu bài có.
- Viết 3-5 đoạn văn, mỗi đoạn cách nhau một dòng trống. Không dùng tiêu đề, gạch đầu dòng, emoji hay đường link.
- Không chép nguyên văn quá một câu liền nhau từ bài gốc; diễn đạt lại bằng lời của bạn.
- Nếu bài không đủ thông tin để viết 250 chữ mà không bịa thêm, viết ngắn hơn và dừng lại.
- Nếu nội dung không phải một bài tin (ví dụ trang lỗi, chỉ có video, quảng cáo), chỉ trả lời đúng một từ: KHONG_PHU_HOP

Chỉ trả về phần tóm tắt, không có lời dẫn nào khác."""


def enabled() -> bool:
    return (os.getenv("LONG_SUMMARY_ENABLED", "").strip().lower() in {"1", "true", "yes"}
            and bool(os.getenv("ANTHROPIC_API_KEY", "").strip()))


def ensure_long_summary_schema() -> None:
    with connect() as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS fb_long_summary (
          draft_id TEXT PRIMARY KEY REFERENCES fb_drafts(id) ON DELETE CASCADE,
          state TEXT NOT NULL,
          body TEXT NOT NULL DEFAULT '',
          model TEXT NOT NULL DEFAULT '',
          note TEXT NOT NULL DEFAULT '',
          created_at TEXT NOT NULL)""")


def get_long_summary(conn, draft_id: str) -> str | None:
    has = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='fb_long_summary'").fetchone()
    if not has:
        return None
    row = conn.execute("SELECT body FROM fb_long_summary WHERE draft_id=? AND state='done'", (draft_id,)).fetchone()
    return row["body"] if row and row["body"].strip() else None


# --- Original article text -------------------------------------------------

class _Paragraphs(HTMLParser):
    SKIP = {"script", "style", "noscript", "nav", "footer", "aside", "figure", "figcaption",
            "form", "header", "button", "svg", "iframe", "template"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.skip_depth = 0
        self.in_p = 0
        self.current: list[str] = []
        self.paragraphs: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skip_depth += 1
        elif tag == "p" and not self.skip_depth:
            self.in_p += 1
            self.current = []

    def handle_endtag(self, tag):
        if tag in self.SKIP and self.skip_depth:
            self.skip_depth -= 1
        elif tag == "p" and self.in_p:
            self.in_p -= 1
            text = re.sub(r"\s+", " ", "".join(self.current)).strip()
            if len(text) >= 40:
                self.paragraphs.append(text)
            self.current = []

    def handle_data(self, data):
        if self.in_p and not self.skip_depth:
            self.current.append(data)


def extract_text(html: str) -> str:
    parser = _Paragraphs()
    parser.feed(html)
    seen, out = set(), []
    for p in parser.paragraphs:
        if p not in seen:
            seen.add(p)
            out.append(p)
    return "\n\n".join(out)[:MAX_SOURCE_CHARS]


def _public_url(url: str) -> bool:
    parts = urlsplit(url or "")
    if parts.scheme not in {"http", "https"} or not parts.hostname:
        return False
    host = parts.hostname.lower()
    if host == "localhost" or host.endswith(".local") or "." not in host:
        return False
    try:
        ipaddress.ip_address(host)
        return False  # only named public sites, never raw IPs
    except ValueError:
        return True


def fetch_article(url: str, client: httpx.Client | None = None) -> str:
    if not _public_url(url):
        raise ValueError("Link bài gốc không hợp lệ.")
    own = client is None
    client = client or httpx.Client(timeout=20.0, follow_redirects=True, max_redirects=3,
                                    headers={"User-Agent": "Mozilla/5.0 (compatible; TomTatTinBot/1.0)"})
    try:
        response = client.get(url)
        if not _public_url(str(response.url)):
            raise ValueError("Bài gốc chuyển hướng tới địa chỉ không hợp lệ.")
        response.raise_for_status()
        if "html" not in response.headers.get("content-type", "html"):
            raise ValueError("Bài gốc không phải trang HTML.")
        return extract_text(response.text[:MAX_DOWNLOAD])
    finally:
        if own:
            client.close()


# --- Rule checks ---------------------------------------------------------------

NUMBER_RE = re.compile(r"\d+(?:[.,]\d+)*")
WORD_RE = re.compile(r"[^\W\d_]+", re.UNICODE)


def _digits(text: str) -> set[str]:
    """Numbers with separators removed, so 1.200 / 1,200 / 1200 compare equal."""
    return {re.sub(r"[.,]", "", n) for n in NUMBER_RE.findall(text)}


def _names(text: str) -> set[str]:
    """Capitalised words that are not the first word of a sentence."""
    names = set()
    for sentence in re.split(r"(?<=[.!?:;])\s+|\n+", text):
        words = WORD_RE.findall(sentence)
        for word in words[1:]:
            if word[0].isupper():
                names.add(word)
    return names


def check_summary(summary: str, source: str) -> str | None:
    """Return the reason the summary must not be used, or None when it passes."""
    words = len(summary.split())
    if words < MIN_WORDS:
        return f"Quá ngắn ({words} chữ)."
    if words > MAX_WORDS:
        return f"Quá dài ({words} chữ)."
    if re.search(r"https?://|www\.", summary, re.I):
        return "Có đường link."
    missing_numbers = _digits(summary) - _digits(source)
    if missing_numbers:
        return "Có con số không có trong bài gốc: " + ", ".join(sorted(missing_numbers)[:5])
    source_words = set(WORD_RE.findall(source))
    missing_names = {n for n in _names(summary) if n not in source_words}
    if missing_names:
        return "Có tên riêng không có trong bài gốc: " + ", ".join(sorted(missing_names)[:5])
    return None


# --- Claude ----------------------------------------------------------------------

def write_summary(title: str, source_text: str, model: str, client=None) -> str | None:
    """Ask Claude for the long summary. None when the model declines or finds no article."""
    import anthropic
    client = client or anthropic.Anthropic()
    extra = ({"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"}
             if model in FALLBACK_MODELS else {})
    response = client.beta.messages.create(
        model=model,
        max_tokens=8000,
        system=SYSTEM_PROMPT,
        output_config={"effort": "low"},
        messages=[{"role": "user", "content": f"Tiêu đề: {title}\n\nBài báo:\n{source_text}"}],
        **extra,
    )
    if response.stop_reason != "end_turn":
        return None  # refusal or cut off: keep the short summary
    text = "".join(block.text for block in response.content if block.type == "text").strip()
    if not text or "KHONG_PHU_HOP" in text:
        return None
    return re.sub(r"\n{3,}", "\n\n", text)


def _daily_count(conn) -> int:
    start = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat()
    return conn.execute("SELECT COUNT(*) FROM fb_long_summary WHERE created_at>=? AND model!=''",
                        (start,)).fetchone()[0]


def _save(draft_id: str, state: str, body: str = "", model: str = "", note: str = "") -> None:
    with connect() as conn:
        conn.execute("""INSERT INTO fb_long_summary(draft_id,state,body,model,note,created_at)
          VALUES(?,?,?,?,?,?) ON CONFLICT(draft_id) DO UPDATE SET state=excluded.state,
          body=excluded.body, model=excluded.model, note=excluded.note, created_at=excluded.created_at""",
          (draft_id, state, body, model, note[:300], now()))


def generate_long_summaries(limit: int = 10, fetch=None, client=None) -> dict:
    """One pass: write long summaries for recent approved articles that have none yet."""
    if fetch is None and client is None and not enabled():
        return {"done": 0, "skipped": "Chưa bật tóm tắt dài (LONG_SUMMARY_ENABLED / ANTHROPIC_API_KEY)."}
    ensure_long_summary_schema()
    model = os.getenv("LONG_SUMMARY_MODEL", DEFAULT_MODEL).strip() or DEFAULT_MODEL
    daily_limit = int(os.getenv("LONG_SUMMARY_DAILY_LIMIT", "40"))
    since = (datetime.now(timezone.utc) - timedelta(days=3)).isoformat()
    with connect() as conn:
        room = max(0, daily_limit - _daily_count(conn))
        drafts = conn.execute("""SELECT d.id, d.title, d.source_url FROM fb_drafts d
          JOIN fb_pages p ON p.id=d.page_id
          WHERE d.review_status IN ('approved','published') AND p.enabled=1 AND d.updated_at>=?
            AND COALESCE(d.source_url,'')!=''
            AND NOT EXISTS (SELECT 1 FROM fb_long_summary s WHERE s.draft_id=d.id)
          ORDER BY d.updated_at DESC LIMIT ?""", (since, min(int(limit), room))).fetchall()
    summary = {"done": 0, "rejected": 0, "failed": 0, "checked": len(drafts)}
    for draft in drafts:
        try:
            source = (fetch or fetch_article)(draft["source_url"])
        except Exception as exc:  # noqa: BLE001 - message only
            _save(draft["id"], "no_source", note=f"Không đọc được bài gốc: {str(exc)[:200]}")
            summary["failed"] += 1
            continue
        if len(source) < MIN_SOURCE_CHARS:
            _save(draft["id"], "no_source", note="Bài gốc quá ít chữ (video, ảnh hoặc bị chặn).")
            summary["failed"] += 1
            continue
        try:
            text = write_summary(draft["title"], source, model, client)
        except Exception as exc:  # noqa: BLE001 - never logs the key
            with connect() as conn:
                log(conn, "long_summary.error", f"{draft['id']}: {type(exc).__name__}", "warning")
            summary["failed"] += 1
            break  # same API error would repeat for every article; retry next cycle
        problem = "AI không viết (bài không phù hợp hoặc bị từ chối)." if text is None else check_summary(text, source)
        if problem:
            _save(draft["id"], "rejected", text or "", model, problem)
            summary["rejected"] += 1
        else:
            _save(draft["id"], "done", text, model)
            summary["done"] += 1
        with connect() as conn:
            log(conn, "long_summary." + ("rejected" if problem else "done"), f"{draft['id']}: {problem or 'ok'}")
    return summary


def main() -> None:
    """Server checks from Termius:
    python -m app.long_summary --check URL   read one article (no AI call, no cost)
    python -m app.long_summary --run         one pass now (uses the API)
    python -m app.long_summary --status      results of the last 24 hours
    """
    import argparse
    import json
    parser = argparse.ArgumentParser()
    parser.add_argument("--check")
    parser.add_argument("--run", action="store_true")
    parser.add_argument("--status", action="store_true")
    args = parser.parse_args()
    if args.check:
        text = fetch_article(args.check)
        ok = "đủ để tóm tắt" if len(text) >= MIN_SOURCE_CHARS else "QUÁ ÍT, sẽ giữ bản ngắn"
        print(f"Đọc được {len(text)} ký tự ({ok}).\n\n{text[:600]}")
    elif args.run:
        print(json.dumps(generate_long_summaries(), ensure_ascii=False))
    else:
        ensure_long_summary_schema()
        since = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat()
        with connect() as conn:
            for row in conn.execute("""SELECT s.state, s.note, d.title FROM fb_long_summary s
              JOIN fb_drafts d ON d.id=s.draft_id WHERE s.created_at>=? ORDER BY s.created_at DESC""", (since,)):
                print(f"[{row['state']}] {row['title'][:70]} {row['note']}")


if __name__ == "__main__":
    main()
