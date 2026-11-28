"""Тайный приз."""

import datetime

from app.db.connection import _conn


# ==================== ТАЙНЫЙ ПРИЗ ====================

def get_mystery_prizes(only_active=False):
    conn = _conn()
    cursor = conn.cursor()
    q = "SELECT id, type, label, weight, payload FROM mystery_box_prizes"
    if only_active:
        q += " WHERE weight > 0"
    q += " ORDER BY id ASC"
    cursor.execute(q)
    rows = cursor.fetchall()
    conn.close()
    return rows


def add_mystery_prize(prize_type, label, weight, payload):
    conn = _conn()
    cursor = conn.cursor()
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    cursor.execute(
        "INSERT INTO mystery_box_prizes (type, label, weight, payload, created_at) VALUES (?, ?, ?, ?, ?)",
        (prize_type, label, weight, payload, now)
    )
    conn.commit()
    new_id = cursor.lastrowid
    conn.close()
    return new_id


def update_mystery_prize(prize_id, label, weight, payload):
    conn = _conn()
    cursor = conn.cursor()
    cursor.execute(
        "UPDATE mystery_box_prizes SET label=?, weight=?, payload=? WHERE id=?",
        (label, weight, payload, prize_id)
    )
    conn.commit()
    conn.close()


def delete_mystery_prize(prize_id):
    conn = _conn()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM mystery_box_prizes WHERE id=?", (prize_id,))
    conn.commit()
    conn.close()


def add_mystery_opening(user_id, username, prize_id, prize_type, prize_label, result_text, price, status="completed"):
    conn = _conn()
    cursor = conn.cursor()
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    cursor.execute(
        "INSERT INTO mystery_box_openings (user_id, username, prize_id, prize_type, prize_label, result_text, price, status, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (user_id, username, prize_id, prize_type, prize_label, result_text, price, status, now)
    )
    conn.commit()
    new_id = cursor.lastrowid
    conn.close()
    return new_id


def get_mystery_opening(opening_id):
    conn = _conn()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT id, user_id, username, prize_type, prize_label, result_text, status, created_at, price FROM mystery_box_openings WHERE id = ?",
        (opening_id,)
    )
    res = cursor.fetchone()
    conn.close()
    return res


def get_pending_mystery_openings():
    conn = _conn()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT id, user_id, username, prize_type, prize_label, result_text, status, created_at "
        "FROM mystery_box_openings WHERE status = 'pending_admin' ORDER BY id ASC"
    )
    rows = cursor.fetchall()
    conn.close()
    return rows


def set_mystery_opening_status(opening_id, new_status, old_status=None):
    conn = _conn()
    cursor = conn.cursor()
    if old_status:
        cursor.execute("UPDATE mystery_box_openings SET status=? WHERE id=? AND status=?", (new_status, opening_id, old_status))
    else:
        cursor.execute("UPDATE mystery_box_openings SET status=? WHERE id=?", (new_status, opening_id))
    changed = cursor.rowcount
    conn.commit()
    conn.close()
    return changed == 1
