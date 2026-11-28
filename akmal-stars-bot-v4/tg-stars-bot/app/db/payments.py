"""Платежи: Freedom Pay, ручные пополнения, автоплатёж по картам."""

import datetime

from app.db.connection import _conn


# ==================== FREEDOM PAY ====================

def add_payment(user_id, amount, payment_id, status="pending"):
    conn = _conn()
    cursor = conn.cursor()
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    cursor.execute(
        "INSERT OR IGNORE INTO payments (user_id, amount, payment_id, status, timestamp) VALUES (?, ?, ?, ?, ?)",
        (user_id, amount, payment_id, status, now)
    )
    conn.commit()
    conn.close()


def get_payment(payment_id):
    conn = _conn()
    cursor = conn.cursor()
    cursor.execute("SELECT id, user_id, amount, payment_id, status FROM payments WHERE payment_id = ?", (payment_id,))
    res = cursor.fetchone()
    conn.close()
    return res


def try_mark_payment_succeeded(payment_id):
    """Атомарно помечает платёж зачисленным. True — это именно мы, можно начислять деньги.
    Параллельные проверки статуса (двойной тап, несколько вкладок) раньше начисляли баланс по несколько раз."""
    conn = _conn()
    cursor = conn.cursor()
    cursor.execute("UPDATE payments SET status = 'succeeded' WHERE payment_id = ? AND status != 'succeeded'", (payment_id,))
    ok = cursor.rowcount > 0
    conn.commit()
    conn.close()
    return ok


# ==================== РУЧНЫЕ ПОПОЛНЕНИЯ (модерация в админ-панели мини-аппа) ====================

def add_manual_deposit(user_id, username, amount, photo_b64):
    conn = _conn()
    cursor = conn.cursor()
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    cursor.execute(
        "INSERT INTO manual_deposits (user_id, username, amount, photo, status, created_at) VALUES (?, ?, ?, ?, 'pending', ?)",
        (user_id, username, amount, photo_b64, now)
    )
    conn.commit()
    new_id = cursor.lastrowid
    conn.close()
    return new_id


def get_pending_manual_deposits():
    conn = _conn()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT id, user_id, username, amount, photo, created_at FROM manual_deposits WHERE status = 'pending' ORDER BY id ASC"
    )
    rows = cursor.fetchall()
    conn.close()
    return rows


def get_manual_deposit(deposit_id):
    conn = _conn()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT id, user_id, username, amount, photo, status FROM manual_deposits WHERE id = ?",
        (deposit_id,)
    )
    res = cursor.fetchone()
    conn.close()
    return res


def set_manual_deposit_status(deposit_id, status, admin_id, expected=None):
    """expected — допустимые текущие статусы (атомарная проверка). True, если статус изменён."""
    conn = _conn()
    cursor = conn.cursor()
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    sql = "UPDATE manual_deposits SET status = ?, admin_id = ?, decided_at = ? WHERE id = ?"
    params = [status, admin_id, now, deposit_id]
    if expected:
        sql += " AND status IN (" + ",".join("?" * len(expected)) + ")"
        params += list(expected)
    cursor.execute(sql, params)
    ok = cursor.rowcount > 0
    conn.commit()
    conn.close()
    return ok


# ==================== АВТОПЛАТЁЖ ПО КАРТАМ (SMS-подтверждение) ====================

def expire_stale_card_deposits():
    conn = _conn()
    cursor = conn.cursor()
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    cursor.execute("UPDATE card_auto_deposits SET status='expired' WHERE status='pending' AND expires_at < ?", (now,))
    conn.commit()
    conn.close()


def create_card_auto_deposit(user_id, username, requested_amount, exact_amount, card_id, ttl_minutes):
    conn = _conn()
    cursor = conn.cursor()
    now_dt = datetime.datetime.now()
    created_at = now_dt.strftime("%Y-%m-%d %H:%M:%S")
    expires_at = (now_dt + datetime.timedelta(minutes=ttl_minutes)).strftime("%Y-%m-%d %H:%M:%S")
    cursor.execute(
        "INSERT INTO card_auto_deposits (user_id, username, requested_amount, exact_amount, card_id, status, created_at, expires_at) "
        "VALUES (?, ?, ?, ?, ?, 'pending', ?, ?)",
        (user_id, username, requested_amount, exact_amount, card_id, created_at, expires_at)
    )
    conn.commit()
    new_id = cursor.lastrowid
    conn.close()
    return new_id, expires_at


def get_card_deposit(deposit_id):
    conn = _conn()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT id, user_id, username, requested_amount, exact_amount, card_id, status, expires_at FROM card_auto_deposits WHERE id = ?",
        (deposit_id,)
    )
    res = cursor.fetchone()
    conn.close()
    return res


def find_pending_card_match(amount, card_id=None):
    """Ищет pending-заявку с такой точной суммой. Если известна карта — приоритет ей."""
    conn = _conn()
    cursor = conn.cursor()
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    if card_id:
        cursor.execute(
            "SELECT id, user_id, username, exact_amount, card_id FROM card_auto_deposits "
            "WHERE status='pending' AND expires_at > ? AND exact_amount = ? AND card_id = ? ORDER BY id ASC LIMIT 1",
            (now, amount, card_id)
        )
        res = cursor.fetchone()
        if res:
            conn.close()
            return res
    cursor.execute(
        "SELECT id, user_id, username, exact_amount, card_id FROM card_auto_deposits "
        "WHERE status='pending' AND expires_at > ? AND exact_amount = ? ORDER BY id ASC LIMIT 1",
        (now, amount)
    )
    res = cursor.fetchone()
    conn.close()
    return res


def confirm_card_deposit(deposit_id, sms_text=None, admin_id=None):
    """Атомарно подтверждает заявку (только из 'pending'). True — подтвердили именно мы, можно зачислять деньги.
    Повторный вызов (ретрай вебхука, второй админ, SMS + ручное подтверждение) вернёт False — двойного зачисления нет."""
    conn = _conn()
    cursor = conn.cursor()
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    cursor.execute(
        "UPDATE card_auto_deposits SET status='confirmed', sms_text=?, admin_id=?, confirmed_at=? WHERE id=? AND status='pending'",
        (sms_text, admin_id, now, deposit_id)
    )
    ok = cursor.rowcount > 0
    conn.commit()
    conn.close()
    return ok


def cancel_card_deposit(deposit_id, admin_id=None):
    conn = _conn()
    cursor = conn.cursor()
    cursor.execute(
        "UPDATE card_auto_deposits SET status='cancelled', admin_id=? WHERE id=? AND status='pending'",
        (admin_id, deposit_id)
    )
    ok = cursor.rowcount > 0
    conn.commit()
    conn.close()
    return ok


def get_pending_card_deposits():
    conn = _conn()
    cursor = conn.cursor()
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    cursor.execute(
        "SELECT id, user_id, username, requested_amount, exact_amount, card_id, created_at, expires_at "
        "FROM card_auto_deposits WHERE status='pending' AND expires_at > ? ORDER BY id ASC",
        (now,)
    )
    rows = cursor.fetchall()
    conn.close()
    return rows
