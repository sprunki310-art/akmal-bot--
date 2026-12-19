"""HTTP-эндпоинты: shop."""

from flask import Blueprint, jsonify, request

from app.config import MIN_STARS
from app.db import (
    add_transaction,
    get_next_order_id,
    get_user,
    mark_transaction_status,
    update_balance,
)
from app.integrations.fragment import (
    authenticate_fragment,
    load_fragment_token,
    send_premium,
    send_stars,
)
from app.services.alerts import classify_send_error, notify_fragment_failure
from app.services.pricing import get_effective_premium_prices, get_effective_star_price
from app.services.purchases import (
    _announce_order_in_channel,
    _award_cashback,
    _resolve_recipient,
    _reward_referrer_if_first_purchase,
)
from app.web.auth import ensure_user, require_user
from app.web.billing import _charge_or_fail


bp = Blueprint("shop", __name__)


@bp.route("/api/buy/stars", methods=["POST"])
@require_user
def api_buy_stars():
    tg_user = request.tg_user
    user_id = tg_user["id"]
    data = request.get_json(force=True) or {}

    try:
        quantity = int(data.get("quantity", 0))
    except (TypeError, ValueError):
        return jsonify({"error": "invalid_quantity"}), 400

    if quantity < MIN_STARS:
        return jsonify({"error": "min_stars", "min_stars": MIN_STARS}), 400

    target_username, is_self = _resolve_recipient(tg_user, data)
    if not target_username:
        return jsonify({"error": "invalid_username"}), 400

    db_user = ensure_user(tg_user)
    balance = db_user[2]
    cost = quantity * get_effective_star_price()
    if balance < cost:
        return jsonify({"error": "not_enough_balance", "balance": balance, "cost": cost}), 400

    _fail = _charge_or_fail(user_id, cost, tg_user)
    if _fail:
        return _fail
    add_transaction(user_id, -cost, "buy_stars", "pending", f"Покупка {quantity} звёзд для @{target_username}")

    token = load_fragment_token() or authenticate_fragment()
    if not token:
        update_balance(user_id, cost)
        mark_transaction_status(user_id, "buy_stars", "pending", "failed")
        add_transaction(user_id, cost, "refund", "success", "Возврат: ошибка авторизации Fragment")
        notify_fragment_failure("auth_failed", "Не удалось войти в Fragment API (ключ, телефон, фраза или прокси) — подробности в логе",
                                f"Покупка {quantity} Stars для @{target_username} (user {user_id})")
        return jsonify({"error": "fragment_auth_failed", "balance": balance}), 502

    success, err_msg = send_stars(token, target_username, quantity)

    if not success:
        update_balance(user_id, cost)
        mark_transaction_status(user_id, "buy_stars", "pending", "failed")
        add_transaction(user_id, cost, "refund", "success", f"Возврат: {err_msg}")
        new_balance = get_user(user_id)[2]
        reason = classify_send_error(err_msg)
        notify_fragment_failure(reason, err_msg, f"Покупка {quantity} Stars для @{target_username} (user {user_id})")
        return jsonify({"error": "send_failed", "reason": reason, "balance": new_balance}), 502

    mark_transaction_status(user_id, "buy_stars", "pending", "success")
    buyer_username = tg_user.get("username") or f"id{user_id}"
    _reward_referrer_if_first_purchase(user_id, buyer_username)

    order_id = get_next_order_id()
    recipient_display = "себе" if is_self else target_username
    _announce_order_in_channel(order_id, buyer_username)

    tokens_earned, token_balance = _award_cashback(user_id, cost, f"order:{order_id}", f"{quantity} Stars")
    new_balance = get_user(user_id)[2]
    return jsonify({
        "ok": True,
        "tokens_earned": tokens_earned,
        "token_balance": token_balance,
        "stars": quantity,
        "username": target_username,
        "balance": new_balance,
        "order_id": order_id,
        "product": f"{quantity} Stars",
        "recipient": recipient_display,
        "cost": cost,
    })


# ==================== ПОКУПКА PREMIUM ====================

@bp.route("/api/buy/premium", methods=["POST"])
@require_user
def api_buy_premium():
    tg_user = request.tg_user
    user_id = tg_user["id"]
    data = request.get_json(force=True) or {}

    try:
        months = int(data.get("months", 0))
    except (TypeError, ValueError):
        return jsonify({"error": "invalid_months"}), 400

    premium_prices = get_effective_premium_prices()
    if months not in premium_prices:
        return jsonify({"error": "invalid_months"}), 400

    target_username, is_self = _resolve_recipient(tg_user, data)
    if not target_username:
        return jsonify({"error": "invalid_username"}), 400

    db_user = ensure_user(tg_user)
    balance = db_user[2]
    cost = premium_prices[months]
    if balance < cost:
        return jsonify({"error": "not_enough_balance", "balance": balance, "cost": cost}), 400

    _fail = _charge_or_fail(user_id, cost, tg_user)
    if _fail:
        return _fail
    add_transaction(user_id, -cost, "buy_premium", "pending", f"Premium {months} мес. для @{target_username}")

    token = load_fragment_token() or authenticate_fragment()
    if not token:
        update_balance(user_id, cost)
        mark_transaction_status(user_id, "buy_premium", "pending", "failed")
        add_transaction(user_id, cost, "refund", "success", "Возврат: ошибка авторизации Fragment")
        notify_fragment_failure("auth_failed", "Не удалось войти в Fragment API (ключ, телефон, фраза или прокси) — подробности в логе",
                                f"Premium {months} мес. для @{target_username} (user {user_id})")
        return jsonify({"error": "fragment_auth_failed", "balance": balance}), 502

    success, err_msg = send_premium(token, target_username, months)

    if not success:
        update_balance(user_id, cost)
        mark_transaction_status(user_id, "buy_premium", "pending", "failed")
        add_transaction(user_id, cost, "refund", "success", f"Возврат: {err_msg}")
        new_balance = get_user(user_id)[2]
        reason = classify_send_error(err_msg)
        notify_fragment_failure(reason, err_msg, f"Premium {months} мес. для @{target_username} (user {user_id})")
        return jsonify({"error": "send_failed", "reason": reason, "balance": new_balance}), 502

    mark_transaction_status(user_id, "buy_premium", "pending", "success")
    buyer_username = tg_user.get("username") or f"id{user_id}"
    _reward_referrer_if_first_purchase(user_id, buyer_username)

    order_id = get_next_order_id()
    recipient_display = "себе" if is_self else target_username
    _announce_order_in_channel(order_id, buyer_username)

    tokens_earned, token_balance = _award_cashback(user_id, cost, f"order:{order_id}", f"Premium {months} мес.")
    new_balance = get_user(user_id)[2]
    return jsonify({
        "ok": True,
        "tokens_earned": tokens_earned,
        "token_balance": token_balance,
        "months": months,
        "username": target_username,
        "balance": new_balance,
        "order_id": order_id,
        "product": f"Telegram Premium {months} мес.",
        "recipient": recipient_display,
        "cost": cost,
    })
