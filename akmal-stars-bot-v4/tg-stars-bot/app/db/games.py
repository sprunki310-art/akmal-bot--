"""Игровые заявки."""

import datetime
import json

from app.db.connection import _conn


# ==================== ИГРОВЫЕ ЗАЯВКИ (Brawl Stars, Roblox, Standoff...) ====================

def create_game_order(user_id, username, category, product_id, product_name, price, extra=None, status="new"):
    conn = _conn()
    cursor = conn.cursor()
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    extra_json = json.dumps(extra, ensure_ascii=False) if extra is not None else None
    cursor.execute(
        "INSERT INTO game_orders (user_id, username, category, product_id, product_name, price, extra, status, created_at, updated_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (user_id, username, category, product_id, product_name, price, extra_json, status, now, now)
    )
    conn.commit()
    new_id = cursor.lastrowid
    conn.close()
    return new_id


def get_game_order(order_id):
    conn = _conn()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT id, user_id, username, category, product_id, product_name, price, extra, status "
        "FROM game_orders WHERE id = ?",
        (order_id,)
    )
    res = cursor.fetchone()
    conn.close()
    return res


def set_game_order_extra(order_id, extra, status):
    conn = _conn()
    cursor = conn.cursor()
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    extra_json = json.dumps(extra, ensure_ascii=False)
    cursor.execute(
        "UPDATE game_orders SET extra = ?, status = ?, updated_at = ? WHERE id = ?",
        (extra_json, status, now, order_id)
    )
    conn.commit()
    conn.close()


def set_game_order_status(order_id, status, admin_id=None, expected=None):
    """expected — допустимые текущие статусы (атомарная проверка). True, если статус изменён."""
    conn = _conn()
    cursor = conn.cursor()
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    sql = "UPDATE game_orders SET status = ?, admin_id = ?, updated_at = ? WHERE id = ?"
    params = [status, admin_id, now, order_id]
    if expected:
        sql += " AND status IN (" + ",".join("?" * len(expected)) + ")"
        params += list(expected)
    cursor.execute(sql, params)
    ok = cursor.rowcount > 0
    conn.commit()
    conn.close()
    return ok


def get_active_game_orders(category=None):
    """Заявки на любом активном этапе (не done/cancelled) — для админ-панели «Игры».
    В отличие от get_pending_game_orders (только 'pending_admin'), сюда попадают
    и промежуточные статусы многошаговых сделок (например, Standoff Golda:
    awaiting_screenshot -> screenshot_review -> in_progress -> bought -> transferred)."""
    statuses = ('pending_admin', 'screenshot_review', 'in_progress', 'bought', 'transferred')
    conn = _conn()
    cursor = conn.cursor()
    placeholders = ",".join("?" for _ in statuses)
    if category:
        cursor.execute(
            f"SELECT id, user_id, username, category, product_id, product_name, price, extra, status, created_at "
            f"FROM game_orders WHERE status IN ({placeholders}) AND category = ? ORDER BY id ASC",
            (*statuses, category)
        )
    else:
        cursor.execute(
            f"SELECT id, user_id, username, category, product_id, product_name, price, extra, status, created_at "
            f"FROM game_orders WHERE status IN ({placeholders}) ORDER BY id ASC",
            statuses
        )
    rows = cursor.fetchall()
    conn.close()
    return rows


def get_user_game_orders(user_id, limit=50):
    """Все игровые заявки конкретного пользователя, для вкладки «Заказы» в Mini App —
    позволяет пользователю вернуться к незавершённому шагу (ввод логина, скриншот),
    даже если он закрыл приложение между шагами."""
    conn = _conn()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT id, category, product_id, product_name, price, extra, status, created_at, updated_at "
        "FROM game_orders WHERE user_id = ? ORDER BY id DESC LIMIT ?",
        (user_id, limit)
    )
    rows = cursor.fetchall()
    conn.close()
    return rows
