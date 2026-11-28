"""Персональные скидки пользователя."""

import datetime

from app.db import get_active_user_discount, get_active_user_discounts


# ==================== ПРОФИЛЬ ====================

def _get_formatted_user_discounts(user_id):
    disc_rows = get_active_user_discounts(user_id)
    user_discounts = []
    now_dt = datetime.datetime.now()
    for r in disc_rows:
        disc_id, percent, category, prod_id, prod_name, created_at, expires_at = r
        days_left = None
        hours_left = None
        if expires_at:
            try:
                exp_dt = datetime.datetime.strptime(expires_at, "%Y-%m-%d %H:%M:%S")
                diff = exp_dt - now_dt
                hours_left = max(0, int(diff.total_seconds() // 3600))
                days_left = max(0, diff.days)
            except Exception:
                pass
        user_discounts.append({
            "id": disc_id,
            "percent": percent,
            "category": category,
            "product_id": prod_id or "all",
            "product_name": prod_name or ("Все товары" if prod_id in ("all", None, "") else prod_id),
            "created_at": created_at,
            "expires_at": expires_at,
            "days_left": days_left,
            "hours_left": hours_left,
        })
    return user_discounts


# ==================== ЕЖЕДНЕВНЫЕ КАРТОЧКИ (бесплатный дневной бонус) ====================
#
# Раз в календарный день пользователь открывает одну из 3 карточек и получает
# случайный приз из пула, который настраивает админ (вес/шанс каждого приза,
# 0 = не выпадает). Никакой платной докупки карточек нет — рандом только в
# бесплатной части, поэтому это не азартная механика.
#
# Типы призов (payload — JSON):
#   stars         {"min": int, "max": int}               — реальные Telegram Stars,
#                                                            отправляются через Fragment API
#   game_free     {"category": "...", "product_id": "..."} — бесплатный игровой донат,
#                                                            заводится как обычная заявка
#   game_discount {"percent": float, "category": "any"|"brawl_stars"|"roblox"|"standoff_gold"}

def _apply_discount(user_id, category, cost, product_id=None):
    """Если у пользователя есть неиспользованная скидка с ежедневной карточки
    (для этого товара, этой категории или общая), применяет её и возвращает (новая_цена, id_скидки)."""
    d = get_active_user_discount(user_id, category, product_id)
    if not d:
        return cost, None
    discount_id, percent = d[0], d[1]
    new_cost = round(cost * (1 - percent / 100), 2)
    return max(new_cost, 0), discount_id
