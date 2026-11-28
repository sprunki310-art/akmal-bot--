"""Звёздный баланс."""

from app.db.connection import _conn


# ==================== ЗВЁЗДНЫЙ БАЛАНС (отдельно от денежного) ====================

def get_star_balance(user_id):
    conn = _conn()
    cursor = conn.cursor()
    cursor.execute("SELECT star_balance FROM users WHERE user_id = ?", (user_id,))
    row = cursor.fetchone()
    conn.close()
    return row[0] if row and row[0] is not None else 0


def try_deduct_star_balance(user_id, qty):
    """Атомарно списывает qty звёзд, только если их хватает. True — списано.
    Защищает от двойного вывода (двойной тап / два запроса одновременно)."""
    conn = _conn()
    cursor = conn.cursor()
    cursor.execute(
        "UPDATE users SET star_balance = COALESCE(star_balance, 0) - ? "
        "WHERE user_id = ? AND COALESCE(star_balance, 0) >= ?", (qty, user_id, qty)
    )
    ok = cursor.rowcount > 0
    conn.commit()
    conn.close()
    return ok


def update_star_balance(user_id, delta):
    conn = _conn()
    cursor = conn.cursor()
    cursor.execute("UPDATE users SET star_balance = COALESCE(star_balance, 0) + ? WHERE user_id = ?", (delta, user_id))
    conn.commit()
    conn.close()
