"""Тайный приз: типы призов, проверка доступности и выдача."""

import datetime
import random

from app.db import (
    add_tokens, add_user_discount, get_mystery_opening, get_star_balance, set_mystery_opening_status, update_star_balance,
)
from app.integrations import notify as tg_notify
from app.services.catalog import _find_any_game_product
from app.services.game_orders import _grant_free_game_order


# ==================== ТОКЕНЫ (внутренняя валюта) ====================

MYSTERY_PRIZE_TYPES = ("stars", "game_free", "game_discount", "premium")


MYSTERY_MANUAL_TYPES = ("premium",)   # выдаёт админ вручную


def _mystery_prize_is_available(prize_type, payload):
    """Приз можно выдать (например, товар для game_free ещё существует в каталоге)."""
    if prize_type == "game_free":
        return bool(_find_any_game_product(payload.get("category"), payload.get("product_id")))
    return True


def deliver_prize(user_id, username, prize_type, prize_label, payload):
    """Выдаёт приз автоматических типов (stars / game_free / game_discount).
    Выдача приза тайного бокса.
    Возвращает (display_title, result_text, category_label, extra)."""
    result_text = prize_label
    display_title = prize_label
    extra = {}
    category_label = "Приз"

    if prize_type == "stars":
        qty = random.randint(int(payload.get("min", 1)), int(payload.get("max", 1)))
        update_star_balance(user_id, qty)
        display_title = f"{qty} Stars"
        result_text = "Зачислены на звёздный баланс"
        category_label = "Звёзды"
        extra = {"star_balance": get_star_balance(user_id), "icon": "stars"}

    elif prize_type == "game_free":
        category = payload.get("category")
        product = _find_any_game_product(category, payload.get("product_id"))
        category_label = "Донат"
        if not product:
            display_title = "Приз недоступен"
            result_text = "Товар удалён, обратитесь в поддержку"
            extra = {"icon": "game"}
        else:
            order_id, cat_key = _grant_free_game_order(user_id, username, category, product)
            extra = {"redirect": {"category": cat_key, "order_id": order_id, "product_name": product["name"]}, "icon": "game", "icon_category": cat_key}
            display_title = product["name"]
            result_text = "Бесплатно! Осталось указать данные аккаунта."

    elif prize_type == "game_discount":
        percent = float(payload.get("percent", 0))
        category = payload.get("category", "any")
        product_id = payload.get("product_id", "all")
        product_name = payload.get("product_name", "")
        try:
            duration_days = int(payload.get("duration_days", 7))
        except (TypeError, ValueError):
            duration_days = 7
        if duration_days <= 0:
            duration_days = 7

        expires_at = (datetime.datetime.now() + datetime.timedelta(days=duration_days)).strftime("%Y-%m-%d %H:%M:%S")

        cat_meta = {
            "brawl_stars": {"name": "Brawl Stars", "icon": "/tab-brawlstars.png", "order_key": "brawlstars"},
            "roblox": {"name": "Roblox", "icon": "/tab-roblox.png", "order_key": "roblox"},
            "standoff_gold": {"name": "Standoff 2", "icon": "/tab-standoff.png", "order_key": "standoff"},
            "any": {"name": "Любая игра", "icon": "/prize-icon.png", "order_key": "brawlstars"}
        }
        cm = cat_meta.get(category, {"name": category, "icon": "/prize-icon.png", "order_key": None})
        game_name = cm["name"]
        game_icon = cm["icon"]

        target_product_name = "Все товары"
        target_product_icon = None
        if product_id and product_id != "all":
            prod = _find_any_game_product(category, product_id)
            if prod:
                target_product_name = prod.get("name", product_id)
                target_product_icon = prod.get("icon")
            elif product_name:
                target_product_name = product_name
        else:
            product_id = "all"
            target_product_name = f"Все товары {game_name}" if category != "any" else "Все товары всех игр"

        add_user_discount(user_id, percent, category, product_id, target_product_name, expires_at)

        display_title = f"Скидка {percent:.0f}%"
        result_text = f"{game_name} · {target_product_name} · ⏳ {duration_days} дн."
        category_label = "Скидка"
        extra = {
            "icon": "discount",
            "icon_category": cm.get("order_key"),
            "category": category,
            "game_name": game_name,
            "game_icon": game_icon,
            "product_id": product_id,
            "product_name": target_product_name,
            "product_icon": target_product_icon,
            "percent": percent,
            "duration_days": duration_days,
            "expires_at": expires_at,
        }

    return display_title, result_text, category_label, extra


def mystery_admin_decide(opening_id, admin_id, action, reason=""):
    """Решение админа по призу, который он выдаёт вручную (например, Telegram Premium).
    confirm — приз выдан; reject — выдать не получается: токены за открытие возвращаются, пользователь получает причину.
    Возвращает (ok, error)."""
    row = get_mystery_opening(opening_id)
    if not row:
        return False, "not_found"
    user_id, label, price = row[1], row[4], int(row[8] or 0)
    if action == "confirm":
        if not set_mystery_opening_status(opening_id, "completed", old_status="pending_admin"):
            return False, "already_decided"
        tg_notify.send_message(user_id, f"🎁 *Ваш тайный приз выдан!*\n\n🏆 {label}\nСпасибо, что играете с нами! 🙌")
        return True, None
    if not set_mystery_opening_status(opening_id, "rejected", old_status="pending_admin"):
        return False, "already_decided"
    # ref уникален для открытия: даже при повторном запросе токены вернутся ровно один раз
    refunded = add_tokens(user_id, price, "box_refund", f"Возврат: приз «{label}» не может быть выдан", ref=f"mystery_reject:{opening_id}")
    tg_notify.send_message(
        user_id,
        f"❌ *Приз «{label}» выдать не получилось.*"
        + (f"\n\nПричина: {reason}" if reason else "")
        + (f"\n\n🪙 Токены возвращены: *+{price}*" if refunded else "")
    )
    return True, None
