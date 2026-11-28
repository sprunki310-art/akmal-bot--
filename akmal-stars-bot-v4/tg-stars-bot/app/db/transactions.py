"""Транзакции."""

import datetime

from app.db.connection import _conn


# ==================== ТРАНЗАКЦИИ ====================

def add_transaction(user_id, amount, tx_type, status, description):
    conn = _conn()
    cursor = conn.cursor()
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    cursor.execute(
        "INSERT INTO transactions (user_id, amount, type, status, description, timestamp) VALUES (?, ?, ?, ?, ?, ?)",
        (user_id, amount, tx_type, status, description, now)
    )
    conn.commit()
    last_id = cursor.lastrowid
    conn.close()
    return last_id


def mark_transaction_status(user_id, tx_type, old_status, new_status):
    conn = _conn()
    cursor = conn.cursor()
    cursor.execute(
        "UPDATE transactions SET status=? WHERE user_id=? AND type=? AND status=? "
        "AND id = (SELECT id FROM transactions WHERE user_id=? AND type=? AND status=? ORDER BY id DESC LIMIT 1)",
        (new_status, user_id, tx_type, old_status, user_id, tx_type, old_status)
    )
    conn.commit()
    conn.close()


def count_successful_purchases(user_id):
    conn = _conn()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT COUNT(*) FROM transactions WHERE user_id = ? AND status = 'success' AND type IN ('buy_stars', 'buy_premium')",
        (user_id,)
    )
    n = cursor.fetchone()[0]
    conn.close()
    return n


def already_rewarded_for(referrer_id, buyer_id):
    conn = _conn()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT COUNT(*) FROM transactions WHERE user_id = ? AND type = 'referral_bonus' AND description LIKE ?",
        (referrer_id, f"%(ID: {buyer_id})%")  # точное совпадение: LIKE '%123%' находил и 1234, и 5123
    )
    n = cursor.fetchone()[0]
    conn.close()
    return n > 0
