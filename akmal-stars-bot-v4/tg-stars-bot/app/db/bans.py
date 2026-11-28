"""Блокировки: пользователи (навсегда или на срок), IP-адреса и подсети, журнал IP пользователей."""
import datetime
import ipaddress
import threading
import time

from app.db.connection import _conn

_FMT = "%Y-%m-%d %H:%M:%S"


def _now():
    return datetime.datetime.now().strftime(_FMT)


def _expires_at(hours):
    """Через сколько часов бан снимется сам. None / 0 — навсегда."""
    try:
        hours = float(hours)
    except (TypeError, ValueError):
        return None
    if hours <= 0:
        return None
    return (datetime.datetime.now() + datetime.timedelta(hours=hours)).strftime(_FMT)


# ==================== БАНЫ ПОЛЬЗОВАТЕЛЕЙ ====================

def is_banned(user_id):
    """Забанен ли пользователь прямо сейчас (временные баны по истечении срока перестают действовать)."""
    return get_ban(user_id) is not None


def get_ban(user_id):
    """Активный бан пользователя: {'reason', 'banned_at', 'expires_at'} или None."""
    try:
        conn = _conn()
        cursor = conn.cursor()
        cursor.execute(
            "SELECT reason, banned_at, expires_at FROM banned_users "
            "WHERE user_id = ? AND (expires_at IS NULL OR expires_at > ?)", (user_id, _now())
        )
        row = cursor.fetchone()
        conn.close()
    except Exception:
        return None
    return {"reason": row[0] or "", "banned_at": row[1], "expires_at": row[2]} if row else None


def ban_user(user_id, username=None, reason=None, banned_by=None, hours=None):
    """Блокирует пользователя по ID (работает и для тех, кого ещё нет в таблице users).
    hours — на сколько часов; не указано — навсегда."""
    conn = _conn()
    cursor = conn.cursor()
    if not username:
        cursor.execute("SELECT username FROM users WHERE user_id = ?", (user_id,))
        row = cursor.fetchone()
        username = row[0] if row else None
    cursor.execute(
        "INSERT OR REPLACE INTO banned_users (user_id, username, reason, banned_by, banned_at, expires_at) VALUES (?, ?, ?, ?, ?, ?)",
        (user_id, username, (reason or "")[:300], banned_by, _now(), _expires_at(hours))
    )
    conn.commit()
    conn.close()


def unban_user(user_id):
    conn = _conn()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM banned_users WHERE user_id = ?", (user_id,))
    ok = cursor.rowcount > 0
    conn.commit()
    conn.close()
    return ok


def get_banned_users(limit=200):
    """Активные баны: (user_id, username, reason, banned_by, banned_at, expires_at)."""
    conn = _conn()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT user_id, username, reason, banned_by, banned_at, expires_at FROM banned_users "
        "WHERE expires_at IS NULL OR expires_at > ? ORDER BY banned_at DESC LIMIT ?",
        (_now(), limit)
    )
    rows = cursor.fetchall()
    conn.close()
    return rows


def find_user_id_by_username(username):
    """ID пользователя по @username (без учёта регистра) или None."""
    username = (username or "").strip().lstrip("@")
    if not username:
        return None
    conn = _conn()
    cursor = conn.cursor()
    cursor.execute("SELECT user_id FROM users WHERE LOWER(username) = LOWER(?) ORDER BY created_at DESC LIMIT 1", (username,))
    row = cursor.fetchone()
    conn.close()
    return row[0] if row else None


# ==================== БАНЫ ПО IP / ПОДСЕТИ ====================

_cache = {"ts": 0.0, "nets": []}
_cache_lock = threading.Lock()
_CACHE_TTL = 5.0


def normalize_ip(value):
    """'1.2.3.4' или '1.2.3.0/24' -> каноничная строка. None, если это не IP/подсеть."""
    try:
        net = ipaddress.ip_network(str(value).strip(), strict=False)
    except ValueError:
        return None
    return str(net.network_address) if net.num_addresses == 1 else str(net)


def _invalidate_cache():
    with _cache_lock:
        _cache["ts"] = 0.0


def _active_networks():
    """[(network, reason, expires_at)] — кэш на пару секунд, чтобы не ходить в БД на каждый запрос."""
    with _cache_lock:
        if time.time() - _cache["ts"] < _CACHE_TTL:
            return _cache["nets"]
    conn = _conn()
    cursor = conn.cursor()
    cursor.execute("SELECT ip, reason, expires_at FROM banned_ips WHERE expires_at IS NULL OR expires_at > ?", (_now(),))
    nets = []
    for ip, reason, expires in cursor.fetchall():
        try:
            nets.append((ipaddress.ip_network(ip, strict=False), reason or "", expires))
        except ValueError:
            continue
    conn.close()
    with _cache_lock:
        _cache["nets"], _cache["ts"] = nets, time.time()
    return nets


def get_ip_ban(ip):
    """Активный бан, под который попадает этот адрес (точный IP или подсеть): {'ip','reason','expires_at'} или None."""
    try:
        addr = ipaddress.ip_address(str(ip).strip())
    except ValueError:
        return None
    if getattr(addr, "ipv4_mapped", None):
        addr = addr.ipv4_mapped
    for net, reason, expires in _active_networks():
        if addr.version == net.version and addr in net:
            return {"ip": str(net), "reason": reason, "expires_at": expires}
    return None


def ban_ip(ip, reason=None, banned_by=None, hours=None):
    """Блокирует IP или подсеть. Возвращает каноничную запись или None, если адрес некорректный."""
    norm = normalize_ip(ip)
    if not norm:
        return None
    conn = _conn()
    cursor = conn.cursor()
    cursor.execute(
        "INSERT OR REPLACE INTO banned_ips (ip, reason, banned_by, banned_at, expires_at) VALUES (?, ?, ?, ?, ?)",
        (norm, (reason or "")[:300], banned_by, _now(), _expires_at(hours))
    )
    conn.commit()
    conn.close()
    _invalidate_cache()
    return norm


def unban_ip(ip):
    norm = normalize_ip(ip)
    if not norm:
        return False
    conn = _conn()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM banned_ips WHERE ip = ?", (norm,))
    ok = cursor.rowcount > 0
    conn.commit()
    conn.close()
    _invalidate_cache()
    return ok


def get_banned_ips(limit=200):
    """Активные IP-баны: (ip, reason, banned_by, banned_at, expires_at)."""
    conn = _conn()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT ip, reason, banned_by, banned_at, expires_at FROM banned_ips "
        "WHERE expires_at IS NULL OR expires_at > ? ORDER BY banned_at DESC LIMIT ?", (_now(), limit)
    )
    rows = cursor.fetchall()
    conn.close()
    return rows


# ==================== С КАКИХ IP ЗАХОДИЛ ПОЛЬЗОВАТЕЛЬ ====================

_ip_seen = {}
_ip_seen_lock = threading.Lock()
_RECORD_EVERY = 600  # одну и ту же пару (пользователь, IP) пишем в БД не чаще раза в 10 минут


def record_user_ip(user_id, ip):
    """Запоминает, с какого IP пользователь пользуется приложением (для поиска мультиаккаунтов и банов по IP)."""
    ip = normalize_ip(ip)
    if not ip or not user_id:
        return
    now = time.time()
    key = (user_id, ip)
    with _ip_seen_lock:
        if now - _ip_seen.get(key, 0) < _RECORD_EVERY:
            return
        _ip_seen[key] = now
        if len(_ip_seen) > 50000:
            _ip_seen.clear()
    ts = _now()
    conn = _conn()
    cursor = conn.cursor()
    cursor.execute(
        "INSERT INTO user_ips (user_id, ip, first_seen, last_seen, hits) VALUES (?, ?, ?, ?, 1) "
        "ON CONFLICT(user_id, ip) DO UPDATE SET last_seen = excluded.last_seen, hits = hits + 1",
        (user_id, ip, ts, ts)
    )
    conn.commit()
    conn.close()


def get_user_ips(user_id, limit=50):
    """IP пользователя: (ip, first_seen, last_seen, hits), свежие сверху."""
    conn = _conn()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT ip, first_seen, last_seen, hits FROM user_ips WHERE user_id = ? ORDER BY last_seen DESC LIMIT ?", (user_id, limit)
    )
    rows = cursor.fetchall()
    conn.close()
    return rows


def get_users_by_ip(ip, exclude_user_id=None, limit=50):
    """Другие аккаунты, которые заходили с этого IP: (user_id, username, last_seen)."""
    conn = _conn()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT i.user_id, COALESCE(u.username, ''), i.last_seen FROM user_ips i "
        "LEFT JOIN users u ON u.user_id = i.user_id WHERE i.ip = ? AND i.user_id != ? ORDER BY i.last_seen DESC LIMIT ?",
        (ip, exclude_user_id or 0, limit)
    )
    rows = cursor.fetchall()
    conn.close()
    return rows
