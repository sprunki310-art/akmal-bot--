"""Пользователи, баланс, блокировки."""

import datetime

from app.db.connection import _conn


# ==================== ПОЛЬЗОВАТЕЛИ ====================

def get_user(user_id):
    conn = _conn()
    cursor = conn.cursor()
    cursor.execute("SELECT user_id, username, balance, referrer_id, language, star_balance FROM users WHERE user_id = ?", (user_id,))
    res = cursor.fetchone()
    conn.close()
    return res


def create_user(user_id, username, referrer_id=None):
    conn = _conn()
    cursor = conn.cursor()
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    cursor.execute(
        "INSERT OR IGNORE INTO users (user_id, username, referrer_id, created_at) VALUES (?, ?, ?, ?)",
        (user_id, username, referrer_id, now)
    )
    conn.commit()
    conn.close()


def update_username(user_id, username):
    conn = _conn()
    cursor = conn.cursor()
    cursor.execute("UPDATE users SET username = ? WHERE user_id = ?", (username, user_id))
    conn.commit()
    conn.close()


def set_user_language(user_id, lang):
    conn = _conn()
    cursor = conn.cursor()
    cursor.execute("UPDATE users SET language = ? WHERE user_id = ?", (lang, user_id))
    conn.commit()
    conn.close()


def get_user_language(user_id):
    conn = _conn()
    cursor = conn.cursor()
    cursor.execute("SELECT language FROM users WHERE user_id = ?", (user_id,))
    res = cursor.fetchone()
    conn.close()
    return res[0] if res and res[0] else 'ru'


def update_balance(user_id, amount):
    conn = _conn()
    cursor = conn.cursor()
    cursor.execute("UPDATE users SET balance = balance + ? WHERE user_id = ?", (amount, user_id))
    conn.commit()
    conn.close()


# ==================== АТОМАРНОЕ СПИСАНИЕ БАЛАНСА ====================

def try_deduct_balance(user_id, amount):
    """Атомарно списывает amount с основного баланса, только если денег хватает.
    True — списано. Защищает от гонки запросов (десять одновременных покупок на один и тот же баланс):
    проверка «хватает ли денег» и списание выполняются одним SQL-запросом."""
    try:
        amount = float(amount)
    except (TypeError, ValueError):
        return False
    if amount <= 0:
        return False
    conn = _conn()
    cursor = conn.cursor()
    cursor.execute(
        "UPDATE users SET balance = balance - ? WHERE user_id = ? AND balance >= ?",
        (amount, user_id, amount)
    )
    ok = cursor.rowcount > 0
    conn.commit()
    conn.close()
    return ok


# ==================== БЛОКИРОВКИ ПОЛЬЗОВАТЕЛЕЙ ====================


def get_all_user_ids():
    """Все user_id из таблицы users — для рассылки сообщений всем, кто нажимал /start."""
    conn = _conn()
    cursor = conn.cursor()
    cursor.execute("SELECT user_id FROM users")
    rows = [r[0] for r in cursor.fetchall()]
    conn.close()
    return rows
