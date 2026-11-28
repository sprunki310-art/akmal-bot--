"""HTTP-эндпоинты: games."""

import json
import re as _re_steam
from flask import Blueprint, jsonify, request

from app.db.admins import ADMIN_IDS
from app.db import (
    add_transaction,
    create_game_order,
    get_game_order,
    get_user,
    get_user_game_orders,
    mark_transaction_status,
    mark_user_discount_used,
    set_game_order_extra,
    set_game_order_status,
)
from app.integrations import notify as tg_notify
from app.services.catalog import _find_brawl_product, _find_roblox_product, _find_standoff_product
from app.services.discounts import _apply_discount
from app.services.game_orders import standoff_screenshot_decide
from app.services.pricing import get_effective_steam_rate, STEAM_MAX_USD, STEAM_MIN_USD
from app.utils.formatting import fmt_amount, md_escape
from app.utils.images import b64_to_bytes
from app.utils.validation import finite_float
from app.web.auth import ensure_user, require_admin, require_user
from app.web.billing import _charge_or_fail
from app.web.responses import _admin_decision_response, _json_id


bp = Blueprint("games", __name__)


@bp.route("/api/games/brawlstars/buy", methods=["POST"])
@require_user
def api_brawlstars_buy():
    tg_user = request.tg_user
    user_id = tg_user["id"]
    username = tg_user.get("username") or f"id{user_id}"
    data = request.get_json(force=True) or {}

    product_id = data.get("product_id")
    product = _find_brawl_product(product_id)
    if not product:
        return jsonify({"error": "invalid_product"}), 400

    db_user = ensure_user(tg_user)
    balance = db_user[2]
    cost, _discount_id = _apply_discount(user_id, "brawl_stars", product["price"], product_id)
    if balance < cost:
        return jsonify({"error": "not_enough_balance", "balance": balance, "cost": cost}), 400

    _fail = _charge_or_fail(user_id, cost, tg_user)
    if _fail:
        return _fail
    if _discount_id:
        mark_user_discount_used(_discount_id)
    add_transaction(user_id, -cost, "game_order", "pending", f"Brawl Stars: {product['name']}")

    order_id = create_game_order(
        user_id, username, "brawlstars", product["id"], product["name"], cost,
        status="awaiting_email"
    )

    new_balance = get_user(user_id)[2]
    return jsonify({
        "ok": True,
        "order_id": order_id,
        "product": product["name"],
        "cost": cost,
        "balance": new_balance,
    })


@bp.route("/api/games/order/<int:order_id>/email", methods=["POST"])
@require_user
def api_game_order_email(order_id):
    tg_user = request.tg_user
    user_id = tg_user["id"]
    data = request.get_json(force=True) or {}

    email = (data.get("email") or "").strip()
    if not email or "@" not in email or "." not in email.split("@")[-1]:
        return jsonify({"error": "invalid_email"}), 400

    order = get_game_order(order_id)
    if not order:
        return jsonify({"error": "not_found"}), 404
    o_id, o_user_id, o_username, o_category, o_product_id, o_product_name, o_price, o_extra, o_status = order
    if o_user_id != user_id:
        return jsonify({"error": "forbidden"}), 403
    if o_status != "awaiting_email":
        return jsonify({"error": "invalid_status"}), 400

    set_game_order_extra(order_id, {"email": email}, status="pending_admin")
    mark_transaction_status(user_id, "game_order", "pending", "success")

    caption = (
        f"🟨 *Новая заявка Brawl Stars!*\n\n"
        f"👤 Пользователь: @{o_username}\n🆔 ID: `{o_user_id}`\n"
        f"🛍 Товар: *{o_product_name}*\n💰 Сумма: *{o_price:,.0f} сум*\n"
        f"📧 Email (Supercell ID): `{email}`\n\n"
        f"🧾 Заявка №{order_id}\n"
        f"Когда выполните заказ — нажмите «Выполнено» (или откройте «Админ → Игры»)."
    )
    tg_notify.notify_admins(ADMIN_IDS, caption, reply_markup={"inline_keyboard": [[
        {"text": "✅ Выполнено", "callback_data": f"game_ok:{order_id}"},
        {"text": "❌ Отменить", "callback_data": f"game_no:{order_id}"},
    ]]})

    return jsonify({"ok": True})


@bp.route("/api/games/roblox/buy", methods=["POST"])
@require_user
def api_roblox_buy():
    tg_user = request.tg_user
    user_id = tg_user["id"]
    username = tg_user.get("username") or f"id{user_id}"
    data = request.get_json(force=True) or {}

    product_id = data.get("product_id")
    product = _find_roblox_product(product_id)
    if not product:
        return jsonify({"error": "invalid_product"}), 400

    db_user = ensure_user(tg_user)
    balance = db_user[2]
    cost, _discount_id = _apply_discount(user_id, "roblox", product["price"], product_id)
    if balance < cost:
        return jsonify({"error": "not_enough_balance", "balance": balance, "cost": cost}), 400

    _fail = _charge_or_fail(user_id, cost, tg_user)
    if _fail:
        return _fail
    if _discount_id:
        mark_user_discount_used(_discount_id)
    add_transaction(user_id, -cost, "game_order", "pending", f"Roblox: {product['name']}")

    order_id = create_game_order(
        user_id, username, "roblox", product["id"], product["name"], cost,
        status="awaiting_credentials"
    )

    new_balance = get_user(user_id)[2]
    return jsonify({
        "ok": True,
        "order_id": order_id,
        "product": product["name"],
        "cost": cost,
        "balance": new_balance,
    })


@bp.route("/api/games/order/<int:order_id>/credentials", methods=["POST"])
@require_user
def api_game_order_credentials(order_id):
    tg_user = request.tg_user
    user_id = tg_user["id"]
    data = request.get_json(force=True) or {}

    login = (data.get("login") or "").strip()[:200]
    password = (data.get("password") or "").strip()[:200]
    if not login or not password:
        return jsonify({"error": "invalid_login"}), 400

    order = get_game_order(order_id)
    if not order:
        return jsonify({"error": "not_found"}), 404
    o_id, o_user_id, o_username, o_category, o_product_id, o_product_name, o_price, o_extra, o_status = order
    if o_user_id != user_id:
        return jsonify({"error": "forbidden"}), 403
    if o_status != "awaiting_credentials":
        return jsonify({"error": "invalid_status"}), 400

    set_game_order_extra(order_id, {"login": login, "password": password}, status="pending_admin")
    mark_transaction_status(user_id, "game_order", "pending", "success")

    caption = (
        f"🎮 *Новая заявка Roblox!*\n\n"
        f"👤 Пользователь: @{o_username}\n🆔 ID: `{o_user_id}`\n"
        f"🛍 Товар: *{o_product_name}*\n💰 Сумма: *{o_price:,.0f} сум*\n"
        f"👤 Логин: {md_escape(login)}\n🔑 Пароль: {md_escape(password)}\n\n"
        f"🧾 Заявка №{order_id}\n"
        f"Когда выполните заказ — нажмите «Выполнено» (или откройте «Админ → Игры»)."
    )
    tg_notify.notify_admins(ADMIN_IDS, caption, reply_markup={"inline_keyboard": [[
        {"text": "✅ Выполнено", "callback_data": f"game_ok:{order_id}"},
        {"text": "❌ Отменить", "callback_data": f"game_no:{order_id}"},
    ]]})

    return jsonify({"ok": True})


@bp.route("/api/games/steam/buy", methods=["POST"])
@require_user
def api_steam_buy():
    tg_user = request.tg_user
    user_id = tg_user["id"]
    username = tg_user.get("username") or f"id{user_id}"
    data = request.get_json(force=True) or {}

    login = (data.get("login") or "").strip()
    if not _re_steam.match(r"^[A-Za-z0-9_.\-]{2,64}$", login):
        return jsonify({"error": "invalid_login"}), 400
    try:
        usd = round(finite_float(data.get("usd")), 2)
    except (TypeError, ValueError):
        return jsonify({"error": "invalid_amount"}), 400
    if usd < STEAM_MIN_USD or usd > STEAM_MAX_USD:
        return jsonify({"error": "invalid_amount", "min": STEAM_MIN_USD, "max": STEAM_MAX_USD}), 400

    rate = get_effective_steam_rate()
    cost = round(usd * rate)

    db_user = ensure_user(tg_user)
    balance = db_user[2]
    if balance < cost:
        return jsonify({"error": "not_enough_balance", "balance": balance, "cost": cost}), 400

    usd_txt = f"{usd:g}"
    _fail = _charge_or_fail(user_id, cost, tg_user)
    if _fail:
        return _fail
    add_transaction(user_id, -cost, "game_order", "success", f"Steam: ${usd_txt} → {login}")
    order_id = create_game_order(
        user_id, username, "steam", "steam_topup", f"Пополнение Steam ${usd_txt}", cost,
        extra={"login": login, "usd": usd, "rate": rate}, status="pending_admin"
    )

    caption = (
        f"🎮 *Новая заявка: пополнение Steam!*\n\n"
        f"👤 Пользователь: @{md_escape(username)} · 🆔 `{user_id}`\n"
        f"🔑 Логин Steam: `{login}`\n"
        f"💵 Сумма пополнения: *${usd_txt}*\n"
        f"💱 Курс: $1 = {fmt_amount(rate)} сум\n"
        f"💰 К оплате: *{fmt_amount(cost)} сум*\n\n"
        f"🧾 Заявка №{order_id}"
    )
    keyboard = {"inline_keyboard": [[
        {"text": "✅ Выполнено", "callback_data": f"game_ok:{order_id}"},
        {"text": "❌ Отменить", "callback_data": f"game_no:{order_id}"},
    ]]}
    for admin_id in ADMIN_IDS:
        tg_notify.send_message(admin_id, caption, reply_markup=keyboard)

    return jsonify({
        "ok": True, "order_id": order_id, "login": login, "usd": usd, "rate": rate,
        "cost": cost, "balance": get_user(user_id)[2],
    })


@bp.route("/api/games/standoff/buy", methods=["POST"])
@require_user
def api_standoff_buy():
    tg_user = request.tg_user
    user_id = tg_user["id"]
    username = tg_user.get("username") or f"id{user_id}"
    data = request.get_json(force=True) or {}

    product_id = data.get("product_id")
    product = _find_standoff_product(product_id)
    if not product:
        return jsonify({"error": "invalid_product"}), 400

    db_user = ensure_user(tg_user)
    balance = db_user[2]
    cost, _discount_id = _apply_discount(user_id, "standoff_gold", product["price"], product_id)
    if balance < cost:
        return jsonify({"error": "not_enough_balance", "balance": balance, "cost": cost}), 400

    _fail = _charge_or_fail(user_id, cost, tg_user)
    if _fail:
        return _fail
    if _discount_id:
        mark_user_discount_used(_discount_id)
    add_transaction(user_id, -cost, "game_order", "success", f"Standoff Golda: {product['name']}")

    order_id = create_game_order(
        user_id, username, "standoff", product["id"], product["name"], cost,
        status="pending_admin"
    )

    caption = (
        f"🔫 *Новая заявка Standoff Golda!*\n\n"
        f"👤 Пользователь: @{username}\n🆔 ID: `{user_id}`\n"
        f"💎 Количество: *{product['name']}*\n💰 Сумма: *{cost:,.0f} сум*\n\n"
        f"🧾 Заявка №{order_id}\n"
        f"Откройте раздел «Админ → Игры» в мини-аппе и укажите скин, который должен выставить покупатель."
    )
    tg_notify.notify_admins(ADMIN_IDS, caption, reply_markup={"inline_keyboard": [[
        {"text": "❌ Отменить заявку", "callback_data": f"game_no:{order_id}"},
    ]]})

    new_balance = get_user(user_id)[2]
    return jsonify({
        "ok": True,
        "order_id": order_id,
        "product": product["name"],
        "cost": cost,
        "balance": new_balance,
    })


@bp.route("/api/admin/standoff/skin", methods=["POST"])
@require_admin
def api_admin_standoff_skin():
    data = request.get_json(force=True) or {}
    try:
        order_id = int(data.get("id"))
    except (TypeError, ValueError):
        return jsonify({"error": "invalid_input"}), 400

    skin_name = (data.get("skin_name") or "").strip()[:200]
    try:
        skin_price = finite_float(data.get("skin_price"))
    except (TypeError, ValueError):
        skin_price = None
    if not skin_name or not skin_price or skin_price <= 0:
        return jsonify({"error": "invalid_input"}), 400

    order = get_game_order(order_id)
    if not order:
        return jsonify({"error": "not_found"}), 404
    o_id, o_user_id, o_username, o_category, o_product_id, o_product_name, o_price, o_extra, o_status = order
    if o_category != "standoff" or o_status != "pending_admin":
        return jsonify({"error": "invalid_status"}), 400

    set_game_order_extra(order_id, {"skin_name": skin_name, "skin_price": skin_price}, status="awaiting_screenshot")

    tg_notify.send_message(
        o_user_id,
        f"✅ *Заявка №{order_id} принята в работу!*\n\n"
        f"Выставьте на продажу в Standoff 2 скин:\n"
        f"🎨 *{md_escape(skin_name)}*\n💰 Цена: *{skin_price:,.0f} SC*\n\n"
        f"После того как выставите — откройте вкладку «Заказы» в приложении, найдите эту заявку и "
        f"прикрепите скриншот страницы продажи."
    )
    return jsonify({"ok": True})


@bp.route("/api/games/order/<int:order_id>/screenshot", methods=["POST"])
@require_user
def api_game_order_screenshot(order_id):
    tg_user = request.tg_user
    user_id = tg_user["id"]
    data = request.get_json(force=True) or {}

    photo_b64 = data.get("photo")
    if not photo_b64:
        return jsonify({"error": "missing_screenshot"}), 400

    order = get_game_order(order_id)
    if not order:
        return jsonify({"error": "not_found"}), 404
    o_id, o_user_id, o_username, o_category, o_product_id, o_product_name, o_price, o_extra, o_status = order
    if o_user_id != user_id:
        return jsonify({"error": "forbidden"}), 403
    if o_status != "awaiting_screenshot":
        return jsonify({"error": "invalid_status"}), 400

    try:
        extra = json.loads(o_extra) if o_extra else {}
    except (TypeError, ValueError):
        extra = {}
    extra["screenshot"] = photo_b64
    set_game_order_extra(order_id, extra, status="screenshot_review")

    caption = (
        f"📸 *Скриншот по заявке №{order_id}*\n\n"
        f"👤 @{o_username} · 🆔 `{o_user_id}`\n"
        f"🎨 Скин: *{md_escape(extra.get('skin_name', '—'))}*\n💰 Цена: *{float(extra.get('skin_price', 0)):,.0f} SC*\n\n"
        f"Проверьте скриншот и примите или отклоните его."
    )
    keyboard = {"inline_keyboard": [[
        {"text": "✅ Принять", "callback_data": f"so_ok:{order_id}"},
        {"text": "❌ Отклонить", "callback_data": f"so_no:{order_id}"},
    ]]}
    photo_bytes = b64_to_bytes(photo_b64)
    if photo_bytes:
        sent = tg_notify.notify_admins_photo(ADMIN_IDS, photo_bytes, caption=caption, reply_markup=keyboard)
        if not sent:
            tg_notify.notify_admins(ADMIN_IDS, caption, reply_markup=keyboard)
    else:
        tg_notify.notify_admins(ADMIN_IDS, caption, reply_markup=keyboard)

    return jsonify({"ok": True})


@bp.route("/api/admin/standoff/screenshot/decide", methods=["POST"])
@require_admin
def api_admin_standoff_screenshot_decide():
    data = request.get_json(force=True) or {}
    order_id = _json_id(data)
    action = data.get("action")
    if order_id is None or action not in ("confirm", "reject"):
        return jsonify({"error": "invalid_input"}), 400
    return _admin_decision_response(standoff_screenshot_decide(order_id, action, request.tg_user["id"]))


@bp.route("/api/admin/standoff/stage", methods=["POST"])
@require_admin
def api_admin_standoff_stage():
    data = request.get_json(force=True) or {}
    try:
        order_id = int(data.get("id"))
    except (TypeError, ValueError):
        return jsonify({"error": "invalid_input"}), 400
    stage = data.get("stage")

    order = get_game_order(order_id)
    if not order:
        return jsonify({"error": "not_found"}), 404
    o_id, o_user_id, o_username, o_category, o_product_id, o_product_name, o_price, o_extra, o_status = order
    if o_category != "standoff":
        return jsonify({"error": "invalid_status"}), 400

    # Строгий порядок этапов — нельзя перепрыгнуть или отступить назад
    next_stage = {"in_progress": "bought", "bought": "transferred", "transferred": "done"}
    if next_stage.get(o_status) != stage:
        return jsonify({"error": "invalid_status"}), 400

    admin_id = request.tg_user["id"]
    set_game_order_status(order_id, stage, admin_id)

    messages = {
        "bought": f"🛒 *Заявка №{order_id}:* ваш скин выкуплен. Голда готовится к передаче.",
        "transferred": f"📦 *Заявка №{order_id}:* заявка передана поставщику голды. Ожидайте зачисления.",
        "done": f"✅ *Заявка №{order_id} выполнена!* 💎 {o_product_name} зачислены на ваш аккаунт. Спасибо за покупку! 🙌",
    }
    tg_notify.send_message(o_user_id, messages[stage])
    return jsonify({"ok": True})


# ==================== МОИ ИГРОВЫЕ ЗАЯВКИ (для вкладки «Заказы» в Mini App) ====================

@bp.route("/api/games/my-orders")
@require_user
def api_games_my_orders():
    user_id = request.tg_user["id"]
    rows = get_user_game_orders(user_id)
    orders = []
    for r in rows:
        o_id, o_category, o_product_id, o_product_name, o_price, o_extra, o_status, o_created_at, o_updated_at = r
        try:
            extra = json.loads(o_extra) if o_extra else {}
        except (TypeError, ValueError):
            extra = {}
        extra.pop("screenshot", None)  # скрин не нужен в списке заказов
        extra.pop("password", None)    # пароль пользователю показывать повторно незачем
        orders.append({
            "id": o_id, "category": o_category, "product_id": o_product_id,
            "product_name": o_product_name, "price": o_price, "extra": extra,
            "status": o_status, "created_at": o_created_at, "updated_at": o_updated_at,
        })
    return jsonify({"orders": orders})
