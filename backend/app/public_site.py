"""Public, read-only website for approved Hub articles.

Rules enforced here (keep them when editing):
- Only drafts a human reviewer approved (or that were published) are shown.
  Revoking approval makes the page disappear (404).
- "Đọc bài gốc" links point straight to the original source URL. They never
  go through an affiliate or tracking redirect.
- Affiliate blocks are always labelled "Liên kết tiếp thị" and never replace or
  wrap the original-source link. By the owner's choice a slim Shopee voucher strip
  sits above the article; the article title and summary must still be in the
  first screen. The product card comes after the "Đọc bài gốc" button. All
  affiliate links use the Hub short links (/go/{code}) so clicks are counted.
- Prices, discounts and voucher/event dates come only from what the owner
  entered; no invented badges ("bán chạy"), countdowns or scarcity claims.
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

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from .facebook_hub import connect, init_hub_db

router = APIRouter(prefix="/site", tags=["Public website"], include_in_schema=False)

PUBLIC_STATUSES = ("approved", "published")
SITE_NAME = os.getenv("PUBLIC_SITE_NAME", "Bản tin tổng hợp")
CONTACT_EMAIL = os.getenv("PUBLIC_CONTACT_EMAIL", "").strip()


def public_base_url() -> str:
    """https://<SITE_DOMAIN> when the public domain is configured, else ''."""
    domain = os.getenv("SITE_DOMAIN", "").strip().strip("/")
    return f"https://{domain}" if domain and "/" not in domain else ""
# Everything from these markers onward in an AI-written body is reviewer/internal
# material (source list, "not independently verified" note) and is rendered
# separately or dropped on the public page.
INTERNAL_MARKERS = ("\n\nNguồn tham khảo", "\n\nLưu ý: Bản viết lại bằng AI",
                    "\nGhi chú hệ thống:", "\nNguồn đối chiếu bổ sung:")
URL_RE = re.compile(r"https?://[^\s<>\"']+")
CSP = ("default-src 'none'; style-src 'unsafe-inline'; "
       "img-src 'self' data: https://*.susercontent.com https://*.shopee.vn https://*.shopeemobile.com; "
       "base-uri 'none'; form-action 'none'; frame-ancestors 'none'")

STYLE = """
:root{--bg:#0b0d12;--surface:#151922;--surface2:#1b2030;--text:#f1f5f9;--muted:#94a3b8;--line:#232a36;
--accent:#a78bfa;--grad:linear-gradient(135deg,#8b5cf6,#ec4899);--shop:linear-gradient(120deg,#ff7a18,#ee4d2d 45%,#ff2e63);
--sans:system-ui,-apple-system,"Segoe UI",Roboto,"Noto Sans",Arial,sans-serif}
*{box-sizing:border-box}html{-webkit-text-size-adjust:100%;color-scheme:dark}
body{margin:0;background:var(--bg);color:var(--text);font:16px/1.6 var(--sans)}
a{color:inherit;text-decoration:none}
.wrap{max-width:720px;margin:0 auto}
.top{position:sticky;top:0;z-index:5;background:rgba(11,13,18,.82);backdrop-filter:blur(14px);-webkit-backdrop-filter:blur(14px);border-bottom:1px solid var(--line)}
.bar{display:flex;align-items:center;justify-content:space-between;gap:10px;padding:11px 16px}
.logo{display:flex;align-items:center;gap:9px;font:800 19px var(--sans);letter-spacing:-.02em}
.mark{width:30px;height:30px;border-radius:10px;background:var(--grad);display:grid;place-items:center;color:#fff;font:900 15px var(--sans)}
.dealbtn{flex:none;font:800 13px var(--sans);color:#fff;padding:8px 13px;border-radius:999px;background:var(--shop);box-shadow:0 6px 18px rgba(238,77,45,.45)}
.cats{display:flex;gap:8px;overflow-x:auto;padding:0 16px 10px;scrollbar-width:none}.cats::-webkit-scrollbar{display:none}
.chip{flex:none;display:inline-flex;align-items:center;padding:5px 11px;border-radius:999px;font:700 12.5px/1.2 var(--sans);white-space:nowrap;
color:hsl(var(--h) 85% 78%);background:hsl(var(--h) 35% 16%);border:1px solid hsl(var(--h) 30% 24%)}
.chip.on{color:#fff;background:var(--grad);border-color:transparent}
/* affiliate: voucher strip */
.vbar{margin:12px 12px 4px;border-radius:20px;padding:12px 0;background:var(--shop);box-shadow:0 12px 30px rgba(238,77,45,.35);color:#fff;position:relative;overflow:hidden}
.vbar:after{content:"";position:absolute;right:-40px;top:-40px;width:140px;height:140px;border-radius:50%;background:rgba(255,255,255,.12);pointer-events:none}
.vh{display:flex;justify-content:space-between;align-items:center;gap:8px;padding:0 14px 8px;font:900 14px var(--sans)}
.ad{font:600 10.5px var(--sans);background:rgba(0,0,0,.22);color:#fff;padding:2px 8px;border-radius:999px;white-space:nowrap}
.vs{display:flex;gap:10px;overflow-x:auto;padding:0 14px;position:relative;z-index:1;scrollbar-width:none}.vs::-webkit-scrollbar{display:none}
.tk{flex:none;display:flex;align-items:stretch;max-width:280px;background:#fff;color:#1f1300;border-radius:14px;overflow:hidden;box-shadow:0 4px 0 rgba(0,0,0,.14)}
.tk .a{display:grid;place-items:center;padding:0 12px;min-width:74px;background:#fff1e8;color:#ee4d2d;font:900 17px/1.1 var(--sans);text-align:center;border-right:2px dashed #ffc6ad}
.tk .b{padding:8px 12px;font:600 11.5px/1.4 var(--sans);color:#6b4a3a}.tk .b strong{display:block;color:#1f1300;font:800 13px var(--sans)}
.tk code{display:inline-block;margin-top:4px;font:800 12px ui-monospace,monospace;color:#fff;background:#ee4d2d;border-radius:6px;padding:2px 7px;user-select:all}
/* affiliate: events */
.ev{display:flex;align-items:center;gap:12px;margin:10px 12px;padding:13px 14px;border-radius:18px;color:#fff;background:linear-gradient(120deg,#ff2e63,#ee4d2d 55%,#ff7a18);box-shadow:0 10px 24px rgba(255,46,99,.3)}
.ev .i{font-size:30px}.ev b{display:block;font:900 16px/1.25 var(--sans)}.ev span{font-size:12.5px;opacity:.95}
.ev .go{margin-left:auto;flex:none;background:#fff;color:#d0011b;font:800 12.5px var(--sans);padding:8px 11px;border-radius:12px}
.live{display:inline-block;font:800 10px var(--sans);letter-spacing:.06em;background:#fff;color:#d0011b;border-radius:6px;padding:1px 6px;margin-bottom:3px}
/* news */
main{padding:4px 0 8px}.pad{padding:0 16px}
.hello{padding:14px 16px 4px}.hello h1{font:900 24px/1.2 var(--sans);letter-spacing:-.02em;margin:0 0 4px}.hello p{margin:0;color:var(--muted);font-size:14px}
.feature{display:block;margin:12px 16px;padding:18px;border-radius:22px;background:linear-gradient(160deg,#1d1b33,#151922);border:1px solid #2c2846;box-shadow:0 14px 30px rgba(0,0,0,.35)}
.feature h2{font:800 22px/1.28 var(--sans);letter-spacing:-.02em;margin:10px 0 8px}.feature p{margin:0 0 10px;color:#cbd5e1;font-size:15px}
.more{display:inline-block;font:800 13.5px var(--sans);color:#fff;background:var(--grad);padding:8px 14px;border-radius:999px}
.meta{display:flex;flex-wrap:wrap;align-items:center;gap:8px;color:var(--muted);font:500 12.5px/1.4 var(--sans)}
.cat{display:inline-flex;margin:16px 0 0}
article h1{font:800 27px/1.22 var(--sans);letter-spacing:-.025em;margin:10px 0 6px}
.sum{margin:16px 0;padding:16px;border-radius:18px;background:linear-gradient(135deg,#1b1f2e,#1a1626);border:1px solid var(--line)}
.sum .lb{font:800 11px var(--sans);letter-spacing:.12em;color:var(--accent)}.sum p{margin:8px 0 0;font-size:17px;line-height:1.7;color:#e2e8f0}
.btn{display:flex;justify-content:center;align-items:center;gap:8px;padding:15px;border-radius:16px;background:var(--grad);color:#fff;font:800 16px var(--sans);box-shadow:0 10px 24px rgba(236,72,153,.32)}
.hint{text-align:center;color:var(--muted);font-size:12.5px;margin:7px 0 0}
.sources{list-style:none;padding:0;margin:14px 0 0;display:grid;gap:8px}.sources a{display:block;padding:10px 14px;border-radius:12px;background:var(--surface);border:1px solid var(--line);font:600 14px var(--sans);overflow-wrap:anywhere}
/* affiliate: product */
.ph{display:flex;align-items:center;gap:8px;margin:26px 16px 10px;font:900 17px var(--sans)}
.ph .ad{background:#ee4d2d}
.pc{margin:0 16px;border-radius:24px;padding:3px;background:var(--shop);box-shadow:0 16px 36px rgba(238,77,45,.32)}
.pin{border-radius:21px;overflow:hidden;background:var(--surface)}
.img{position:relative;display:block;aspect-ratio:16/11;background:radial-gradient(circle at 30% 20%,#fff,#ffe1d3 60%,#ffc2a8)}
.img img{width:100%;height:100%;object-fit:contain;display:block;background:#fff}
.img .ph-icon{position:absolute;inset:0;display:grid;place-items:center;font-size:84px}
.off{position:absolute;top:12px;left:12px;background:#ff2e63;color:#fff;font:900 14px var(--sans);padding:5px 10px;border-radius:10px;box-shadow:0 4px 12px rgba(255,46,99,.4)}
.pb{padding:14px 16px 16px}.why{font-size:12.5px;color:var(--muted)}.pn{font:800 18px/1.3 var(--sans);margin:2px 0 6px}
.pr{display:flex;align-items:baseline;flex-wrap:wrap;gap:8px}.pr b{font:900 24px var(--sans);color:#ff6a3d}.pr s{color:var(--muted);font-size:13px}
.save{margin-left:auto;font:800 12px var(--sans);color:#0a7a3c;background:#dcfce7;padding:3px 8px;border-radius:8px}
.buy{display:flex;justify-content:center;gap:8px;margin-top:12px;padding:14px;border-radius:14px;color:#fff;font:900 16px var(--sans);background:var(--shop);box-shadow:0 8px 20px rgba(238,77,45,.4)}
.note{text-align:center;font-size:11.5px;color:var(--muted);margin-top:8px}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:12px;padding:0 16px}
.mini{border-radius:18px;overflow:hidden;background:var(--surface);border:1px solid #3a2420;box-shadow:0 8px 20px rgba(238,77,45,.14)}
.mini .img{aspect-ratio:1/1}.mini .img .ph-icon{font-size:56px}.mini .off{font-size:12px;padding:3px 7px;top:8px;left:8px}
.mini .t{padding:9px 11px 0;font:700 13.5px/1.35 var(--sans);height:46px;overflow:hidden}.mini .pr{padding:2px 11px 0}.mini .pr b{font-size:17px}
.mini .buy{margin:9px 11px 11px;padding:10px;font-size:13.5px}
/* hot + lists */
.sec{font:900 19px var(--sans);margin:28px 16px 10px}
.hr{display:flex;gap:14px;align-items:center;margin:0 16px 10px;padding:12px;border-radius:16px;background:var(--surface);border:1px solid var(--line)}
.hr .n{flex:none;width:34px;height:34px;border-radius:11px;display:grid;place-items:center;font:900 16px var(--sans);color:#fff;background:var(--grad)}
.hr small{color:var(--muted);font-size:11.5px}.hr h3{margin:2px 0 0;font:700 15.5px/1.35 var(--sans)}.views{color:#ff6a3d;font-weight:800}
.card{display:block;margin:0 16px 10px;padding:14px;border-radius:16px;background:var(--surface);border:1px solid var(--line)}
.card h3{font:700 16.5px/1.35 var(--sans);margin:8px 0 4px}.card p{margin:0;color:var(--muted);font-size:14px;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
.empty{margin:16px;text-align:center;padding:40px 16px;border-radius:20px;border:1px dashed var(--line);color:var(--muted)}.empty b{display:block;color:var(--text);font-size:17px;margin-bottom:6px}
.back{display:inline-block;margin:22px 16px 0;font:700 14px var(--sans);color:var(--accent)}
.page{padding:6px 16px}.page h1{font:800 25px/1.25 var(--sans);margin:10px 0 12px}.page h2{font:700 17px var(--sans);margin:22px 0 6px}.page a{color:var(--accent)}
.meta .src{color:var(--accent);font-weight:700}
.pop-t{display:none}
.pop{position:fixed;left:12px;right:12px;bottom:12px;max-width:560px;margin:0 auto;z-index:50;padding:3px;border-radius:20px;
background:var(--shop);box-shadow:0 18px 40px rgba(0,0,0,.55);visibility:hidden;opacity:0;transform:translateY(130%);
animation:popin .45s ease 5s forwards}
@keyframes popin{to{visibility:visible;opacity:1;transform:none}}
.pop-t:checked+.pop{display:none}
.pop .in{display:flex;align-items:center;gap:12px;padding:12px 44px 12px 12px;border-radius:17px;background:#1a1116}
.pop .pi{flex:none;width:44px;height:44px;border-radius:13px;display:grid;place-items:center;font-size:24px;background:var(--shop)}
.pop b{display:block;font:800 15px/1.3 var(--sans)}.pop small{color:#fbcfe8;font-size:12px}
.pop .go{flex:none;margin-left:auto;padding:8px 12px;border-radius:12px;background:var(--shop);font:800 13px var(--sans);color:#fff}
.pop .x{position:absolute;top:8px;right:10px;width:30px;height:30px;display:grid;place-items:center;border-radius:50%;
background:rgba(255,255,255,.12);color:#fff;font:700 15px var(--sans);cursor:pointer}
.pop .ad{position:absolute;top:-10px;left:16px;background:#ee4d2d}
@media (prefers-reduced-motion:reduce){.pop{transform:none;animation-duration:.01s}}
footer{margin-top:36px;border-top:1px solid var(--line);padding:22px 16px 40px;color:var(--muted);font:12.5px/1.6 var(--sans)}
footer nav{margin-top:10px;display:flex;gap:14px;flex-wrap:wrap}footer nav a{font-weight:700;color:var(--accent)}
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


def _canonical(path: str) -> str:
    base = public_base_url()
    return f"{base}{path}" if base else ""


def _page(title: str, body_html: str, description: str = "", og_type: str = "website",
          current_page: str | None = None, og_image: str = "", og_url: str = "") -> HTMLResponse:
    pages = _nav_pages()
    cats = ""
    if pages:
        cats = ('<nav class="cats" aria-label="Chuyên mục">'
                + f'<a class="chip{" on" if current_page is None else ""}" style="--h:260" href="/site/">Tất cả</a>'
                + "".join(_chip(p["id"], p["name"], " on" if p["id"] == current_page else "")
                          for p in pages) + "</nav>")
    doc = f"""<!doctype html><html lang="vi"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="dark"><meta name="theme-color" content="#0b0d12">
<title>{_esc(title)}</title><meta name="description" content="{_esc(description)}">
<meta property="og:title" content="{_esc(title)}"><meta property="og:description" content="{_esc(description)}">
<meta property="og:type" content="{og_type}"><meta property="og:site_name" content="{_esc(SITE_NAME)}">{f'<meta property="og:url" content="{_esc(og_url)}"><link rel="canonical" href="{_esc(og_url)}">' if og_url else ""}{f'<meta property="og:image" content="{_esc(og_image)}"><meta property="og:image:width" content="1200"><meta property="og:image:height" content="630"><meta name="twitter:card" content="summary_large_image">' if og_image else ""}
<style>{STYLE}</style></head><body>
<header class="top"><div class="wrap"><div class="bar">
<a class="logo" href="/site/"><span class="mark">{_esc(SITE_NAME[:1].upper())}</span>{_esc(SITE_NAME)}</a>
<a class="dealbtn" href="/site/uu-dai">🔥 Săn deal</a></div>{cats}</div></header>
<main class="wrap">{body_html}</main>
<footer class="wrap">Bài viết là bản tóm tắt ngắn, được chọn lọc tự động từ các nguồn tin do trang lựa chọn
theo bộ quy tắc kiểm tra của trang; có thể được biên tập với sự hỗ trợ của AI và vẫn có thể có sai sót.
Thông tin đầy đủ và chính xác nhất nằm ở bài gốc. Mã giảm giá, sự kiện và sản phẩm Shopee là liên kết tiếp thị;
trang có thể nhận hoa hồng khi bạn mua hàng, giá bạn trả không đổi. Giá và mã có thể thay đổi theo Shopee.
<nav><a href="/site/">Trang chủ</a><a href="/site/uu-dai">Săn deal</a><a href="/site/privacy">Chính sách quyền riêng tư</a>
<a href="/site/data-deletion">Yêu cầu xóa dữ liệu</a></nav>
</footer></body></html>"""
    response = HTMLResponse(doc)
    response.headers["Content-Security-Policy"] = CSP
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    return response


def ensure_site_schema() -> None:
    init_hub_db()
    with connect() as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS fb_article_views (
          draft_id TEXT NOT NULL REFERENCES fb_drafts(id) ON DELETE CASCADE,
          view_day TEXT NOT NULL, views INTEGER NOT NULL DEFAULT 0,
          PRIMARY KEY(draft_id, view_day))""")


def _record_view(draft_id: str, user_agent: str) -> None:
    """Count one view per request (no visitor data stored). Bots and link previews are skipped."""
    from .affiliate_tracking import BOT_UA_PATTERN
    if not user_agent or BOT_UA_PATTERN.search(user_agent):
        return
    ensure_site_schema()
    day = datetime.now(VN_TZ).date().isoformat()
    with connect() as conn:
        conn.execute("""INSERT INTO fb_article_views(draft_id,view_day,views) VALUES(?,?,1)
          ON CONFLICT(draft_id,view_day) DO UPDATE SET views=views+1""", (draft_id, day))


def _short_count(n: int) -> str:
    if n >= 1000:
        return f"{n / 1000:.1f}".rstrip("0").rstrip(".").replace(".", ",") + "K"
    return str(n)


def _money(n: int | None) -> str:
    return f"{n:,}".replace(",", ".") + "đ" if n is not None else ""


def _card_meta(r, text: str, show_chip: bool = True) -> str:
    chip = _chip(r["page_id"], r["page_name"], link=False) if show_chip else ""
    return (f'<div class="meta">{chip}<span>{_esc(_when(r["updated_at"]))}</span>'
            f'<span>· {_read_minutes(text)} phút đọc</span></div>')


def _feature(r) -> str:
    text = public_body(r["body"])
    return (f'<a class="feature" href="{_esc(article_path(r["id"], r["title"]))}">{_card_meta(r, text)}'
            f'<h2>{_esc(r["title"])}</h2><p>{_esc(_summary(text, 200))}</p>'
            f'<span class="more">Đọc tóm tắt →</span></a>')


def _cards(rows, show_chip: bool = True) -> str:
    out = []
    for r in rows:
        text = public_body(r["body"])
        out.append(f'<a class="card" href="{_esc(article_path(r["id"], r["title"]))}">'
                   f'{_card_meta(r, text, show_chip)}<h3>{_esc(r["title"])}</h3>'
                   f'<p>{_esc(_summary(text, 160))}</p></a>')
    return "".join(out)


EMPTY = ('<div class="empty"><b>Chưa có bài viết</b>'
         'Tin mới sẽ xuất hiện ở đây ngay khi được chọn lọc từ các nguồn uy tín.</div>')


def _list_query(where: str = "", params: tuple = (), limit: int = 60) -> list:
    init_hub_db()
    with connect() as conn:
        return conn.execute(f"""
          SELECT d.id, d.title, d.body, d.updated_at, p.id AS page_id, p.name AS page_name
          FROM fb_drafts d JOIN fb_pages p ON p.id=d.page_id
          WHERE d.review_status IN ('approved','published') AND p.enabled=1 {where}
          ORDER BY d.updated_at DESC LIMIT {int(limit)}""", params).fetchall()


def _hot_rows(exclude: set[str], limit: int = 5) -> list:
    """Most viewed public articles over the last two days, topped up with the newest ones."""
    ensure_site_schema()
    since = (datetime.now(VN_TZ) - timedelta(days=1)).date().isoformat()
    with connect() as conn:
        rows = conn.execute("""
          SELECT d.id, d.title, d.body, d.updated_at, p.id AS page_id, p.name AS page_name,
                 COALESCE((SELECT SUM(v.views) FROM fb_article_views v
                           WHERE v.draft_id=d.id AND v.view_day>=?),0) AS recent_views
          FROM fb_drafts d JOIN fb_pages p ON p.id=d.page_id
          WHERE d.review_status IN ('approved','published') AND p.enabled=1
          ORDER BY recent_views DESC, d.updated_at DESC LIMIT 40""", (since,)).fetchall()
    return [r for r in rows if r["id"] not in exclude][:limit]


def _hot_list(rows) -> str:
    if not rows:
        return ""
    items = []
    for i, r in enumerate(rows, 1):
        views = f' · <span class="views">🔥 {_short_count(r["recent_views"])} xem</span>' if r["recent_views"] else ""
        items.append(f'<a class="hr" href="{_esc(article_path(r["id"], r["title"]))}"><span class="n">{i}</span>'
                     f'<span><small>{_esc(r["page_name"])} · {_esc(_when(r["updated_at"]))}{views}</small>'
                     f'<h3>{_esc(r["title"])}</h3></span></a>')
    return '<h2 class="sec">🔥 Đang hot</h2>' + "".join(items)


def _voucher_bar() -> str:
    from .promotions import active_vouchers
    vouchers = active_vouchers()
    if not vouchers:
        return ""
    tiles = []
    for v in vouchers:
        expiry = datetime.strptime(v["expires_on"], "%Y-%m-%d").strftime("%d/%m")
        info = " · ".join(x for x in (_esc(v["conditions"]), f"HSD {expiry}") if x)
        code = f'<br><code>{_esc(v["code"])}</code>' if v["code"] else ""
        inner = (f'<span class="a">{_esc(v["badge"])}</span><span class="b"><strong>{_esc(v["title"])}</strong>'
                 f'{info}{code}</span>')
        if v["link_code"]:
            tiles.append(f'<a class="tk" href="/go/{_esc(v["link_code"])}" rel="sponsored nofollow noopener" '
                         f'target="_blank">{inner}</a>')
        else:
            tiles.append(f'<div class="tk">{inner}</div>')
    return ('<section class="vbar" aria-label="Mã giảm giá Shopee"><div class="vh">🎟️ Mã giảm giá Shopee hôm nay'
            '<span class="ad">Liên kết tiếp thị</span></div><div class="vs">' + "".join(tiles) + "</div></section>")


def _events_block() -> str:
    from .promotions import active_events
    out = []
    for e in active_events():
        start = datetime.strptime(e["starts_at"], "%Y-%m-%dT%H:%M")
        end = datetime.strptime(e["ends_at"], "%Y-%m-%dT%H:%M")
        when = (f'{start:%H:%M} – {end:%H:%M}, {start:%d/%m}' if start.date() == end.date()
                else f'{start:%d/%m %H:%M} – {end:%d/%m %H:%M}')
        tag = "ĐANG DIỄN RA" if e["running"] else "SẮP DIỄN RA"
        icon = "⚡" if e["kind"] == "flash" else "🛍️"
        sub = f' · {_esc(e["subtitle"])}' if e["subtitle"] else ""
        body = (f'<span class="i">{icon}</span><span><span class="live">{tag}</span>'
                f'<b>{_esc(e["title"])}</b><span>{when}{sub}</span></span>')
        if e["link_code"]:
            out.append(f'<a class="ev" href="/go/{_esc(e["link_code"])}" rel="sponsored nofollow noopener" '
                       f'target="_blank">{body}<span class="go">Xem ngay</span></a>')
        else:
            out.append(f'<div class="ev">{body}</div>')
    return "".join(out)


def _product_query(conn, where: str, params: tuple, limit: int = 1) -> list:
    has_links = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='fb_affiliate_links'").fetchone()
    if not has_links:
        return []
    cols = {row[1] for row in conn.execute("PRAGMA table_info(fb_affiliate_links)")}
    extra = ("image_url, price_vnd, original_price_vnd, note" if "image_url" in cols
             else "'' AS image_url, NULL AS price_vnd, NULL AS original_price_vnd, '' AS note")
    not_campaign = "AND source!='shopee_campaign'" if "source" in cols else ""
    return conn.execute(f"""SELECT code, label, {extra} FROM fb_affiliate_links
      WHERE enabled=1 {not_campaign} AND {where}
      ORDER BY (CASE WHEN {"image_url" if "image_url" in cols else "''"}!='' THEN 0 ELSE 1 END), created_at DESC
      LIMIT {int(limit)}""", params).fetchall()


def _product_for(conn, draft_id: str | None, page_id: str | None):
    """The article's own product, else the section's default, else the newest product."""
    for where, params in (("draft_id=?", (draft_id,)),
                          ("draft_id IS NULL AND page_id=?", (page_id,)),
                          ("page_id=?", (page_id,)),
                          ("1=1", ())):
        if (where.startswith("draft_id=?") and not draft_id) or ("page_id=?" in where and not page_id):
            continue
        rows = _product_query(conn, where, params)
        if rows:
            return rows[0]
    return None


def _price_bits(p):
    price, orig = p["price_vnd"], p["original_price_vnd"]
    off = save = ""
    if price is not None and orig and orig > price:
        off = f'<span class="off">-{round((orig - price) * 100 / orig)}%</span>'
        saved = orig - price
        save = f'<span class="save">Tiết kiệm {_short_count(saved // 1000)}K</span>' if saved >= 1000 else ""
    price_html = ""
    if price is not None:
        old = f"<s>{_money(orig)}</s>" if orig and orig > price else ""
        price_html = f'<div class="pr"><b>{_money(price)}</b>{old}{save}</div>'
    return off, price_html


def _product_image(p) -> str:
    if p["image_url"]:
        return f'<img src="{_esc(p["image_url"])}" alt="{_esc(p["label"])}" loading="lazy">'
    return '<span class="ph-icon">🛍️</span>'


def _product_card(p) -> str:
    href = f'/go/{_esc(p["code"])}'
    off, price_html = _price_bits(p)
    why = f'<div class="why">{_esc(p["note"])}</div>' if p["note"] else ""
    return ('<h2 class="ph">🛍️ Gợi ý cho bạn <span class="ad">Liên kết tiếp thị</span></h2>'
            f'<div class="pc"><div class="pin"><a class="img" href="{href}" rel="sponsored nofollow noopener" target="_blank">'
            f'{off}{_product_image(p)}</a><div class="pb">{why}<div class="pn">{_esc(p["label"])}</div>{price_html}'
            f'<a class="buy" href="{href}" rel="sponsored nofollow noopener" target="_blank">Mua ngay trên Shopee ↗</a>'
            '<div class="note">Bạn không cần nhấp để đọc bài · Giá có thể thay đổi theo Shopee</div></div></div></div>')


def _mini_card(p) -> str:
    href = f'/go/{_esc(p["code"])}'
    off, price_html = _price_bits(p)
    return (f'<div class="mini"><a class="img" href="{href}" rel="sponsored nofollow noopener" target="_blank">{off}'
            f'{_product_image(p)}</a><div class="t">{_esc(p["label"])}</div>{price_html}'
            f'<a class="buy" href="{href}" rel="sponsored nofollow noopener" target="_blank">Mua trên Shopee ↗</a></div>')


def _shopee_popup() -> str:
    """Small Shopee banner that slides up after 5 seconds (CSS only, closable, never redirects).

    Shows a running Shopee event, else a voucher with a link, else nothing.
    """
    from .promotions import active_events, active_vouchers
    pick = None
    for e in active_events():
        if e["running"] and e["link_code"]:
            pick = ("🛍️", e["title"], e["subtitle"] or "Đang diễn ra trên Shopee", e["link_code"])
            break
    if pick is None:
        for v in active_vouchers():
            if v["link_code"]:
                expiry = datetime.strptime(v["expires_on"], "%Y-%m-%d").strftime("%d/%m")
                code = f"Mã {v['code']} · " if v["code"] else ""
                pick = ("🎟️", f"{v['badge']} {v['title']}", f"{code}HSD {expiry}", v["link_code"])
                break
    if pick is None:
        return ""
    icon, title, sub, code = pick
    return ('<input type="checkbox" id="popx" class="pop-t">'
            '<aside class="pop" aria-label="Ưu đãi Shopee"><span class="ad">Liên kết tiếp thị</span>'
            f'<a class="in" href="/go/{_esc(code)}" rel="sponsored nofollow noopener" target="_blank">'
            f'<span class="pi">{icon}</span><span><b>{_esc(title)}</b><small>{_esc(sub)}</small></span>'
            '<span class="go">Xem</span></a>'
            '<label class="x" for="popx" aria-label="Đóng quảng cáo">✕</label></aside>')


@router.get("/", response_class=HTMLResponse)
def site_home():
    rows = _list_query()
    parts = [_voucher_bar(), _events_block()]
    if not rows:
        parts.append(EMPTY)
    else:
        parts.append(_feature(rows[0]))
        with connect() as conn:
            product = _product_for(conn, None, None)
        if product:
            parts.append(_product_card(product))
        hot = _hot_rows({rows[0]["id"]})
        parts.append(_hot_list(hot))
        shown = {rows[0]["id"]} | {r["id"] for r in hot}
        rest = [r for r in rows if r["id"] not in shown][:12]
        if rest:
            parts.append('<h2 class="sec">🕒 Tin mới khác</h2>' + _cards(rest))
    base = public_base_url()
    return _page(SITE_NAME, "".join(parts), "Tin tóm tắt từ nguồn chọn lọc, kèm liên kết bài gốc.",
                 og_url=_canonical("/site/"), og_image=f"{base}/site/banner.png" if base else "")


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
    body = _voucher_bar() + intro + (_cards(rows, show_chip=False) if rows else EMPTY)
    return _page(f"{page['name']} · {SITE_NAME}", body,
                 f"Tin tóm tắt chuyên mục {page['name']}.", current_page=page["id"],
                 og_url=_canonical(f"/site/p/{page['id']}"))


@router.get("/uu-dai", response_class=HTMLResponse)
def site_deals():
    init_hub_db()
    with connect() as conn:
        products = _product_query(conn, "1=1", (), limit=20)
    intro = ('<section class="hello"><h1>🔥 Săn deal Shopee</h1><p>Mã giảm giá, sự kiện và sản phẩm đang giảm. '
             'Đây là liên kết tiếp thị: trang có thể nhận hoa hồng, giá bạn trả không đổi.</p></section>')
    parts = [intro, _events_block(), _voucher_bar()]
    if products:
        parts.append('<h2 class="sec">💥 Sản phẩm đang giảm</h2><div class="grid">'
                     + "".join(_mini_card(p) for p in products) + "</div>")
    if not any(parts[1:]):
        parts.append('<div class="empty"><b>Chưa có ưu đãi</b>Quay lại sau để xem mã giảm giá và sự kiện mới.</div>')
    return _page(f"Săn deal Shopee · {SITE_NAME}", "".join(parts),
                 "Mã giảm giá, flash sale và sản phẩm Shopee đang giảm.", og_url=_canonical("/site/uu-dai"))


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
def site_article(key: str, request: Request):
    init_hub_db()
    with connect() as conn:
        draft = _find_public_draft(conn, key)
        if draft is None:
            raise HTTPException(404, "Bài viết không tồn tại hoặc chưa được duyệt.")
        canonical = article_path(draft["id"], draft["title"])
        if f"/site/a/{key}" != canonical:
            # Old id links or an outdated slug after a title edit.
            return RedirectResponse(canonical, status_code=301)
        sources = _original_sources(conn, draft)
        product = _product_for(conn, draft["id"], draft["pid"])
        from .long_summary import get_long_summary
        long_text = get_long_summary(conn, draft["id"])
    _record_view(draft["id"], request.headers.get("user-agent", ""))

    text = long_text or public_body(draft["body"])
    # Order chosen by the site owner: summary, one related product, rest of the summary,
    # the original-article button, related articles, hot list; a closable Shopee banner
    # slides up after 5 seconds. The source is also linked directly in the header line,
    # so the original article is always one tap away without passing any ad.
    blocks = [b.strip() for b in re.split(r"\n\s*\n", text) if b.strip()] or [""]
    cut = max(1, len(blocks) // 2)  # the product sits in the middle of the article
    head, tail = ["\n\n".join(blocks[:cut])], blocks[cut:]
    label = "TÓM TẮT" if long_text else "TÓM TẮT NHANH"
    ai_note = ('<p class="hint">Bản tóm tắt do AI viết lại từ bài gốc và được kiểm tra tự động, '
               'vẫn có thể có sai sót. Hãy đọc bài gốc để có thông tin đầy đủ.</p>' if long_text else "")
    src_link = (f'<a class="src" href="{_esc(sources[0][0])}" rel="noopener" target="_blank">'
                f'· Nguồn: {_esc(sources[0][1])} ↗</a>' if sources else "")
    parts = [_voucher_bar(), '<article class="pad">',
             f'<div class="cat">{_chip(draft["pid"], draft["page_name"])}</div>',
             f"<h1>{_esc(draft['title'])}</h1>",
             f'<div class="meta"><span>{_esc(_when(draft["updated_at"]))}</span>'
             f'<span>· {_read_minutes(text)} phút đọc</span>{src_link}</div>',
             f'<div class="sum"><div class="lb">{label}</div>{_paragraphs(head[0])}</div></article>']
    if product:
        parts.append(_product_card(product))
    if tail:
        rest = "\n\n".join(tail)
        parts.append(f'<article class="pad"><div class="sum">{_paragraphs(rest)}</div></article>')
    if ai_note:
        parts.append(f'<div class="pad">{ai_note}</div>')
    parts.append('<div class="pad">')
    if sources:
        first_url, first_name = sources[0]
        parts.append(
            f'<a class="btn" href="{_esc(first_url)}" rel="noopener" target="_blank">'
            f'Đọc bài gốc tại {_esc(first_name)} ↗</a>'
            '<p class="hint">Đọc đầy đủ và chính xác nhất ở báo gốc</p>')
        if len(sources) > 1:
            parts.append('<ul class="sources">' + "".join(
                f'<li><a href="{_esc(u)}" rel="noopener" target="_blank">Nguồn khác: {_esc(n)} ↗</a></li>'
                for u, n in sources[1:]) + "</ul>")
    else:
        parts.append('<p class="hint">Bài này chưa có liên kết bài gốc.</p>')
    parts.append("</div>")
    hot = _hot_rows({draft["id"]})
    shown = {draft["id"]} | {r["id"] for r in hot}
    related = [r for r in _list_query("AND d.page_id=? AND d.id!=?", (draft["pid"], draft["id"]), limit=12)
               if r["id"] not in shown][:4]
    if related:
        parts.append(f'<h2 class="sec">📰 Tin liên quan · {_esc(draft["page_name"])}</h2>'
                     + _cards(related, show_chip=False))
    parts.append(_hot_list(hot))
    parts.append(f'<a class="back" href="/site/p/{_esc(draft["pid"])}">← Thêm tin {_esc(draft["page_name"])}</a>')
    parts.append(_shopee_popup())
    base = public_base_url()
    og_image = f"{base}/site/og/{canonical.rsplit('/', 1)[-1]}.png" if base else ""
    return _page(draft["title"], "".join(parts), _summary(text), "article", current_page=draft["pid"],
                 og_image=og_image, og_url=f"{base}{canonical}" if base else "")


@router.get("/banner.png", include_in_schema=False)
def site_banner():
    """Link-preview picture of the home page (used by the website intro posts)."""
    from fastapi.responses import Response
    from .og_image import render_og_png
    domain = public_base_url().removeprefix("https://") or "tomtattin"
    png = render_og_png("Bận rộn vẫn nắm tin chính: tin báo chính thống, tóm tắt đọc trong 1 phút",
                        "Tin tóm tắt · Mã giảm giá Shopee", SITE_NAME, domain)
    return Response(png, media_type="image/png",
                    headers={"Cache-Control": "public, max-age=86400", "X-Content-Type-Options": "nosniff"})


@router.get("/og/{key}.png", include_in_schema=False)
def site_article_image(key: str):
    """Link-preview picture for an approved article (same visibility rules as the page)."""
    from fastapi.responses import Response
    from .og_image import render_og_png
    init_hub_db()
    with connect() as conn:
        draft = _find_public_draft(conn, key)
    if draft is None:
        raise HTTPException(404, "Không có ảnh.")
    domain = public_base_url().removeprefix("https://") or "tomtattin"
    png = render_og_png(draft["title"], draft["page_name"], SITE_NAME, domain)
    return Response(png, media_type="image/png",
                    headers={"Cache-Control": "public, max-age=86400", "X-Content-Type-Options": "nosniff"})


@router.get("/card/{key}.png", include_in_schema=False)
def site_post_card(key: str):
    """The exact photo-post image used on Facebook for an approved article (preview)."""
    from fastapi.responses import Response
    from .facebook_photo_poster import render_for
    from .page_profile import ensure_page_profile_schema, get_profile
    init_hub_db()
    ensure_page_profile_schema()
    with connect() as conn:
        draft = _find_public_draft(conn, key)
        if draft is None:
            raise HTTPException(404, "Không có ảnh.")
        profile = get_profile(conn, draft["page_id"])
    png = render_for(dict(draft), profile)
    return Response(png, media_type="image/png",
                    headers={"Cache-Control": "public, max-age=3600", "X-Content-Type-Options": "nosniff"})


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


seo_router = APIRouter(include_in_schema=False)


@seo_router.get("/robots.txt")
def robots_txt():
    from fastapi.responses import PlainTextResponse
    base = public_base_url()
    lines = ["User-agent: *", "Allow: /site/", "Disallow: /api/", "Disallow: /hub", "Disallow: /go/"]
    if base:
        lines.append(f"Sitemap: {base}/sitemap.xml")
    return PlainTextResponse("\n".join(lines) + "\n")


@seo_router.get("/sitemap.xml")
def sitemap_xml():
    """Home, deals, topic pages and the latest public articles, for search engines."""
    from fastapi.responses import Response
    base = public_base_url()
    if not base:
        raise HTTPException(404, "Chưa cấu hình SITE_DOMAIN.")
    init_hub_db()
    with connect() as conn:
        pages = conn.execute("""SELECT p.id, MAX(d.updated_at) AS last FROM fb_pages p
          JOIN fb_drafts d ON d.page_id=p.id WHERE p.enabled=1
            AND d.review_status IN ('approved','published') GROUP BY p.id""").fetchall()
        articles = conn.execute("""SELECT d.id, d.title, d.updated_at FROM fb_drafts d
          JOIN fb_pages p ON p.id=d.page_id WHERE p.enabled=1
            AND d.review_status IN ('approved','published')
          ORDER BY d.updated_at DESC LIMIT 2000""").fetchall()
    urls = [(f"{base}/site/", None), (f"{base}/site/uu-dai", None)]
    urls += [(f"{base}/site/p/{r['id']}", r["last"]) for r in pages]
    urls += [(base + article_path(r["id"], r["title"]), r["updated_at"]) for r in articles]
    body = ['<?xml version="1.0" encoding="UTF-8"?>',
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for loc, last in urls:
        mod = f"<lastmod>{_esc(last[:10])}</lastmod>" if last else ""
        body.append(f"<url><loc>{_esc(loc)}</loc>{mod}</url>")
    body.append("</urlset>")
    return Response("\n".join(body), media_type="application/xml",
                    headers={"Cache-Control": "public, max-age=3600"})
