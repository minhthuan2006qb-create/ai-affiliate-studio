"""Public, read-only website for approved Hub articles.

Rules enforced here (keep them when editing):
- Only drafts a human reviewer approved (or that were published) are shown.
  Revoking approval makes the page disappear (404).
- "Đọc bài gốc" links point straight to the original source URL. They never
  go through an affiliate or tracking redirect.
- Shopee products are shown in a separate, clearly labelled block after the
  original-source links; readers choose whether to click. Those links use the
  Hub short links (/go/{code}) so clicks can be counted.
- All text is HTML-escaped; only http(s) URLs are turned into links.
"""
from __future__ import annotations

import hashlib
import html
import os
import re
import unicodedata
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

from fastapi import APIRouter, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse

from .facebook_hub import connect, init_hub_db

router = APIRouter(prefix="/site", tags=["Public website"], include_in_schema=False)

PUBLIC_STATUSES = ("approved", "published")
SITE_NAME = os.getenv("PUBLIC_SITE_NAME", "Bản tin tổng hợp")
CONTACT_EMAIL = os.getenv("PUBLIC_CONTACT_EMAIL", "").strip()
# Everything from these markers onward in an AI-written body is reviewer/internal
# material (source list, "not independently verified" note) and is rendered
# separately or dropped on the public page.
INTERNAL_MARKERS = ("\n\nNguồn tham khảo", "\n\nLưu ý: Bản viết lại bằng AI",
                    "\nGhi chú hệ thống:", "\nNguồn đối chiếu bổ sung:")
URL_RE = re.compile(r"https?://[^\s<>\"']+")
CSP = ("default-src 'none'; style-src 'unsafe-inline'; img-src 'self' data:; "
       "base-uri 'none'; form-action 'none'; frame-ancestors 'none'")

STYLE = """
:root{--bg:#f6f4ef;--surface:#ffffff;--text:#16202a;--muted:#5b6774;--line:#e4dfd5;
--accent:#0d7a5f;--accent-ink:#ffffff;--accent-soft:#e3f3ec;--shadow:0 1px 2px rgba(20,30,40,.06),0 6px 20px rgba(20,30,40,.06);
--sans:system-ui,-apple-system,"Segoe UI",Roboto,"Noto Sans",Arial,sans-serif;--serif:Georgia,"Noto Serif","Times New Roman",serif}
@media(prefers-color-scheme:dark){:root{--bg:#0f1419;--surface:#171e26;--text:#e8edf2;--muted:#9aa8b6;--line:#26313d;
--accent:#5fd3ad;--accent-ink:#06261c;--accent-soft:#12352b;--shadow:0 1px 2px rgba(0,0,0,.4)}}
*{box-sizing:border-box}html{-webkit-text-size-adjust:100%}
body{margin:0;background:var(--bg);color:var(--text);font:17px/1.65 var(--sans)}
a{color:var(--accent)}
.wrap{max-width:760px;margin:0 auto;padding:0 16px}
.topbar{position:sticky;top:0;z-index:5;background:var(--bg);background:color-mix(in srgb,var(--bg) 88%,transparent);
backdrop-filter:saturate(1.4) blur(10px);-webkit-backdrop-filter:blur(10px);border-bottom:1px solid var(--line)}
.brand{display:flex;align-items:center;gap:10px;padding:12px 0 8px;text-decoration:none;color:var(--text)}
.brand svg{flex:none}.brand b{font:800 20px/1.1 var(--sans);letter-spacing:-.01em}
.brand small{display:block;color:var(--muted);font:500 12px/1.3 var(--sans)}
.cats{display:flex;gap:8px;overflow-x:auto;padding:4px 0 12px;scrollbar-width:none}.cats::-webkit-scrollbar{display:none}
.chip{--h:160;flex:none;display:inline-flex;align-items:center;gap:6px;padding:6px 12px;border-radius:999px;
font:600 13px/1 var(--sans);text-decoration:none;white-space:nowrap;
color:hsl(var(--h) 55% 32%);background:hsl(var(--h) 60% 92%);border:1px solid hsl(var(--h) 45% 84%)}
@media(prefers-color-scheme:dark){.chip{color:hsl(var(--h) 65% 78%);background:hsl(var(--h) 35% 17%);border-color:hsl(var(--h) 30% 26%)}}
.chip.all{--h:160}.chip.on{outline:2px solid currentColor;outline-offset:1px}
main.wrap{padding:18px 16px 8px}
.hello{margin:6px 0 18px}.hello h1{font:800 26px/1.2 var(--sans);margin:0 0 6px;letter-spacing:-.02em}
.hello p{margin:0;color:var(--muted);font-size:15px}
.feature{display:block;text-decoration:none;color:inherit;background:var(--surface);border:1px solid var(--line);
border-radius:18px;padding:20px 18px;box-shadow:var(--shadow);margin-bottom:16px;position:relative;overflow:hidden}
.feature:before{content:"";position:absolute;inset:0 0 auto 0;height:5px;background:hsl(var(--h,160) 55% 45%)}
.feature h2{font:800 23px/1.28 var(--serif);margin:10px 0 8px;letter-spacing:-.01em}
.feature p{margin:0 0 12px;color:var(--muted);font-size:16px}
.list{display:grid;gap:12px}
.card{display:block;text-decoration:none;color:inherit;background:var(--surface);border:1px solid var(--line);
border-radius:14px;padding:14px 16px;box-shadow:var(--shadow)}
.card h3{font:700 18px/1.35 var(--sans);margin:8px 0 6px}
.card p{margin:0;color:var(--muted);font-size:15px;line-height:1.55;display:-webkit-box;-webkit-line-clamp:3;-webkit-box-orient:vertical;overflow:hidden}
.meta{display:flex;flex-wrap:wrap;align-items:center;gap:8px;color:var(--muted);font:500 13px/1.4 var(--sans)}
.more{font:700 14px var(--sans);color:var(--accent)}
.empty{text-align:center;padding:48px 16px;background:var(--surface);border:1px dashed var(--line);border-radius:18px;color:var(--muted)}
.empty b{display:block;color:var(--text);font-size:18px;margin-bottom:6px}
article h1{font:800 28px/1.25 var(--serif);margin:12px 0 10px;letter-spacing:-.015em}
.tldr{background:var(--accent-soft);border-left:4px solid var(--accent);border-radius:12px;padding:14px 16px;margin:16px 0}
.tldr .label{font:800 12px/1 var(--sans);text-transform:uppercase;letter-spacing:.08em;color:var(--accent);margin-bottom:8px}
.tldr p{margin:0 0 10px;font:18px/1.7 var(--serif)}.tldr p:last-child{margin:0}
.btn{display:flex;align-items:center;justify-content:center;gap:8px;width:100%;margin:18px 0 6px;padding:15px 18px;
border-radius:14px;background:var(--accent);color:var(--accent-ink);font:800 16px var(--sans);text-decoration:none;box-shadow:var(--shadow)}
.hint{color:var(--muted);font-size:13px;text-align:center;margin:0 0 8px}
h2.sec{font:800 15px var(--sans);margin:26px 0 10px;text-transform:uppercase;letter-spacing:.06em;color:var(--muted)}
.sources{list-style:none;padding:0;margin:0;display:grid;gap:8px}
.sources a{display:block;padding:10px 14px;border:1px solid var(--line);border-radius:12px;background:var(--surface);
text-decoration:none;font:600 15px var(--sans);overflow-wrap:anywhere}
.products{margin-top:28px;padding-top:6px;border-top:1px solid var(--line)}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(160px,1fr));gap:10px}
.product{display:flex;flex-direction:column;justify-content:space-between;gap:10px;min-height:96px;padding:14px;
border-radius:14px;border:1px solid var(--line);background:var(--surface);color:var(--text);text-decoration:none;font:600 15px/1.4 var(--sans)}
.product span{font:700 13px var(--sans);color:#ee4d2d}
.disclose{font-size:13px;color:var(--muted);margin:0 0 12px}
.back{display:inline-block;margin:22px 0 0;font:700 14px var(--sans);text-decoration:none}
.page h1{font:800 26px/1.25 var(--sans);margin:6px 0 12px}.page h2{font:700 17px var(--sans);margin:22px 0 6px}
.page p,.page li{font-size:16px}
footer.wrap{margin-top:36px;border-top:1px solid var(--line);padding:22px 16px 40px;color:var(--muted);font:13px/1.6 var(--sans)}
footer nav{margin-top:10px;display:flex;gap:14px;flex-wrap:wrap}footer nav a{font-weight:600}
"""


SLUG_ID_LENGTH = 10


def slugify(title: str, max_length: int = 80) -> str:
    """Vietnamese title -> ASCII slug: 'Đà Nẵng mở lễ hội' -> 'da-nang-mo-le-hoi'."""
    text = (title or "").replace("Đ", "D").replace("đ", "d")
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch)).lower()
    text = re.sub(r"[^a-z0-9]+", "-", text).strip("-")
    if len(text) > max_length:
        text = text[:max_length].rsplit("-", 1)[0]
    return text or "bai-viet"


def short_id(draft_id: str) -> str:
    return draft_id.replace("-", "").lower()[:SLUG_ID_LENGTH]


def article_path(draft_id: str, title: str) -> str:
    return f"/site/a/{slugify(title)}-{short_id(draft_id)}"


def _esc(value) -> str:
    return html.escape(str(value or ""), quote=True)


def _safe_url(url: str | None) -> str | None:
    if not url:
        return None
    parts = urlsplit(url.strip())
    if parts.scheme in ("http", "https") and parts.hostname:
        return url.strip()
    return None


def _linkify(text: str) -> str:
    out, pos = [], 0
    for match in URL_RE.finditer(text):
        out.append(_esc(text[pos:match.start()]))
        url = match.group(0).rstrip(".,;:)")
        tail = match.group(0)[len(url):]
        out.append(f'<a href="{_esc(url)}" rel="noopener nofollow" target="_blank">{_esc(url)}</a>{_esc(tail)}')
        pos = match.end()
    out.append(_esc(text[pos:]))
    return "".join(out)


def public_body(body: str) -> str:
    cut = len(body)
    for marker in INTERNAL_MARKERS:
        index = body.find(marker)
        if index != -1:
            cut = min(cut, index)
    return body[:cut].strip()


def _paragraphs(text: str) -> str:
    blocks = [b.strip() for b in re.split(r"\n\s*\n", text) if b.strip()]
    return "".join("<p>" + _linkify(b).replace("\n", "<br>") + "</p>" for b in blocks)


def _summary(text: str, limit: int = 180) -> str:
    flat = re.sub(r"\s+", " ", text).strip()
    return flat if len(flat) <= limit else flat[:limit].rsplit(" ", 1)[0] + "…"


VN_TZ = timezone(timedelta(hours=7))
LOGO_SVG = ('<svg width="34" height="34" viewBox="0 0 34 34" aria-hidden="true">'
            '<rect width="34" height="34" rx="9" fill="var(--accent)"/>'
            '<path d="M9 11h16M9 17h16M9 23h10" stroke="var(--accent-ink)" stroke-width="3" '
            'stroke-linecap="round"/></svg>')


def _hue(key: str) -> int:
    """Stable colour per Page so each section keeps its own chip colour."""
    return int(hashlib.sha1((key or "").encode()).hexdigest()[:6], 16) % 360


def _when(stamp: str | None) -> str:
    if not stamp:
        return ""
    try:
        moment = datetime.fromisoformat(stamp)
    except ValueError:
        return stamp[:10]
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    delta = datetime.now(timezone.utc) - moment
    minutes = int(delta.total_seconds() // 60)
    if 0 <= minutes < 60:
        return "Vừa xong" if minutes < 2 else f"{minutes} phút trước"
    if 0 <= minutes < 24 * 60:
        return f"{minutes // 60} giờ trước"
    return moment.astimezone(VN_TZ).strftime("%d/%m/%Y")


def _read_minutes(text: str) -> int:
    return max(1, round(len(text.split()) / 200))


def _chip(page_id: str, name: str, extra: str = "", link: bool = True) -> str:
    # Inside a card (which is itself a link) the chip must be plain text:
    # nested links break the layout in browsers.
    if not link:
        return f'<span class="chip{extra}" style="--h:{_hue(page_id)}">{_esc(name)}</span>'
    return (f'<a class="chip{extra}" style="--h:{_hue(page_id)}" href="/site/p/{_esc(page_id)}">'
            f'{_esc(name)}</a>')


def _nav_pages() -> list:
    init_hub_db()
    with connect() as conn:
        return conn.execute("""
          SELECT p.id, p.name FROM fb_pages p WHERE p.enabled=1 AND EXISTS (
            SELECT 1 FROM fb_drafts d WHERE d.page_id=p.id AND d.review_status IN ('approved','published'))
          ORDER BY p.name""").fetchall()


def _page(title: str, body_html: str, description: str = "", og_type: str = "website",
          current_page: str | None = None) -> HTMLResponse:
    pages = _nav_pages()
    cats = ""
    if pages:
        cats = ('<nav class="cats" aria-label="Chuyên mục">'
                + f'<a class="chip all{" on" if current_page is None else ""}" href="/site/">Tất cả</a>'
                + "".join(_chip(p["id"], p["name"], " on" if p["id"] == current_page else "")
                          for p in pages) + "</nav>")
    doc = f"""<!doctype html><html lang="vi"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="light dark">
<title>{_esc(title)}</title><meta name="description" content="{_esc(description)}">
<meta property="og:title" content="{_esc(title)}"><meta property="og:description" content="{_esc(description)}">
<meta property="og:type" content="{og_type}"><meta property="og:site_name" content="{_esc(SITE_NAME)}">
<style>{STYLE}</style></head><body>
<header class="topbar"><div class="wrap">
<a class="brand" href="/site/">{LOGO_SVG}<span><b>{_esc(SITE_NAME)}</b><small>Tin ngắn, đọc nhanh · luôn kèm bài gốc</small></span></a>
{cats}</div></header>
<main class="wrap">{body_html}</main>
<footer class="wrap">Bài viết là bản tóm tắt ngắn, được chọn lọc tự động từ các nguồn tin do trang lựa chọn
theo bộ quy tắc kiểm tra của trang; có thể được biên tập với sự hỗ trợ của AI và vẫn có thể có sai sót.
Thông tin đầy đủ và chính xác nhất nằm ở bài gốc. Một số liên kết sản phẩm là liên kết tiếp thị;
trang có thể nhận hoa hồng khi bạn mua hàng, giá bạn trả không đổi.
<nav><a href="/site/">Trang chủ</a><a href="/site/privacy">Chính sách quyền riêng tư</a>
<a href="/site/data-deletion">Yêu cầu xóa dữ liệu</a></nav>
</footer></body></html>"""
    response = HTMLResponse(doc)
    response.headers["Content-Security-Policy"] = CSP
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    return response


def _article_list(rows, show_chip: bool = True) -> str:
    if not rows:
        return ('<div class="empty"><b>Chưa có bài viết</b>'
                'Tin mới sẽ xuất hiện ở đây ngay khi được chọn lọc từ các nguồn uy tín.</div>')
    out = []
    for index, r in enumerate(rows):
        text = public_body(r["body"])
        href = _esc(article_path(r["id"], r["title"]))
        chip = _chip(r["page_id"], r["page_name"], link=False) if show_chip else ""
        meta = (f'<div class="meta">{chip}<span>{_esc(_when(r["updated_at"]))}</span>'
                f'<span>· {_read_minutes(text)} phút đọc</span></div>')
        if index == 0:
            out.append(f'<a class="feature" style="--h:{_hue(r["page_id"])}" href="{href}">{meta}'
                       f'<h2>{_esc(r["title"])}</h2><p>{_esc(_summary(text, 220))}</p>'
                       f'<span class="more">Đọc tóm tắt →</span></a>')
        else:
            if index == 1:
                out.append('<div class="list">')
            out.append(f'<a class="card" href="{href}">{meta}<h3>{_esc(r["title"])}</h3>'
                       f'<p>{_esc(_summary(text, 200))}</p></a>')
    if len(rows) > 1:
        out.append("</div>")
    return "".join(out)


def _list_query(where: str = "", params: tuple = ()) -> list:
    init_hub_db()
    with connect() as conn:
        return conn.execute(f"""
          SELECT d.id, d.title, d.body, d.updated_at, p.id AS page_id, p.name AS page_name
          FROM fb_drafts d JOIN fb_pages p ON p.id=d.page_id
          WHERE d.review_status IN ('approved','published') AND p.enabled=1 {where}
          ORDER BY d.updated_at DESC LIMIT 100""", params).fetchall()


@router.get("/", response_class=HTMLResponse)
def site_home():
    rows = _list_query()
    intro = ('<section class="hello"><h1>Tin mới nhất</h1>'
             '<p>Tóm tắt ngắn gọn từ các nguồn tin uy tín. Muốn đọc đầy đủ, bấm “Đọc bài gốc”.</p></section>')
    return _page(SITE_NAME, intro + _article_list(rows),
                 "Tin tóm tắt từ nguồn chọn lọc, kèm liên kết bài gốc.")


@router.get("/p/{page_id}", response_class=HTMLResponse)
def site_page(page_id: str):
    init_hub_db()
    with connect() as conn:
        page = conn.execute("SELECT id, name FROM fb_pages WHERE id=? AND enabled=1",
                            (page_id,)).fetchone()
    if page is None:
        raise HTTPException(404, "Không tìm thấy chuyên mục.")
    rows = _list_query("AND d.page_id=?", (page_id,))
    intro = (f'<section class="hello"><h1>{_esc(page["name"])}</h1>'
             f'<p>{len(rows)} bài tóm tắt gần đây trong chuyên mục.</p></section>')
    return _page(f"{page['name']} · {SITE_NAME}", intro + _article_list(rows, show_chip=False),
                 f"Tin tóm tắt chuyên mục {page['name']}.", current_page=page["id"])


def _original_sources(conn, draft) -> list[tuple[str, str]]:
    found: dict[str, str] = {}
    url = _safe_url(draft["source_url"])
    if url:
        found[url] = draft["source_name"] or urlsplit(url).hostname or url
    has_processing = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='fb_item_processing'").fetchone()
    if has_processing:
        for row in conn.execute("""
          SELECT DISTINCT i.item_url, s.name FROM fb_item_processing pr
          JOIN fb_source_items i ON i.id=pr.item_id JOIN fb_sources s ON s.id=i.source_id
          WHERE pr.draft_id=? ORDER BY i.first_seen_at""", (draft["id"],)):
            url = _safe_url(row["item_url"])
            if url and url not in found:
                found[url] = row["name"]
    return list(found.items())


def _products(conn, draft_id: str) -> list:
    has_links = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='fb_affiliate_links'").fetchone()
    if not has_links:
        return []
    return conn.execute("""SELECT code, label FROM fb_affiliate_links
      WHERE draft_id=? AND enabled=1 ORDER BY created_at LIMIT 6""", (draft_id,)).fetchall()


PUBLIC_DRAFT_SQL = """
  SELECT d.*, p.name AS page_name, p.id AS pid FROM fb_drafts d
  JOIN fb_pages p ON p.id=d.page_id
  WHERE d.review_status IN ('approved','published') AND p.enabled=1 AND {cond}"""


def _find_public_draft(conn, key: str):
    """Accept the canonical '<slug>-<short id>' path or a bare draft id (old links)."""
    row = conn.execute(PUBLIC_DRAFT_SQL.format(cond="d.id=?"), (key,)).fetchone()
    if row is not None:
        return row
    tail = key.lower().rsplit("-", 1)[-1]
    if not re.fullmatch(r"[0-9a-z]{1,%d}" % SLUG_ID_LENGTH, tail):
        return None
    rows = conn.execute(
        PUBLIC_DRAFT_SQL.format(cond="lower(substr(replace(d.id,'-',''),1,?))=?") + " LIMIT 2",
        (SLUG_ID_LENGTH, tail)).fetchall()
    return rows[0] if len(rows) == 1 else None


@router.get("/a/{key}", response_class=HTMLResponse)
def site_article(key: str):
    init_hub_db()
    with connect() as conn:
        draft = _find_public_draft(conn, key)
        if draft is None:
            raise HTTPException(404, "Bài viết không tồn tại hoặc chưa được duyệt.")
        canonical = article_path(draft["id"], draft["title"])
        if f"/site/a/{key}" != canonical:
            # Old id links or an outdated slug after a title edit.
            return RedirectResponse(canonical, status_code=301)
        draft_id = draft["id"]
        sources = _original_sources(conn, draft)
        products = _products(conn, draft_id)

    text = public_body(draft["body"])
    parts = [
        "<article>",
        f'<div class="meta">{_chip(draft["pid"], draft["page_name"])}'
        f'<span>{_esc(_when(draft["updated_at"]))}</span><span>· {_read_minutes(text)} phút đọc</span></div>',
        f"<h1>{_esc(draft['title'])}</h1>",
        f'<div class="tldr"><div class="label">Tóm tắt nhanh</div>{_paragraphs(text)}</div>',
    ]
    if sources:
        first_url, first_name = sources[0]
        parts.append(
            f'<a class="btn" href="{_esc(first_url)}" rel="noopener" target="_blank">'
            f'Đọc bài gốc tại {_esc(first_name)} ↗</a>'
            '<p class="hint">Mở trang báo gốc để đọc đầy đủ và chính xác nhất.</p>')
        if len(sources) > 1:
            parts.append('<h2 class="sec">Các nguồn khác</h2><ul class="sources">' + "".join(
                f'<li><a href="{_esc(u)}" rel="noopener" target="_blank">{_esc(n)} ↗</a></li>'
                for u, n in sources[1:]) + "</ul>")
    else:
        parts.append('<p class="hint">Bài này chưa có liên kết bài gốc.</p>')
    if products:
        parts.append(
            '<section class="products"><h2 class="sec">Sản phẩm liên quan trên Shopee</h2>'
            '<p class="disclose">Liên kết tiếp thị: trang có thể nhận hoa hồng nếu bạn mua hàng. '
            'Bạn không cần nhấp để đọc bài.</p><div class="grid">' + "".join(
                f'<a class="product" href="/go/{_esc(p["code"])}" rel="sponsored nofollow noopener" '
                f'target="_blank">{_esc(p["label"])}<span>Xem trên Shopee ↗</span></a>' for p in products)
            + "</div></section>")
    parts.append(f'<a class="back" href="/site/p/{_esc(draft["pid"])}">← Thêm tin {_esc(draft["page_name"])}</a>')
    parts.append("</article>")
    return _page(draft["title"], "".join(parts), _summary(text), "article", current_page=draft["pid"])


def _contact_html() -> str:
    if CONTACT_EMAIL:
        return f'<a href="mailto:{_esc(CONTACT_EMAIL)}">{_esc(CONTACT_EMAIL)}</a>'
    return "địa chỉ email liên hệ của trang (đang được cập nhật)"


@router.get("/privacy", response_class=HTMLResponse)
def privacy_policy():
    contact = _contact_html()
    body = f"""<div class="page"><h1>Chính sách quyền riêng tư</h1>
<p class="meta">Áp dụng cho website {_esc(SITE_NAME)} và các Facebook Page do trang quản lý.</p>
<h2>1. Trang làm gì</h2>
<p>Trang tổng hợp tiêu đề và đoạn trích ngắn từ các nguồn tin công khai (RSS), kèm liên kết tới bài gốc,
và đăng các bản tóm tắt này lên website cùng các Facebook Page của trang.</p>
<h2>2. Dữ liệu của người đọc website</h2>
<ul>
<li>Trang không yêu cầu đăng ký tài khoản và không dùng cookie quảng cáo hay theo dõi.</li>
<li>Khi bạn nhấp một liên kết sản phẩm (dạng /go/...), trang ghi lại thời điểm nhấp, tên miền trang
bạn đến từ đó và một mã ẩn danh được tính từ địa chỉ IP và trình duyệt kèm một chuỗi bí mật, thay đổi
theo ngày. Trang <strong>không lưu địa chỉ IP hay thông tin trình duyệt gốc</strong>. Dữ liệu này chỉ
dùng để đếm số lượt nhấp.</li>
<li>Máy chủ có thể ghi nhật ký kỹ thuật tạm thời (ví dụ lỗi hệ thống) để vận hành và bảo mật.</li>
</ul>
<h2>3. Dữ liệu Facebook</h2>
<ul>
<li>Ứng dụng của trang chỉ kết nối với các Facebook Page do chính chủ trang quản lý, để đăng bài và kiểm
tra tình trạng kết nối.</li>
<li>Mã truy cập (token) của Page được mã hóa khi lưu trên máy chủ và không chia sẻ cho bên thứ ba.</li>
<li>Trang không thu thập thông tin cá nhân của người dùng Facebook, không đọc tin nhắn và không thu
thập danh sách người theo dõi.</li>
</ul>
<h2>4. Liên kết tiếp thị</h2>
<p>Một số liên kết sản phẩm là liên kết tiếp thị liên kết (ví dụ Shopee). Khi bạn mua hàng qua liên kết
này, trang có thể nhận hoa hồng; giá bạn trả không đổi. Sau khi rời khỏi trang, việc xử lý dữ liệu do
website đích thực hiện theo chính sách của họ.</p>
<h2>5. Chia sẻ dữ liệu</h2>
<p>Trang không bán và không chia sẻ dữ liệu cá nhân. Nếu bật tính năng biên tập bằng AI, trang chỉ gửi
tiêu đề và đoạn trích tin công khai tới nhà cung cấp AI, không gửi dữ liệu của người đọc.</p>
<h2>6. Liên hệ và xóa dữ liệu</h2>
<p>Liên hệ: {contact}. Hướng dẫn xóa dữ liệu: <a href="/site/data-deletion">xem tại đây</a>.</p></div>"""
    return _page(f"Chính sách quyền riêng tư · {SITE_NAME}", body,
                 "Chính sách quyền riêng tư của trang.")


@router.get("/data-deletion", response_class=HTMLResponse)
def data_deletion():
    contact = _contact_html()
    body = f"""<div class="page"><h1>Hướng dẫn yêu cầu xóa dữ liệu</h1>
<p>Trang không tạo tài khoản người dùng và không lưu thông tin cá nhân có thể nhận dạng trực tiếp của
người đọc hay người dùng Facebook.</p>
<h2>Người đọc website</h2>
<p>Lượt nhấp liên kết chỉ được lưu dưới dạng mã ẩn danh thay đổi theo ngày, nên trang không thể xác định
lượt nhấp nào là của bạn. Nếu vẫn muốn hỏi hoặc yêu cầu xóa, hãy gửi email tới {contact}.</p>
<h2>Người dùng Facebook</h2>
<p>Ứng dụng của trang không lưu dữ liệu cá nhân của người dùng Facebook. Nếu bạn đã cấp quyền cho ứng
dụng, bạn có thể gỡ ứng dụng trong Facebook: <em>Cài đặt và quyền riêng tư → Cài đặt → Ứng dụng và
trang web</em>, chọn ứng dụng và bấm <em>Gỡ</em>. Khi chủ Page ngắt kết nối, mã truy cập của Page bị
xóa khỏi máy chủ.</p>
<h2>Gửi yêu cầu</h2>
<p>Gửi email tới {contact} với tiêu đề “Yêu cầu xóa dữ liệu”. Trang sẽ phản hồi trong vòng 30 ngày.</p></div>"""
    return _page(f"Yêu cầu xóa dữ liệu · {SITE_NAME}", body, "Hướng dẫn yêu cầu xóa dữ liệu.")
