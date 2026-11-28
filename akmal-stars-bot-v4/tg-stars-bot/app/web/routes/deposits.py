"""HTTP-эндпоинты: deposits."""

import datetime
import hmac
import sqlite3
from flask import Blueprint, jsonify, request

from app.config import (
    CARD_DEPOSIT_TTL_MINUTES,
    DB_NAME,
    logger,
    MANUAL_CARD_NUMBER,
    MIN_DEPOSIT,
    SMS_WEBHOOK_SECRET,
)
from app.db.admins import ADMIN_IDS
from app.db import (
    add_manual_deposit,
    add_transaction,
    confirm_card_deposit,
    create_card_auto_deposit,
    expire_stale_card_deposits,
    find_pending_card_match,
    get_card_deposit,
    get_payment,
    get_user,
    update_balance,
    try_mark_payment_succeeded,
)
from app.integrations import notify as tg_notify
from app.integrations.freedom import check_payment_status, create_freedom_payment
from app.services.bot_info import get_bot_username
from app.services.deposits import parse_amount_from_sms
from app.utils.images import b64_to_bytes
from app.web.auth import require_user
from app.web.security import security_alert


bp = Blueprint("deposits", __name__)


# ==================== ДЕПОЗИТ: FREEDOM PAY (карта) ====================

@bp.route("/api/deposit/freedom/create", methods=["POST"])
@require_user
def api_deposit_freedom_create():
    user_id = request.tg_user["id"]
    data = request.get_json(force=True) or {}
    try:
        amount = int(data.get("amount", 0))
    except (TypeError, ValueError):
        return jsonify({"error": "invalid_amount"}), 400

    if amount < MIN_DEPOSIT:
        return jsonify({"error": "amount_too_small", "min_deposit": MIN_DEPOSIT}), 400

    bot_username = get_bot_username()
    payment_url = create_freedom_payment(amount, user_id, bot_username)
    if not payment_url:
        return jsonify({"error": "payment_creation_failed"}), 502

    # достаём payment_id, который create_freedom_payment только что записал в payments
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute(
        "SELECT payment_id FROM payments WHERE user_id=? AND amount=? ORDER BY id DESC LIMIT 1",
        (user_id, amount)
    )
    row = cursor.fetchone()
    conn.close()
    payment_id = row[0] if row else None

    return jsonify({"ok": True, "payment_url": payment_url, "payment_id": payment_id, "amount": amount})


@bp.route("/api/deposit/freedom/check", methods=["POST"])
@require_user
def api_deposit_freedom_check():
    user_id = request.tg_user["id"]
    data = request.get_json(force=True) or {}
    payment_id = data.get("payment_id")
    if not payment_id:
        return jsonify({"error": "missing_payment_id"}), 400

    payment_row = get_payment(payment_id)
    if not payment_row or payment_row[1] != user_id:
        return jsonify({"error": "not_found"}), 404

    if payment_row[4] == "succeeded":
        # уже зачислено ранее — не начисляем повторно
        return jsonify({"ok": True, "status": "already_credited", "balance": get_user(user_id)[2]})

    status_data = check_payment_status(payment_id)
    if status_data and status_data.get("status") == "succeeded":
        # атомарно «занимаем» платёж, и только потом зачисляем (иначе параллельные проверки начисляют по несколько раз)
        if not try_mark_payment_succeeded(payment_id):
            return jsonify({"ok": True, "status": "already_credited", "balance": get_user(user_id)[2]})
        amount = payment_row[2]
        update_balance(user_id, amount)
        add_transaction(user_id, amount, "deposit", "success", f"Freedom Pay пополнение {amount} сум")
        return jsonify({"ok": True, "status": "succeeded", "balance": get_user(user_id)[2]})

    return jsonify({"ok": True, "status": "pending"})


# ==================== ДЕПОЗИТ: РУЧНОЙ ПЕРЕВОД (карта/телефон + скрин) ====================

@bp.route("/api/deposit/manual", methods=["POST"])
@require_user
def api_deposit_manual():
    tg_user = request.tg_user
    user_id = tg_user["id"]
    data = request.get_json(force=True) or {}

    try:
        amount = int(data.get("amount", 0))
    except (TypeError, ValueError):
        return jsonify({"error": "invalid_amount"}), 400
    if amount < MIN_DEPOSIT:
        return jsonify({"error": "amount_too_small", "min_deposit": MIN_DEPOSIT}), 400

    photo_b64 = data.get("photo")
    if not photo_b64:
        return jsonify({"error": "missing_photo"}), 400

    username = tg_user.get("username") or f"id{user_id}"
    deposit_id = add_manual_deposit(user_id, username, amount, photo_b64)

    caption = (
        f"🏧 *Новая заявка на пополнение (банкомат)!*\n\n"
        f"👤 Пользователь: @{username}\n🆔 ID: `{user_id}`\n💰 Сумма: *{amount:,} сум*\n"
        f"🧾 Заявка №{deposit_id}\n\n"
        f"Откройте раздел «Админ → Депозиты» в мини-аппе, чтобы подтвердить или отклонить."
    )

    keyboard = {"inline_keyboard": [[
        {"text": "✅ Одобрить", "callback_data": f"dep_ok:{deposit_id}"},
        {"text": "❌ Отклонить", "callback_data": f"dep_no:{deposit_id}"},
    ]]}
    photo_bytes = b64_to_bytes(photo_b64)
    if photo_bytes:
        sent = tg_notify.notify_admins_photo(ADMIN_IDS, photo_bytes, caption=caption, reply_markup=keyboard)
        if not sent:
            # если фото по какой-то причине не отправилось (слишком большое,
            # битый base64 и т.п.) — админ всё равно должен узнать о заявке
            tg_notify.notify_admins(ADMIN_IDS, caption, reply_markup=keyboard)
    else:
        tg_notify.notify_admins(ADMIN_IDS, caption, reply_markup=keyboard)

    return jsonify({"ok": True, "deposit_id": deposit_id})


# ==================== АВТОПЛАТЁЖ ЧЕРЕЗ PAYME P2P ====================

@bp.route("/api/deposit/card/create", methods=["POST"])
@require_user
def api_card_deposit_create():
    """Создаёт заявку на автоматическое пополнение через карту (Uzcard/Humo).
    Баланс зачисляется автоматически, когда telegram_sms_listener.py
    получает уведомление от @CardXabarBot и вызывает /api/sms/webhook —
    подтверждение идёт только по сумме, комментарий/последние цифры карты
    от пользователя не требуются."""
    tg_user = request.tg_user
    user_id = tg_user["id"]
    data = request.get_json(force=True) or {}

    if not SMS_WEBHOOK_SECRET:
        return jsonify({"error": "card_auto_disabled"}), 503

    try:
        amount = int(data.get("amount", 0))
    except (TypeError, ValueError):
        return jsonify({"error": "invalid_amount"}), 400

    if amount < MIN_DEPOSIT:
        return jsonify({"error": "amount_too_small", "min_deposit": MIN_DEPOSIT}), 400

    expire_stale_card_deposits()
    username = tg_user.get("username") or f"id{user_id}"
    deposit_id, expires_at = create_card_auto_deposit(
        user_id, username, amount, amount, "card", CARD_DEPOSIT_TTL_MINUTES
    )

    expires_at_timestamp = int(
        datetime.datetime.strptime(expires_at, "%Y-%m-%d %H:%M:%S").timestamp() * 1000
    )

    return jsonify({
        "ok": True,
        "deposit_id": deposit_id,
        "amount": amount,
        "expires_at": expires_at_timestamp,
        "ttl_minutes": CARD_DEPOSIT_TTL_MINUTES,
    })


@bp.route("/api/deposit/card/status/<int:deposit_id>")
@require_user
def api_card_deposit_status(deposit_id):
    user_id = request.tg_user["id"]
    dep = get_card_deposit(deposit_id)
    if not dep or dep[1] != user_id:
        return jsonify({"error": "not_found"}), 404
    expire_stale_card_deposits()
    dep = get_card_deposit(deposit_id)
    status = dep[6]
    result = {"status": status}
    if status == "confirmed":
        result["balance"] = get_user(user_id)[2]
    return jsonify(result)


@bp.route("/api/sms/webhook", methods=["POST"])
def api_sms_webhook():
    """
    Вебхук для telegram_sms_listener.py — сюда прилетают банковские
    уведомления от @CardXabarBot / @HUMOcardbot в сыром виде.

    Комментария/ID перевода в SMS нет, поэтому подтверждение идёт
    строго по СУММЕ: ищем pending-заявку (card_auto_deposits) с такой
    же exact_amount, ещё не истёкшую (CARD_DEPOSIT_TTL_MINUTES).
    """
    if not SMS_WEBHOOK_SECRET:
        return jsonify({"error": "not_configured"}), 503

    data = request.get_json(force=True, silent=True) or {}
    secret = request.headers.get("X-Webhook-Secret") or data.get("secret") or ""
    if not hmac.compare_digest(str(secret).encode("utf-8"), SMS_WEBHOOK_SECRET.encode("utf-8")):  # bytes: str с не-ASCII давал 500
        security_alert("bad_webhook_secret", details="POST /api/sms/webhook с неверным секретом (попытка подделать пополнение)", ban_button=False)
        return jsonify({"error": "forbidden"}), 403

    text = data.get("text", "") or ""
    card_id = data.get("card_id")

    expire_stale_card_deposits()

    amount = parse_amount_from_sms(text, our_card_number=MANUAL_CARD_NUMBER)
    if amount is None:
        logger.warning(f"⚠️ SMS webhook: не удалось распознать сумму в тексте: {text[:200]}")
        return jsonify({"ok": True, "matched": False, "reason": "amount_not_parsed"})

    match = find_pending_card_match(amount, card_id)
    if not match:
        logger.info(f"ℹ️ SMS webhook: сумма {amount} не совпала ни с одной pending-заявкой")
        return jsonify({"ok": True, "matched": False, "reason": "no_pending_match", "amount": amount})

    dep_id, user_id, username, exact_amount, matched_card_id = match

    # Сначала атомарно «занимаем» заявку: ретрай вебхука, второй бот-уведомитель или ручное
    # подтверждение админом не смогут зачислить деньги второй раз.
    if not confirm_card_deposit(dep_id, sms_text=text[:500]):
        return jsonify({"ok": True, "matched": False, "reason": "already_processed", "deposit_id": dep_id})
    update_balance(user_id, exact_amount)
    add_transaction(
        user_id, exact_amount, "card_auto_deposit", "success",
        f"Автопополнение картой (заявка №{dep_id})"
    )

    try:
        tg_notify.send_message(
            user_id,
            f"✅ *Баланс пополнен!*\n\nПолучили: *{exact_amount:,.0f} сум*\nБаланс: *{get_user(user_id)[2]:,.0f} сум*"
        )
    except Exception as e:
        logger.warning(f"Не удалось уведомить пользователя {user_id} о пополнении: {e}")

    logger.info(f"✅ SMS webhook: заявка №{dep_id} подтверждена, {exact_amount} сум → user {user_id}")
    return jsonify({"ok": True, "matched": True, "deposit_id": dep_id})
