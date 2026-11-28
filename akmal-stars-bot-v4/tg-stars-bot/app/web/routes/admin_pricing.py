"""HTTP-эндпоинты: admin pricing."""

import json
from flask import Blueprint, jsonify, request

from app.config import BRAWL_STARS_PRODUCTS, ROBLOX_PRODUCTS, STANDOFF_GOLD_PRODUCTS
from app.db import get_setting, set_setting
from app.services.pricing import (
    _get_product_price_overrides,
    apply_product_price_overrides,
    get_effective_premium_old_prices,
    get_effective_premium_prices,
    get_effective_star_old_price,
    get_effective_star_price,
    get_effective_steam_rate,
)
from app.utils.validation import finite_float
from app.web.auth import require_admin


bp = Blueprint("admin_pricing", __name__)


# ==================== АДМИН: ИГРОВЫЕ ЗАЯВКИ (Brawl Stars и т.п.) ====================

# ==================== АДМИН: ЦЕНЫ (Stars, Premium, игровые товары) ====================

@bp.route("/api/admin/pricing")
@require_admin
def api_admin_pricing():
    return jsonify({
        "star_price": get_effective_star_price(),
        "star_price_old": get_effective_star_old_price(),
        "premium": get_effective_premium_prices(),
        "premium_old": get_effective_premium_old_prices(),
        "brawl_stars_products": apply_product_price_overrides(BRAWL_STARS_PRODUCTS),
        "roblox_products": apply_product_price_overrides(ROBLOX_PRODUCTS),
        "standoff_gold_products": apply_product_price_overrides(STANDOFF_GOLD_PRODUCTS),
        "steam_rate": get_effective_steam_rate(),
    })


@bp.route("/api/admin/pricing/steam-rate", methods=["POST"])
@require_admin
def api_admin_pricing_steam_rate():
    data = request.get_json(force=True) or {}
    try:
        rate = finite_float(data.get("rate"))
    except (TypeError, ValueError):
        return jsonify({"error": "invalid_input"}), 400
    if rate <= 0 or rate > 1000000:
        return jsonify({"error": "invalid_input"}), 400
    set_setting("steam_rate", rate)
    return jsonify({"ok": True, "rate": rate})


@bp.route("/api/admin/pricing/star", methods=["POST"])
@require_admin
def api_admin_pricing_star():
    data = request.get_json(force=True) or {}
    try:
        price = finite_float(data.get("price"))
    except (TypeError, ValueError):
        return jsonify({"error": "invalid_price"}), 400
    if price <= 0:
        return jsonify({"error": "invalid_price"}), 400
    old_price = data.get("old_price")
    try:
        old_price = float(old_price) if old_price not in (None, "") else None
    except (TypeError, ValueError):
        old_price = None
    if old_price is not None and old_price <= price:
        old_price = None
    set_setting("star_price", json.dumps({"price": price, "old_price": old_price}))
    return jsonify({"ok": True, "star_price": price, "star_price_old": old_price})


@bp.route("/api/admin/pricing/premium", methods=["POST"])
@require_admin
def api_admin_pricing_premium():
    data = request.get_json(force=True) or {}
    try:
        months = int(data.get("months"))
        price = finite_float(data.get("price"))
    except (TypeError, ValueError):
        return jsonify({"error": "invalid_input"}), 400
    if months not in (3, 6, 12) or price <= 0:
        return jsonify({"error": "invalid_input"}), 400
    old_price = data.get("old_price")
    try:
        old_price = float(old_price) if old_price not in (None, "") else None
    except (TypeError, ValueError):
        old_price = None
    if old_price is not None and old_price <= price:
        old_price = None

    v = get_setting("premium_prices")
    raw = {}
    if v:
        try:
            raw = json.loads(v)
        except (TypeError, ValueError, json.JSONDecodeError):
            raw = {}
    raw[str(months)] = {"price": price, "old_price": old_price}
    set_setting("premium_prices", json.dumps(raw))
    return jsonify({"ok": True, "premium": get_effective_premium_prices()})


@bp.route("/api/admin/pricing/product", methods=["POST"])
@require_admin
def api_admin_pricing_product():
    data = request.get_json(force=True) or {}
    product_id = data.get("product_id")
    try:
        price = finite_float(data.get("price"))
    except (TypeError, ValueError):
        return jsonify({"error": "invalid_price"}), 400
    if not product_id or price <= 0:
        return jsonify({"error": "invalid_input"}), 400

    all_ids = {p["id"] for p in BRAWL_STARS_PRODUCTS + ROBLOX_PRODUCTS + STANDOFF_GOLD_PRODUCTS}
    if product_id not in all_ids:
        return jsonify({"error": "unknown_product"}), 400

    old_price = data.get("old_price")
    try:
        old_price = float(old_price) if old_price not in (None, "") else None
    except (TypeError, ValueError):
        old_price = None
    if old_price is not None and old_price <= price:
        old_price = None

    overrides = _get_product_price_overrides()
    overrides[product_id] = {"price": price, "old_price": old_price}
    set_setting("product_prices", json.dumps(overrides))
    return jsonify({"ok": True, "product_id": product_id, "price": price, "old_price": old_price})
