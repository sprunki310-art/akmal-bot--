"""Отзывы."""

import datetime

from app.db.connection import _conn


# ==================== ОТЗЫВЫ ====================

def add_review(user_id, order_id, product, text):
    conn = _conn()
    cursor = conn.cursor()
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    cursor.execute(
        "INSERT INTO reviews (user_id, order_id, product, text, created_at) VALUES (?, ?, ?, ?, ?)",
        (user_id, order_id, product, text, now)
    )
    conn.commit()
    conn.close()
