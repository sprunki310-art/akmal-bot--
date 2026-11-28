"""Журнал событий безопасности."""

import datetime

from app.config import logger
from app.db.connection import _conn


# ==================== ЖУРНАЛ СОБЫТИЙ БЕЗОПАСНОСТИ ====================

def add_security_event(user_id, username, kind, details, ip=None):
    try:
        conn = _conn()
        cursor = conn.cursor()
        now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        cursor.execute(
            "INSERT INTO security_events (user_id, username, kind, details, ip, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (user_id, username, kind, (details or "")[:500], ip, now)
        )
        conn.commit()
        conn.close()
    except Exception as e:
        logger.error(f"Не удалось записать событие безопасности: {e}")


def count_security_events(user_id, since_minutes=60, kind=None):
    """Сколько событий безопасности было у пользователя за последние N минут."""
    since = (datetime.datetime.now() - datetime.timedelta(minutes=since_minutes)).strftime("%Y-%m-%d %H:%M:%S")
    conn = _conn()
    cursor = conn.cursor()
    if kind:
        cursor.execute("SELECT COUNT(*) FROM security_events WHERE user_id = ? AND kind = ? AND created_at >= ?", (user_id, kind, since))
    else:
        cursor.execute("SELECT COUNT(*) FROM security_events WHERE user_id = ? AND created_at >= ?", (user_id, since))
    n = cursor.fetchone()[0]
    conn.close()
    return n


def get_recent_security_events(limit=50):
    conn = _conn()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT id, user_id, username, kind, details, ip, created_at FROM security_events ORDER BY id DESC LIMIT ?",
        (limit,)
    )
    rows = cursor.fetchall()
    conn.close()
    return rows
