"""Эффективные цены: базовые значения + переопределения из админки."""

import json

from app.config import PREMIUM_PRICES, STAR_PRICE
from app.db import get_setting


# ==================== РЕДАКТИРУЕМЫЕ ЦЕНЫ (админка → «Цены») ====================
#
# Цены по умолчанию живут в config.py (STAR_PRICE, PREMIUM_PRICES,
# BRAWL_STARS_PRODUCTS, ROBLOX_PRODUCTS, STANDOFF_GOLD_PRODUCTS) — это те
# значения, что были в коде на момент деплоя. Админ может переопределить
# любую цену из Mini App; переопределения хранятся в таблице settings
# (переживают редеплой, в отличие от правки config.py вручную) и всегда
# имеют приоритет над дефолтами из кода.

def _extract_price_old(val, default_price=None):
    """Значение переопределения цены может быть числом (старый формат, без
    скидки) или объектом {"price","old_price"} (новый формат — поддерживает
    зачёркнутую «цену без скидки»). Возвращает (price, old_price)."""
    if isinstance(val, dict):
        try:
            price = float(val.get("price"))
        except (TypeError, ValueError):
            price = default_price
        old_price = val.get("old_price")
        try:
            old_price = float(old_price) if old_price not in (None, "") else None
        except (TypeError, ValueError):
            old_price = None
        if old_price is not None and price is not None and old_price <= price:
            old_price = None
        return price, old_price
    try:
        return float(val), None
    except (TypeError, ValueError):
        return default_price, None


def get_effective_star_price():
    raw = get_setting("star_price")
    val = raw
    if isinstance(raw, str):
        try:
            val = json.loads(raw)
        except (TypeError, ValueError, json.JSONDecodeError):
            val = raw  # старый формат — просто число, сохранённое как строка
    price, _ = _extract_price_old(val, STAR_PRICE)
    return price if price is not None else STAR_PRICE


def get_effective_star_old_price():
    raw = get_setting("star_price")
    val = raw
    if isinstance(raw, str):
        try:
            val = json.loads(raw)
        except (TypeError, ValueError, json.JSONDecodeError):
            val = raw
    _, old_price = _extract_price_old(val, STAR_PRICE)
    return old_price


def get_effective_premium_prices():
    v = get_setting("premium_prices")
    result = dict(PREMIUM_PRICES)
    if v:
        try:
            overrides = json.loads(v)
            for months, val in overrides.items():
                price, _ = _extract_price_old(val)
                if price is not None:
                    result[int(months)] = price
        except (TypeError, ValueError, json.JSONDecodeError):
            pass
    return result


def get_effective_premium_old_prices():
    v = get_setting("premium_prices")
    result = {}
    if v:
        try:
            overrides = json.loads(v)
            for months, val in overrides.items():
                _, old_price = _extract_price_old(val)
                if old_price is not None:
                    result[int(months)] = old_price
        except (TypeError, ValueError, json.JSONDecodeError):
            pass
    return result


def _get_product_price_overrides():
    v = get_setting("product_prices")
    if not v:
        return {}
    try:
        return json.loads(v)
    except (TypeError, ValueError, json.JSONDecodeError):
        return {}


def apply_product_price_overrides(products):
    """Возвращает копию списка товаров (Brawl Stars / Roblox / Standoff) с
    применёнными переопределениями цены (и, если есть, старой ценой для
    отображения скидки) из settings."""
    overrides = _get_product_price_overrides()
    result = []
    for p in products:
        p2 = dict(p)
        p2["old_price"] = None
        if p["id"] in overrides:
            price, old_price = _extract_price_old(overrides[p["id"]])
            if price is not None:
                p2["price"] = price
            p2["old_price"] = old_price
        result.append(p2)
    return result


def get_effective_product_price(products, product_id):
    """Находит товар по id в каталоге и возвращает его с учётом переопределения цены."""
    for p in products:
        if p["id"] == product_id:
            p2 = dict(p)
            overrides = _get_product_price_overrides()
            if product_id in overrides:
                price, _ = _extract_price_old(overrides[product_id])
                if price is not None:
                    p2["price"] = price
            return p2
    return None


STEAM_RATE_DEFAULT = 13000   # сум за $1 (меняется в «Админ → Цены»)


STEAM_MIN_USD = 1


STEAM_MAX_USD = 500


STEAM_QUICK_AMOUNTS = [1, 5, 10]


def get_effective_steam_rate():
    """Курс доллара для пополнения Steam (сум за $1), редактируется из админки."""
    v = get_setting("steam_rate")
    try:
        rate = float(v)
        return rate if rate > 0 else STEAM_RATE_DEFAULT
    except (TypeError, ValueError):
        return STEAM_RATE_DEFAULT
