"""Токены (внутренняя валюта)."""

import datetime
import sqlite3

from app.db.connection import _conn
from app.db.settings import get_setting


# ==================== ТОКЕНЫ (внутренняя валюта) ====================
# Токены начисляются кэшбэком за успешные покупки и обмениваются на баланс
# (1 токен = TOKEN_RATE сум, по умолчанию 1:1). Все числа — целые.

TOKEN_DEFAULT_CASHBACK_PERCENT = 3.0   # % от суммы покупки


TOKEN_DEFAULT_BOX_PRICE = 50000        # цена тайного приза в токенах


def get_token_settings():
    """Настройки токенов (редактируются из админки через settings)."""
    def _num(key, default, cast):
        try:
            return cast(get_setting(key, default))
        except (TypeError, ValueError):
            return default
    percent = _num("token_cashback_percent", TOKEN_DEFAULT_CASHBACK_PERCENT, float)
    price = _num("token_box_price", TOKEN_DEFAULT_BOX_PRICE, int)
    return {
        "cashback_percent": max(0.0, min(percent, 50.0)),
        "box_price": max(1, price),
    }


def calc_cashback_tokens(cost):
    """Сколько токенов положено за покупку на сумму cost (сум). Округление вниз."""
    try:
        cost = float(cost)
    except (TypeError, ValueError):
        return 0
    if cost <= 0:
        return 0
    return int(cost * get_token_settings()["cashback_percent"] / 100.0)


def get_token_balance(user_id):
    conn = _conn()
    cursor = conn.cursor()
    cursor.execute("SELECT COALESCE(token_balance, 0) FROM users WHERE user_id = ?", (user_id,))
    res = cursor.fetchone()
    conn.close()
    return int(res[0]) if res and res[0] else 0


def add_tokens(user_id, amount, tx_type, description, ref=None):
    """Начисляет токены. ref + tx_type уникальны: повторный вызов с тем же ref
    ничего не делает (защита от двойного начисления). Возвращает True, если начислено."""
    amount = int(amount)
    if amount <= 0:
        return False
    conn = _conn()
    cursor = conn.cursor()
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    try:
        cursor.execute(
            "INSERT INTO token_transactions (user_id, amount, type, description, ref, timestamp) VALUES (?, ?, ?, ?, ?, ?)",
            (user_id, amount, tx_type, description, ref, now)
        )
    except sqlite3.IntegrityError:
        conn.close()
        return False
    cursor.execute("UPDATE users SET token_balance = COALESCE(token_balance, 0) + ? WHERE user_id = ?", (amount, user_id))
    conn.commit()
    conn.close()
    return True


def spend_tokens(user_id, amount, tx_type, description):
    """Атомарно списывает токены. Возвращает True, если хватило."""
    amount = int(amount)
    if amount <= 0:
        return False
    conn = _conn()
    cursor = conn.cursor()
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    cursor.execute(
        "UPDATE users SET token_balance = token_balance - ? WHERE user_id = ? AND COALESCE(token_balance, 0) >= ?",
        (amount, user_id, amount)
    )
    if cursor.rowcount != 1:
        conn.rollback()
        conn.close()
        return False
    cursor.execute(
        "INSERT INTO token_transactions (user_id, amount, type, description, ref, timestamp) VALUES (?, ?, ?, ?, NULL, ?)",
        (user_id, -amount, tx_type, description, now)
    )
    conn.commit()
    conn.close()
    return True


def get_token_history(user_id, limit=30):
    conn = _conn()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT amount, type, description, timestamp FROM token_transactions WHERE user_id = ? ORDER BY id DESC LIMIT ?",
        (user_id, limit)
    )
    rows = cursor.fetchall()
    conn.close()
    return rows
