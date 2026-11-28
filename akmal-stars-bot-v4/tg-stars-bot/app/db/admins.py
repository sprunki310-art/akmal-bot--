"""Админы: владельцы из окружения (ADMIN_ID) + админы, назначенные в админ-панели (таблица admins).

ADMIN_IDS — «живой» список: `uid in ADMIN_IDS`, перебор и len() каждый раз видят актуальный состав,
поэтому назначенный в панели админ сразу получает доступ и уведомления без перезапуска.
Владельцев (OWNER_IDS) нельзя снять из панели — только через переменную окружения.
"""

import datetime
import threading
import time

from app.config import OWNER_IDS
from app.db.connection import _conn

_CACHE_TTL = 30  # сек: подстраховка, если таблицу поменяли в обход этого модуля
_lock = threading.Lock()
_cache = {"ids": None, "at": 0.0}


def _load_db_admin_ids():
    conn = _conn()
    try:
        return [r[0] for r in conn.execute("SELECT user_id FROM admins ORDER BY added_at")]
    except Exception:
        return []  # таблицы ещё нет (до init_db) — работаем только с владельцами
    finally:
        conn.close()


def _invalidate():
    with _lock:
        _cache["ids"] = None


def get_admin_ids():
    """Владельцы + назначенные админы, без повторов, владельцы первыми."""
    with _lock:
        if _cache["ids"] is not None and time.time() - _cache["at"] < _CACHE_TTL:
            return list(_cache["ids"])
    ids = list(dict.fromkeys(list(OWNER_IDS) + _load_db_admin_ids()))
    with _lock:
        _cache["ids"], _cache["at"] = ids, time.time()
    return list(ids)


def is_owner(user_id):
    return user_id in OWNER_IDS


def list_admins():
    """[(user_id, username, added_by, added_at, is_owner)] — сначала владельцы."""
    conn = _conn()
    try:
        names = dict(conn.execute("SELECT user_id, username FROM users").fetchall())
        rows = conn.execute("SELECT user_id, username, added_by, added_at FROM admins ORDER BY added_at").fetchall()
    finally:
        conn.close()
    result = [(uid, names.get(uid), None, None, True) for uid in OWNER_IDS]
    result += [(uid, names.get(uid) or uname, by, at, False) for uid, uname, by, at in rows if uid not in OWNER_IDS]
    return result


def add_admin(user_id, username, added_by):
    """True — назначен; False — уже был админом/владельцем."""
    if user_id in OWNER_IDS:
        return False
    conn = _conn()
    try:
        cur = conn.execute(
            "INSERT OR IGNORE INTO admins (user_id, username, added_by, added_at) VALUES (?, ?, ?, ?)",
            (user_id, username, added_by, datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
        )
        conn.commit()
        added = cur.rowcount > 0
    finally:
        conn.close()
    _invalidate()
    return added


def remove_admin(user_id):
    """True — снят; False — не был назначенным админом (владельца так не снять)."""
    conn = _conn()
    try:
        cur = conn.execute("DELETE FROM admins WHERE user_id = ?", (user_id,))
        conn.commit()
        removed = cur.rowcount > 0
    finally:
        conn.close()
    _invalidate()
    return removed


class _LiveAdminIds:
    """Ведёт себя как список ID админов, но всегда отражает текущий состав."""

    def __contains__(self, user_id):
        return user_id in get_admin_ids()

    def __iter__(self):
        return iter(get_admin_ids())

    def __len__(self):
        return len(get_admin_ids())

    def __bool__(self):
        return bool(get_admin_ids())

    def __repr__(self):
        return f"ADMIN_IDS({get_admin_ids()!r})"


ADMIN_IDS = _LiveAdminIds()
