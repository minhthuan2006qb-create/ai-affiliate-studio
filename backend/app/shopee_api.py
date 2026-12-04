"""Minimal client for the Shopee Affiliate Open API (Vietnam, GraphQL).

Credentials come from the environment and are never logged:
    SHOPEE_AFFILIATE_APP_ID, SHOPEE_AFFILIATE_SECRET
Signature: SHA256(app_id + timestamp + exact JSON body + secret), hex.
"""
from __future__ import annotations

import hashlib
import json
import os
import time

import httpx

ENDPOINT = os.getenv("SHOPEE_AFFILIATE_ENDPOINT", "https://open-api.affiliate.shopee.vn/graphql")
ERROR_HINTS = {
    10020: "Sai App ID/Secret hoặc đồng hồ server lệch giờ.",
    10030: "Gọi quá nhiều lần; thử lại sau.",
    10031: "Bị từ chối truy cập.",
    10035: "Tài khoản chưa được cấp quyền Open API; đăng ký trong trang Shopee Affiliate.",
}


class ShopeeApiError(RuntimeError):
    pass


def credentials() -> tuple[str, str]:
    return (os.getenv("SHOPEE_AFFILIATE_APP_ID", "").strip(),
            os.getenv("SHOPEE_AFFILIATE_SECRET", "").strip())


def configured() -> bool:
    app_id, secret = credentials()
    return bool(app_id and secret)


def sign(app_id: str, timestamp: int, payload: str, secret: str) -> str:
    return hashlib.sha256(f"{app_id}{timestamp}{payload}{secret}".encode("utf-8")).hexdigest()


def call(query: str, client: httpx.Client | None = None) -> dict:
    app_id, secret = credentials()
    if not (app_id and secret):
        raise ShopeeApiError("Chưa cấu hình SHOPEE_AFFILIATE_APP_ID/SECRET.")
    payload = json.dumps({"query": query}, ensure_ascii=False, separators=(",", ":"))
    timestamp = int(time.time())
    headers = {
        "Content-Type": "application/json",
        "Authorization": (f"SHA256 Credential={app_id}, Timestamp={timestamp}, "
                          f"Signature={sign(app_id, timestamp, payload, secret)}"),
    }
    own = client is None
    client = client or httpx.Client(timeout=20.0, follow_redirects=False)
    try:
        response = client.post(ENDPOINT, content=payload.encode("utf-8"), headers=headers)
        try:
            data = response.json()
        except ValueError:
            raise ShopeeApiError(f"Shopee trả về HTTP {response.status_code} không phải JSON.") from None
    except httpx.HTTPError as exc:
        raise ShopeeApiError(f"Lỗi kết nối Shopee ({type(exc).__name__}).") from None
    finally:
        if own:
            client.close()
    errors = data.get("errors") if isinstance(data, dict) else None
    if errors:
        first = errors[0] if isinstance(errors[0], dict) else {}
        code = (first.get("extensions") or {}).get("code")
        message = str(first.get("message") or "lỗi không rõ")[:200]
        hint = ERROR_HINTS.get(code, "")
        raise ShopeeApiError(f"Shopee lỗi {code}: {message}. {hint}".strip())
    return data.get("data") or {}


def _price(value) -> int | None:
    try:
        number = int(float(str(value)))
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


def search_products(keyword: str, limit: int = 8, client=None) -> list[dict]:
    """Products for a keyword, sorted by sales. Returns normalised dicts."""
    query = ("{productOfferV2(keyword:" + json.dumps(keyword, ensure_ascii=False)
             + f",sortType:2,page:1,limit:{int(limit)})"
             "{nodes{itemId productName imageUrl offerLink productLink priceMin priceMax "
             "sales ratingStar commissionRate shopName}}}")
    nodes = ((call(query, client).get("productOfferV2") or {}).get("nodes")) or []
    products = []
    for node in nodes:
        if not isinstance(node, dict) or not node.get("offerLink") or not node.get("productName"):
            continue
        products.append({
            "item_id": str(node.get("itemId") or ""),
            "name": str(node["productName"]).strip()[:160],
            "image_url": str(node.get("imageUrl") or ""),
            "offer_link": str(node["offerLink"]),
            "price_vnd": _price(node.get("priceMin")),
            "sales": int(node.get("sales") or 0),
            "rating": str(node.get("ratingStar") or ""),
            "commission_rate": str(node.get("commissionRate") or ""),
            "shop_name": str(node.get("shopName") or ""),
        })
    return products


def shopee_campaigns(limit: int = 10, client=None) -> list[dict]:
    """Shopee-run campaign offers (sale events) with affiliate links."""
    query = (f"{{shopeeOfferV2(sortType:1,page:1,limit:{int(limit)})"
             "{nodes{offerName imageUrl offerLink periodStartTime periodEndTime commissionRate}}}")
    nodes = ((call(query, client).get("shopeeOfferV2") or {}).get("nodes")) or []
    return [{"name": str(n.get("offerName") or "").strip()[:60],
             "image_url": str(n.get("imageUrl") or ""),
             "offer_link": str(n.get("offerLink") or ""),
             "start": int(n.get("periodStartTime") or 0),
             "end": int(n.get("periodEndTime") or 0)}
            for n in nodes if isinstance(n, dict) and n.get("offerLink") and n.get("offerName")]
