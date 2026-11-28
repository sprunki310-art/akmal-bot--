"""HTTP-эндпоинты: profile."""

import sqlite3
from flask import Blueprint, current_app, jsonify, request, send_from_directory

from app.config import (
    BRAWL_STARS_PRODUCTS,
    CARD_DEPOSIT_TTL_MINUTES,
    DB_NAME,
    FREEDOM_MERCHANT_ID,
    FREEDOM_SECRET_KEY,
    MANUAL_CARD_NUMBER,
    MIN_DEPOSIT,
    MIN_STARS,
    REFERRAL_BONUS,
    ROBLOX_PRODUCTS,
    SMS_WEBHOOK_SECRET,
    STANDOFF_GOLD_PRODUCTS,
    SUPPORT_USERNAME,
    TON_DEPOSIT_ADDRESS,
)
from app.db.admins import ADMIN_IDS, is_owner
from app.db import (
    get_referral_list,
    get_referral_stats,
    get_token_balance,
    get_token_settings,
    get_ton_rate,
    get_user_language,
    set_user_language,
)
from app.services.bot_info import get_bot_username
from app.services.stars import MIN_STAR_WITHDRAWAL
from app.services.discounts import _get_formatted_user_discounts
from app.services.pricing import (
    apply_product_price_overrides,
    get_effective_premium_old_prices,
    get_effective_premium_prices,
    get_effective_star_old_price,
    get_effective_star_price,
    get_effective_steam_rate,
    STEAM_MAX_USD,
    STEAM_MIN_USD,
    STEAM_QUICK_AMOUNTS,
)
from app.web.auth import ensure_user, require_user


bp = Blueprint("profile", __name__)


# ==================== СТАТИКА (сам Mini App) ====================

@bp.route("/")
def index():
    resp = send_from_directory(current_app.static_folder, "index.html")
    # Mini App всегда должен получать свежий index.html, иначе Telegram показывает старую версию из кэша
    resp.headers["Cache-Control"] = "no-cache, must-revalidate"
    return resp


@bp.route("/api/profile")
@require_user
def api_profile():
    tg_user = request.tg_user
    user_id = tg_user["id"]
    username = tg_user.get("username") or tg_user.get("first_name") or f"id{user_id}"

    db_user = ensure_user(tg_user)
    balance = db_user[2] if db_user else 0.0
    star_balance = db_user[5] if db_user and len(db_user) > 5 else 0
    lang = get_user_language(user_id)
    discounts = _get_formatted_user_discounts(user_id)

    return jsonify({
        "user_id": user_id,
        "username": username,
        "balance": balance,
        "star_balance": star_balance,
        "min_star_withdrawal": MIN_STAR_WITHDRAWAL,
        "support_username": SUPPORT_USERNAME,
        "currency": "сум",
        "language": lang,
        "is_admin": user_id in ADMIN_IDS,
        "is_owner": is_owner(user_id),
        "discounts": discounts,
        "token_balance": get_token_balance(user_id),
        "token_cashback_percent": get_token_settings()["cashback_percent"],
        "token_box_price": get_token_settings()["box_price"],
    })


@bp.route("/api/user/discounts")
@require_user
def api_user_discounts():
    user_id = request.tg_user["id"]
    return jsonify({"discounts": _get_formatted_user_discounts(user_id)})


@bp.route("/api/language", methods=["POST"])
@require_user
def api_set_language():
    user_id = request.tg_user["id"]
    data = request.get_json(force=True) or {}
    lang = data.get("lang")
    if lang not in ("ru", "uz"):
        return jsonify({"error": "invalid_lang"}), 400
    set_user_language(user_id, lang)
    return jsonify({"ok": True, "language": lang})


# ==================== ЦЕНЫ / ИНФО ДЛЯ ДЕПОЗИТА ====================

@bp.route("/api/prices")
def api_prices():
    return jsonify({
        "star_price": get_effective_star_price(),
        "star_price_old": get_effective_star_old_price(),
        "premium": get_effective_premium_prices(),
        "premium_old": get_effective_premium_old_prices(),
        "min_stars": MIN_STARS,
        "min_deposit": MIN_DEPOSIT,
        "ton_address": TON_DEPOSIT_ADDRESS or "",
        "ton_rate": get_ton_rate(),
        "manual_card": MANUAL_CARD_NUMBER,
        "card_auto_enabled": bool(MANUAL_CARD_NUMBER) and bool(SMS_WEBHOOK_SECRET),
        "freedom_enabled": bool(FREEDOM_MERCHANT_ID and FREEDOM_SECRET_KEY),
        "card_ttl_minutes": CARD_DEPOSIT_TTL_MINUTES,
        "brawl_stars_products": apply_product_price_overrides(BRAWL_STARS_PRODUCTS),
        "roblox_products": apply_product_price_overrides(ROBLOX_PRODUCTS),
        "standoff_gold_products": apply_product_price_overrides(STANDOFF_GOLD_PRODUCTS),
        "steam_rate": get_effective_steam_rate(),
        "steam_min_usd": STEAM_MIN_USD,
        "steam_max_usd": STEAM_MAX_USD,
        "steam_quick_amounts": STEAM_QUICK_AMOUNTS,
    })


# ==================== ИСТОРИЯ ЗАКАЗОВ ====================

@bp.route("/api/orders")
@require_user
def api_orders():
    user_id = request.tg_user["id"]
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute(
        """SELECT amount, type, status, description, timestamp
           FROM transactions
           WHERE user_id = ? AND type IN ('buy_stars', 'buy_premium')
           ORDER BY id DESC LIMIT 50""",
        (user_id,)
    )
    rows = cursor.fetchall()
    conn.close()

    orders = [
        {"amount": abs(r[0]), "type": r[1], "status": r[2], "description": r[3], "timestamp": r[4]}
        for r in rows
    ]
    return jsonify({"orders": orders})


@bp.route("/api/deposits/my")
@require_user
def api_deposits_my():
    """История пополнений (карта/TON/ручной перевод/Freedom) для вкладки «Пополнения» в «Заказах»."""
    user_id = request.tg_user["id"]
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute(
        """SELECT amount, status, description, timestamp
           FROM transactions
           WHERE user_id = ? AND type = 'deposit'
           ORDER BY id DESC LIMIT 50""",
        (user_id,)
    )
    rows = cursor.fetchall()
    conn.close()
    deposits = [
        {"amount": abs(r[0]), "status": r[1], "description": r[2], "timestamp": r[3]}
        for r in rows
    ]
    return jsonify({"deposits": deposits})


# ==================== РЕФЕРАЛЬНАЯ СТАТИСТИКА ====================

@bp.route("/api/referrals")
@require_user
def api_referrals():
    user_id = request.tg_user["id"]
    stats = get_referral_stats(user_id)
    recent = get_referral_list(user_id, limit=10)
    bot_username = get_bot_username()
    return jsonify({
        "count": stats["count"],
        "earned": stats["total_earned"],
        "bonus_per_referral": REFERRAL_BONUS,
        "link": f"https://t.me/{bot_username}?start=ref_{user_id}",
        "recent": [{"username": u or "—", "date": str(d)[:10]} for u, d in recent],
    })
