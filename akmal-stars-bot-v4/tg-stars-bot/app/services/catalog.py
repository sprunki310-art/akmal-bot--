"""Поиск игровых товаров в каталоге (Brawl Stars, Roblox, Standoff 2)."""

from app.config import BRAWL_STARS_PRODUCTS, ROBLOX_PRODUCTS, STANDOFF_GOLD_PRODUCTS
from app.services.pricing import get_effective_product_price


# ==================== BRAWL STARS (ручное исполнение) ====================
#
# Покупка проходит в 2 шага:
#  1) /api/games/brawlstars/buy — списывает баланс, создаёт заявку со статусом
#     'awaiting_email' и просит пользователя прислать почту от Supercell ID.
#  2) /api/games/order/<id>/email — сохраняет почту, переводит заявку в
#     'pending_admin' и шлёт уведомление админу. Пользователю показывается
#     сообщение, что админ свяжется с ним для получения кода.

def _find_brawl_product(product_id):
    return get_effective_product_price(BRAWL_STARS_PRODUCTS, product_id)


# ==================== ROBLOX (ручное исполнение через логин/пароль) ====================
#
# Покупка проходит в 2 шага, аналогично Brawl Stars:
#  1) /api/games/roblox/buy — списывает баланс, создаёт заявку со статусом
#     'awaiting_credentials' и просит логин+пароль аккаунта Roblox.
#  2) /api/games/order/<id>/credentials — сохраняет логин/пароль, переводит
#     заявку в 'pending_admin' и шлёт уведомление админу с этими данными.
#
# ⚠️ Логин и пароль хранятся в поле extra (JSON) заявки в открытом виде —
# так же, как email в Brawl Stars. Это осознанный выбор архитектуры проекта
# (ручное исполнение админом): ограничьте доступ к серверу/БД соответственно.

def _find_roblox_product(product_id):
    return get_effective_product_price(ROBLOX_PRODUCTS, product_id)


# ==================== STANDOFF 2 GOLDA (продажа через скин на площадке) ====================
#
# Многошаговая сделка (все статусы живут в game_orders.status):
#  1) /api/games/standoff/buy — списывает баланс, создаёт заявку сразу со
#     статусом 'pending_admin' (доп. данные от пользователя не нужны, ход
#     сразу переходит к админу) и уведомляет админов суммой/количеством.
#  2) /api/admin/standoff/skin — админ вводит название скина и цену
#     выставления, заявка → 'awaiting_screenshot', пользователю уходит
#     инструкция.
#  3) /api/games/order/<id>/screenshot — пользователь прикрепляет скрин
#     выставленного скина, заявка → 'screenshot_review'.
#  4) /api/admin/standoff/screenshot/decide — админ подтверждает (заявка →
#     'in_progress', пользователю уходят обязательные правила сделки) или
#     отклоняет (заявка возвращается в 'awaiting_screenshot', просьба
#     переснять).
#  5) /api/admin/standoff/stage — админ продвигает сделку по этапам:
#     in_progress → bought → transferred → done, пользователь получает
#     уведомление на каждом этапе.
#  Отмена с возвратом средств возможна на любом активном этапе через уже
#  существующий /api/admin/game-orders/cancel (список статусов расширен ниже).

def _find_standoff_product(product_id):
    return get_effective_product_price(STANDOFF_GOLD_PRODUCTS, product_id)


def _find_any_game_product(category, product_id):
    if category == "brawl_stars":
        return _find_brawl_product(product_id)
    if category == "roblox":
        return _find_roblox_product(product_id)
    if category == "standoff_gold":
        return _find_standoff_product(product_id)
    return None
