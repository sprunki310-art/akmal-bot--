"""Рефералы."""

from app.db.connection import _conn


# ==================== РЕФЕРАЛЫ ====================

def get_referral_stats(user_id):
    conn = _conn()
    cursor = conn.cursor()
    cursor.execute("SELECT COUNT(*) FROM users WHERE referrer_id = ?", (user_id,))
    count = cursor.fetchone()[0] or 0
    cursor.execute(
        "SELECT COALESCE(SUM(amount), 0) FROM transactions WHERE user_id = ? AND type = 'referral_bonus'",
        (user_id,)
    )
    earned = cursor.fetchone()[0] or 0.0
    conn.close()
    return {"count": count, "total_earned": float(earned)}


def get_referral_list(user_id, limit=20):
    conn = _conn()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT username, created_at FROM users WHERE referrer_id = ? ORDER BY created_at DESC LIMIT ?",
        (user_id, limit)
    )
    rows = cursor.fetchall()
    conn.close()
    return rows
