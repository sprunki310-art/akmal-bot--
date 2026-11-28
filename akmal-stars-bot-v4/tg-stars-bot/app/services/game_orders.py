"""Игровые заявки: решения админа, выдача бесплатных заказов, проверка скриншотов."""

import json

from app.config import STANDOFF_RULES_TEXT
from app.db.admins import ADMIN_IDS
from app.db import (
    add_transaction,
    create_game_order,
    get_game_order,
    set_game_order_extra,
    set_game_order_status,
    update_balance,
)
from app.integrations import notify as tg_notify
from app.services.purchases import _award_cashback
from app.utils.formatting import md_escape


_CANCELLABLE_STATUSES = (
    "pending_admin", "awaiting_email", "awaiting_credentials",
    "awaiting_screenshot", "screenshot_review", "in_progress", "bought", "transferred",
)


def standoff_screenshot_decide(order_id, action, admin_id):
    """Принимает (confirm) или отклоняет (reject) скриншот выставленного скина по заявке Standoff."""
    order = get_game_order(order_id)
    if not order:
        return False, "not_found"
    o_id, o_user_id, o_username, o_category, o_product_id, o_product_name, o_price, o_extra, o_status = order
    if o_category != "standoff" or o_status != "screenshot_review":
        return False, "invalid_status"
    try:
        extra = json.loads(o_extra) if o_extra else {}
    except (TypeError, ValueError):
        extra = {}

    if action == "confirm":
        if not set_game_order_status(order_id, "in_progress", admin_id, expected=("screenshot_review",)):
            return False, "invalid_status"
        tg_notify.send_message(
            o_user_id,
            f"✅ *Заявка №{order_id} принята на обработку.*\n"
            f"В течение 24 часов ваша голда придёт на ваш аккаунт.\n\n"
            f"{STANDOFF_RULES_TEXT}"
        )
    else:
        extra.pop("screenshot", None)
        set_game_order_extra(order_id, extra, status="awaiting_screenshot")
        tg_notify.send_message(
            o_user_id,
            f"❌ *Скриншот по заявке №{order_id} отклонён.*\n\n"
            f"Проверьте, что скин *{md_escape(extra.get('skin_name', '—'))}* выставлен по цене "
            f"*{float(extra.get('skin_price', 0)):,.0f} SC*, и пришлите новый скриншот во вкладке «Заказы»."
        )
    return True, None


def _grant_free_game_order(user_id, username, category, product):
    """Заводит бесплатную (цена 0) игровую заявку — точно тот же флоу, что и
    у обычной покупки, просто без списания баланса."""
    cat_key = {"brawl_stars": "brawlstars", "roblox": "roblox", "standoff_gold": "standoff"}[category]
    if cat_key == "brawlstars":
        order_id = create_game_order(user_id, username, "brawlstars", product["id"], product["name"], 0, status="awaiting_email")
    elif cat_key == "roblox":
        order_id = create_game_order(user_id, username, "roblox", product["id"], product["name"], 0, status="awaiting_credentials")
    else:
        order_id = create_game_order(user_id, username, "standoff", product["id"], product["name"], 0, status="pending_admin")
        tg_notify.notify_admins(
            ADMIN_IDS,
            f"🎴 *Приз с ежедневной карточки: Standoff Golda!*\n\n"
            f"👤 Пользователь: @{username}\n🆔 ID: `{user_id}`\n"
            f"💎 Приз: *{product['name']}* (бесплатно, приз с карточки)\n\n"
            f"🧾 Заявка №{order_id}\n"
            f"Откройте раздел «Админ → Игры» и укажите скин, который должен выставить победитель."
        )
    return order_id, cat_key


def game_order_admin_complete(order_id, admin_id):
    """Подтверждает выполнение игровой заявки (мини-апп и кнопка в боте). Возвращает (ok, error)."""
    order = get_game_order(order_id)
    if not order:
        return False, "not_found"
    o_id, o_user_id, o_username, o_category, o_product_id, o_product_name, o_price, o_extra, o_status = order
    if o_status != "pending_admin":
        return False, "already_decided"

    if not set_game_order_status(order_id, "done", admin_id, expected=("pending_admin",)):
        return False, "already_decided"
    tokens_earned, _tb = _award_cashback(o_user_id, o_price, f"game_order:{order_id}", o_product_name)
    token_line = f"\n🪙 Кэшбэк: *+{tokens_earned} токенов*" if tokens_earned else ""
    if o_category == "steam":
        try:
            x = json.loads(o_extra) if o_extra else {}
        except (TypeError, ValueError):
            x = {}
        usd = x.get("usd")
        usd_txt = f" на *${float(usd):g}*" if usd else ""
        tg_notify.send_message(
            o_user_id,
            f"✅ *Заявка №{order_id} выполнена!*\n\n"
            f"🎮 Баланс вашего Steam аккаунта успешно пополнен{usd_txt}.{token_line}\nСпасибо за покупку! 🙌"
        )
    else:
        tg_notify.send_message(
            o_user_id,
            f"✅ *Заявка №{order_id} выполнена!*\n\n🛍 {o_product_name} успешно зачислен(-ы) на ваш аккаунт.{token_line}\nСпасибо за покупку! 🙌"
        )
    return True, None


def game_order_admin_cancel(order_id, admin_id, reason=""):
    """Отменяет игровую заявку и возвращает деньги (мини-апп и кнопка в боте). Возвращает (ok, error)."""
    order = get_game_order(order_id)
    if not order:
        return False, "not_found"
    o_id, o_user_id, o_username, o_category, o_product_id, o_product_name, o_price, o_extra, o_status = order
    if o_status not in _CANCELLABLE_STATUSES:
        return False, "already_decided"

    # сначала атомарно «занимаем» заявку, и только потом возвращаем деньги — иначе два клика вернут их дважды
    if not set_game_order_status(order_id, "cancelled", admin_id, expected=_CANCELLABLE_STATUSES):
        return False, "already_decided"
    update_balance(o_user_id, o_price)
    add_transaction(o_user_id, o_price, "refund", "success", f"Возврат по заявке №{order_id} ({o_product_name}), отменено админом {admin_id}")
    tg_notify.send_message(
        o_user_id,
        f"❌ *Заявка №{order_id} отменена*\n\n🛍 {o_product_name}\n💰 Средства возвращены на баланс: *+{o_price:,.0f} сум*"
        + (f"\n\nПричина: {reason}" if reason else "")
    )
    return True, None
