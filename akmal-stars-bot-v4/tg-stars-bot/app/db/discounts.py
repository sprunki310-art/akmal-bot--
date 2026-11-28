"""Персональные скидки пользователя (выпадают из тайного приза, применяются при покупке игр)."""

from app.db.connection import _conn
import datetime


def add_user_discount(user_id, percent, category, product_id="all", product_name="", expires_at=None):
    conn = _conn()
    cursor = conn.cursor()
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    cursor.execute(
        "INSERT INTO user_discounts (user_id, percent, category, product_id, product_name, used, created_at, expires_at) "
        "VALUES (?, ?, ?, ?, ?, 0, ?, ?)",
        (user_id, percent, category, product_id or "all", product_name or "", now, expires_at)
    )
    conn.commit()
    conn.close()


def get_active_user_discount(user_id, category, product_id=None):
    """Возвращает лучшую подходящую активную неиспользованную скидку пользователя.
    Сначала проверяются скидки конкретно на этот товар (product_id),
    затем скидки на все товары категории ('all'), затем общие ('any')."""
    conn = _conn()
    cursor = conn.cursor()
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    # 1. Точное совпадение по товару в категории или 'any'
    if product_id:
        cursor.execute(
            "SELECT id, percent, category, product_id, product_name, expires_at FROM user_discounts "
            "WHERE user_id=? AND used=0 AND (expires_at IS NULL OR expires_at > ?) "
            "AND (category=? OR category='any') AND product_id=? "
            "ORDER BY percent DESC LIMIT 1",
            (user_id, now, category, product_id)
        )
        row = cursor.fetchone()
        if row:
            conn.close()
            return row

    # 2. Скидка на все товары в категории или 'any'
    cursor.execute(
        "SELECT id, percent, category, product_id, product_name, expires_at FROM user_discounts "
        "WHERE user_id=? AND used=0 AND (expires_at IS NULL OR expires_at > ?) "
        "AND (category=? OR category='any') AND (product_id='all' OR product_id IS NULL OR product_id='') "
        "ORDER BY percent DESC LIMIT 1",
        (user_id, now, category)
    )
    row = cursor.fetchone()
    conn.close()
    return row


def get_active_user_discounts(user_id):
    """Возвращает список всех активных неиспользованных и неистекших скидок пользователя."""
    conn = _conn()
    cursor = conn.cursor()
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    cursor.execute(
        "SELECT id, percent, category, product_id, product_name, created_at, expires_at FROM user_discounts "
        "WHERE user_id=? AND used=0 AND (expires_at IS NULL OR expires_at > ?) "
        "ORDER BY percent DESC, id DESC",
        (user_id, now)
    )
    rows = cursor.fetchall()
    conn.close()
    return rows


def mark_user_discount_used(discount_id):
    conn = _conn()
    cursor = conn.cursor()
    cursor.execute("UPDATE user_discounts SET used=1 WHERE id=?", (discount_id,))
    conn.commit()
    conn.close()
