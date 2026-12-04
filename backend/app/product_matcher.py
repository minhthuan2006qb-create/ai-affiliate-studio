"""Pick a related Shopee product for each approved article, via the Open API.

How a product is chosen (no AI, rule-based so it is predictable):
1. the article text is matched against TOPIC_RULES (first rule that fits wins);
2. otherwise the Page's own default keyword (fb_page_profile.shopee_keyword) is used;
3. the keyword is searched on Shopee (results cached for 12 hours), unsafe product
   kinds are filtered out, and the best-selling result with a Shopee image is used.
The product is stored as an affiliate short link tied to the article, so the
public site shows it under "Gợi ý cho bạn" and clicks are counted via /go/{code}.
Prices come from Shopee at fetch time and are labelled as such.
"""
from __future__ import annotations

import hashlib
import json
import re
import uuid
from datetime import datetime, timedelta, timezone

from .facebook_hub import connect, log, now

CACHE_HOURS = 12
# (words that must appear in the article, Shopee search keyword)
TOPIC_RULES: list[tuple[tuple[str, ...], str]] = [
    # Công nghệ
    (("iphone",), "ốp lưng iphone"),
    (("samsung", "galaxy"), "ốp lưng samsung"),
    (("tai nghe", "airpods"), "tai nghe bluetooth"),
    (("sạc dự phòng", "pin dự phòng"), "sạc dự phòng"),
    (("sạc nhanh", "củ sạc", "cáp sạc"), "củ sạc nhanh"),
    (("laptop", "macbook"), "giá đỡ laptop"),
    (("đồng hồ thông minh", "smartwatch", "apple watch"), "đồng hồ thông minh"),
    (("camera an ninh", "camera wifi", "camera giám sát"), "camera wifi"),
    (("robot hút bụi",), "robot hút bụi"),
    (("router", "wifi"), "bộ phát wifi"),
    (("bàn phím",), "bàn phím cơ"),
    (("chuột máy tính",), "chuột không dây"),
    # Nhà cửa, đời sống
    (("nồi chiên",), "nồi chiên không dầu"),
    (("tủ lạnh",), "hộp đựng thực phẩm tủ lạnh"),
    (("nồm", "độ ẩm", "ẩm mốc"), "máy hút ẩm"),
    (("muỗi",), "vợt muỗi"),
    (("lau nhà",), "cây lau nhà"),
    (("giặt", "phơi đồ", "quần áo"), "móc phơi quần áo"),
    (("nhà bếp", "nấu ăn", "món ăn", "công thức"), "dụng cụ nhà bếp"),
    (("điều hòa", "nắng nóng"), "quạt mini cầm tay"),
    (("mất ngủ", "giấc ngủ"), "gối ngủ"),
    (("cây cảnh", "trồng cây", "ban công"), "chậu trồng cây"),
    # Du lịch
    (("biển", "bãi tắm", "đảo"), "kem chống nắng"),
    (("leo núi", "trekking", "săn mây"), "balo leo núi"),
    (("cắm trại", "camping"), "lều cắm trại"),
    (("sân bay", "hành lý", "máy bay", "vé máy bay"), "vali kéo"),
    (("đà lạt", "sa pa", "sapa", "trời lạnh", "rét"), "áo khoác gió"),
    (("chụp ảnh", "check-in"), "gậy chụp ảnh"),
    # Thể thao
    (("chạy bộ", "marathon"), "giày chạy bộ"),
    (("gym", "tập luyện", "thể hình"), "dây kháng lực tập gym"),
    (("cầu lông",), "vợt cầu lông"),
    (("pickleball",), "vợt pickleball"),
    (("bóng đá", "sân cỏ", "futsal"), "giày đá bóng"),
]
# Product kinds never suggested next to news.
BLOCKED_PRODUCT = re.compile(
    r"rượu|bia|thuốc lá|vape|pod|thuốc|thực phẩm chức năng|giảm cân|tăng cân|"
    r"sinh lý|người lớn|bao cao su|cá cược|cờ bạc|vũ khí|dao găm|súng|kích dục", re.I)


def _contains(text: str, phrase: str) -> bool:
    return re.search(rf"(?<!\w){re.escape(phrase)}(?!\w)", text) is not None


def keyword_for(text: str, default: str = "") -> str:
    lower = (text or "").lower()
    for words, keyword in TOPIC_RULES:
        if any(_contains(lower, word) for word in words):
            return keyword
    return default.strip()


def ensure_matcher_schema() -> None:
    from .affiliate_tracking import ensure_affiliate_schema
    from .page_profile import ensure_page_profile_schema
    from .promotions import ensure_promotions_schema
    ensure_affiliate_schema()
    ensure_promotions_schema()
    ensure_page_profile_schema()
    with connect() as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS fb_shopee_cache (
          keyword TEXT PRIMARY KEY, fetched_at TEXT NOT NULL, products TEXT NOT NULL)""")
        cols = {row[1] for row in conn.execute("PRAGMA table_info(fb_affiliate_links)")}
        for name, decl in (("source", "TEXT NOT NULL DEFAULT 'manual'"),
                           ("external_id", "TEXT NOT NULL DEFAULT ''"),
                           ("fetched_at", "TEXT")):
            if name not in cols:
                conn.execute(f"ALTER TABLE fb_affiliate_links ADD COLUMN {name} {decl}")


def cached_search(keyword: str, search=None) -> list[dict]:
    from .shopee_api import search_products
    search = search or search_products
    cutoff = (datetime.now(timezone.utc) - timedelta(hours=CACHE_HOURS)).isoformat()
    with connect() as conn:
        row = conn.execute("SELECT * FROM fb_shopee_cache WHERE keyword=?", (keyword,)).fetchone()
    if row and row["fetched_at"] >= cutoff:
        return json.loads(row["products"])
    products = search(keyword)
    with connect() as conn:
        conn.execute("""INSERT INTO fb_shopee_cache(keyword,fetched_at,products) VALUES(?,?,?)
          ON CONFLICT(keyword) DO UPDATE SET fetched_at=excluded.fetched_at, products=excluded.products""",
          (keyword, now(), json.dumps(products, ensure_ascii=False)))
    return products


def choose_product(products: list[dict], avoid_ids: set[str]) -> dict | None:
    from .affiliate_tracking import validate_image, validate_target
    ok = []
    for product in products:
        if BLOCKED_PRODUCT.search(product["name"]) or not product.get("image_url"):
            continue
        try:
            validate_target(product["offer_link"])
            validate_image(product["image_url"])
        except Exception:
            continue
        ok.append(product)
    fresh = [p for p in ok if p["item_id"] not in avoid_ids] or ok
    return max(fresh, key=lambda p: p.get("sales", 0)) if fresh else None


def _new_code(conn) -> str:
    from .affiliate_tracking import _new_code as make
    return make(conn)


def match_products(limit: int = 20, search=None) -> dict:
    """Attach a Shopee product to recent approved articles that have none."""
    from .shopee_api import ShopeeApiError, configured
    ensure_matcher_schema()
    if search is None and not configured():
        return {"matched": 0, "skipped": "Chưa cấu hình Shopee Open API."}
    since = (datetime.now(timezone.utc) - timedelta(days=3)).isoformat()
    with connect() as conn:
        drafts = conn.execute("""SELECT d.id, d.page_id, d.title, d.body, pp.shopee_keyword
          FROM fb_drafts d JOIN fb_page_profile pp ON pp.page_id=d.page_id
          WHERE pp.shopee_enabled=1 AND d.review_status='approved' AND d.updated_at>=?
            AND NOT EXISTS (SELECT 1 FROM fb_affiliate_links l WHERE l.draft_id=d.id)
          ORDER BY d.updated_at DESC LIMIT ?""", (since, int(limit))).fetchall()
        recent = {r["external_id"] for r in conn.execute("""SELECT external_id FROM fb_affiliate_links
          WHERE source='shopee_api' ORDER BY created_at DESC LIMIT 30""")}
    matched, errors = 0, []
    for draft in drafts:
        keyword = keyword_for(f"{draft['title']} {draft['body']}", draft["shopee_keyword"])
        if not keyword:
            continue
        try:
            product = choose_product(cached_search(keyword, search), recent)
        except ShopeeApiError as exc:
            errors.append(str(exc))
            break  # same error would repeat for every article
        if not product:
            continue
        with connect() as conn:
            stamp = now()
            code = _new_code(conn)
            conn.execute("""INSERT INTO fb_affiliate_links
              (id,code,page_id,draft_id,label,target_url,enabled,created_at,updated_at,
               image_url,price_vnd,original_price_vnd,note,source,external_id,fetched_at)
              VALUES(?,?,?,?,?,?,1,?,?,?,?,NULL,?,'shopee_api',?,?)""",
              (str(uuid.uuid4()), code, draft["page_id"], draft["id"], product["name"],
               product["offer_link"], stamp, stamp, product["image_url"], product["price_vnd"],
               "Giá tham khảo từ Shopee, có thể đã thay đổi", product["item_id"], stamp))
            log(conn, "shopee.product_matched", f"{draft['id']}: {keyword} → {product['name'][:80]}")
        recent.add(product["item_id"])
        matched += 1
    return {"matched": matched, "checked": len(drafts), "errors": errors[:1]}


def import_campaigns(fetch=None) -> dict:
    """Show current Shopee sale campaigns (with affiliate links) on the deals strip."""
    from .promotions import VN_TZ
    from .shopee_api import configured, shopee_campaigns
    ensure_matcher_schema()
    if fetch is None and not configured():
        return {"imported": 0, "skipped": "Chưa cấu hình Shopee Open API."}
    campaigns = (fetch or shopee_campaigns)()
    imported = 0
    current = datetime.now(timezone.utc).timestamp()
    for c in campaigns:
        if not c["start"] or not c["end"] or c["end"] <= current or BLOCKED_PRODUCT.search(c["name"]):
            continue
        from .affiliate_tracking import validate_target
        try:
            validate_target(c["offer_link"])
        except Exception:
            continue
        key = "shopee-" + hashlib.sha256(c["offer_link"].encode()).hexdigest()[:16]
        fmt = "%Y-%m-%dT%H:%M"
        starts = datetime.fromtimestamp(c["start"], VN_TZ).strftime(fmt)
        ends = datetime.fromtimestamp(c["end"], VN_TZ).strftime(fmt)
        with connect() as conn:
            if conn.execute("SELECT 1 FROM fb_promo_events WHERE id=?", (key,)).fetchone():
                conn.execute("UPDATE fb_promo_events SET starts_at=?, ends_at=? WHERE id=?", (starts, ends, key))
                continue
            stamp = now()
            code = _new_code(conn)
            conn.execute("""INSERT INTO fb_affiliate_links
              (id,code,page_id,draft_id,label,target_url,enabled,created_at,updated_at,
               image_url,note,source,external_id,fetched_at)
              VALUES(?,?,NULL,NULL,?,?,1,?,?,'',?,'shopee_campaign',?,?)""",
              (str(uuid.uuid4()), code, c["name"], c["offer_link"], stamp, stamp,
               "Chương trình khuyến mãi của Shopee", key, stamp))
            conn.execute("""INSERT INTO fb_promo_events
              (id,kind,title,subtitle,starts_at,ends_at,link_code,enabled,created_at)
              VALUES(?,'event',?,?,?,?,?,1,?)""",
              (key, c["name"], "Ưu đãi chính thức trên Shopee", starts, ends, code, stamp))
            log(conn, "shopee.campaign_imported", c["name"])
        imported += 1
    return {"imported": imported, "seen": len(campaigns)}
