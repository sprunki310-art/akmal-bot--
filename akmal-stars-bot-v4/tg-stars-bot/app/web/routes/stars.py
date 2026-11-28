"""HTTP-эндпоинты: звёздный баланс и вывод звёзд."""

from flask import Blueprint, jsonify, request

from app.config import logger
from app.db.admins import ADMIN_IDS
from app.db import add_transaction, get_star_balance, try_deduct_star_balance, update_star_balance
from app.integrations import notify as tg_notify
from app.integrations.fragment import authenticate_fragment, load_fragment_token, send_stars
from app.services.stars import MIN_STAR_WITHDRAWAL
from app.utils.formatting import md_escape
from app.web.auth import require_user
from app.web.security import security_alert

bp = Blueprint("stars", __name__)


@bp.route("/api/stars/withdraw", methods=["POST"])
@require_user
def api_stars_withdraw():
    """Вывод накопленных звёзд (выигранных в тайном боксе) на аккаунт пользователя через Fragment.

    Звёзды списываются ДО отправки (атомарно) и возвращаются, если отправка не удалась:
    так двойной тап не отправит звёзды дважды, а при сбое Fragment баланс не теряется.
    Причина неудачи пишется в лог и уходит админам, чтобы было видно, почему у пользователя не вышло."""
    tg_user = request.tg_user
    user_id = tg_user["id"]
    tg_username = tg_user.get("username")

    if not tg_username:
        return jsonify({"error": "no_username"}), 400

    qty = get_star_balance(user_id)
    if qty <= 0:
        # кнопка «Вывести» в этом случае неактивна — повторные запросы считаем попыткой обхода
        security_alert("withdraw_abuse", user_id, tg_username, "Вывод звёзд при пустом звёздном балансе", min_events=2)
        return jsonify({"error": "empty_balance"}), 400
    if qty < MIN_STAR_WITHDRAWAL:
        security_alert("withdraw_abuse", user_id, tg_username,
                       f"Вывод звёзд ниже минимума: {qty} < {MIN_STAR_WITHDRAWAL}", min_events=2)
        return jsonify({"error": "min_withdrawal", "min_withdrawal": MIN_STAR_WITHDRAWAL, "star_balance": qty}), 400

    if not try_deduct_star_balance(user_id, qty):
        security_alert("double_spend", user_id, tg_username,
                       f"Вывод {qty} звёзд: параллельные запросы на один звёздный баланс", min_events=2)
        return jsonify({"error": "empty_balance"}), 400

    sent, err = False, "неизвестная ошибка"
    try:
        token = load_fragment_token() or authenticate_fragment()
        if token:
            sent, err = send_stars(token, tg_username, qty)
        else:
            err = "не удалось авторизоваться в Fragment"
    except Exception as e:
        logger.error(f"Вывод звёзд: исключение при отправке user={user_id}: {e}")
        err = str(e)

    if not sent:
        update_star_balance(user_id, qty)  # возвращаем звёзды на баланс
        err_short = str(err or "")[:300]
        logger.error(f"Вывод звёзд не удался: user={user_id} @{tg_username} qty={qty} err={err_short}")
        add_transaction(user_id, 0, "star_withdrawal", "failed", f"Вывод {qty} Stars на @{tg_username} не удался: {err_short}")
        tg_notify.notify_admins(
            ADMIN_IDS,
            f"⚠️ *Не удался вывод звёзд*\n\n👤 @{md_escape(tg_username)} · 🆔 `{user_id}`\n"
            f"⭐ Сумма: *{qty} Stars* (возвращены на звёздный баланс)\n"
            f"❗ Ответ Fragment: {md_escape(err_short)}"
        )
        return jsonify({"error": "delivery_failed"}), 502

    add_transaction(user_id, 0, "star_withdrawal", "success", f"Вывод {qty} Stars на @{tg_username}")
    return jsonify({"ok": True, "sent": qty, "star_balance": get_star_balance(user_id)})
