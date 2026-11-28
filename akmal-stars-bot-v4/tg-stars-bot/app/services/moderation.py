"""Блокировки пользователей и IP-адресов (используют и Mini App, и кнопки в Telegram)."""
import ipaddress

from app.db.admins import ADMIN_IDS
from app.db import (
    add_security_event, ban_ip, ban_user, find_user_id_by_username, get_user_ips,
    is_banned, normalize_ip, unban_ip, unban_user,
)
from app.integrations import notify as tg_notify

# Слишком широкую подсеть забанить нельзя: случайный «/8» отрежет от магазина целые провайдеры
_MIN_PREFIX = {4: 16, 6: 48}


def resolve_user_id(identifier):
    """ID из числа, '@username' или 'username'. None, если такого пользователя нет в базе."""
    text = str(identifier or "").strip()
    if not text:
        return None
    if text.lstrip("-").isdigit():
        value = int(text)
        return value if value > 0 else None
    return find_user_id_by_username(text)


def _until(hours):
    return f" Бан действует {int(hours)} ч." if hours and float(hours) >= 1 else ""


def admin_ban(target_id, admin_id, reason="", hours=None):
    """Блокирует пользователя по ID (hours — на срок, иначе навсегда). Возвращает (ok, error)."""
    if target_id in ADMIN_IDS:
        return False, "cannot_ban_admin"
    if is_banned(target_id):
        return False, "already_banned"
    ban_user(target_id, reason=reason, banned_by=admin_id, hours=hours)
    term = "навсегда" if not hours else f"на {hours} ч."
    add_security_event(target_id, None, "banned", f"Заблокирован админом {admin_id} {term}. {reason}".strip())
    try:
        tg_notify.send_message(
            target_id,
            "🚫 *Ваш доступ к магазину заблокирован.*" + (f"\n\nПричина: {reason}" if reason else "") + _until(hours)
            + "\n\nЕсли это ошибка — свяжитесь с администратором."
        )
    except Exception:
        pass
    return True, None


def admin_unban(target_id, admin_id):
    if not unban_user(target_id):
        return False, "not_banned"
    add_security_event(target_id, None, "unbanned", f"Разблокирован админом {admin_id}")
    try:
        tg_notify.send_message(target_id, "✅ *Доступ к магазину восстановлен.*")
    except Exception:
        pass
    return True, None


def _admin_networks():
    """IP-адреса, с которых заходили админы: их банить нельзя, иначе админ потеряет доступ к панели."""
    nets = []
    for admin in ADMIN_IDS:
        for row in get_user_ips(admin, limit=200):
            try:
                nets.append(ipaddress.ip_address(row[0]))
            except ValueError:
                pass
    return nets


def admin_ban_ip(ip_text, admin_id, reason="", hours=None, own_ip=None):
    """Блокирует IP или подсеть (например, 203.0.113.7 или 203.0.113.0/24). Возвращает (ok, значение_или_ошибка)."""
    norm = normalize_ip(ip_text)
    if not norm:
        return False, "invalid_ip"
    net = ipaddress.ip_network(norm, strict=False)
    if net.prefixlen < _MIN_PREFIX[net.version]:
        return False, "range_too_large"
    protected = _admin_networks()
    if own_ip:
        try:
            protected.append(ipaddress.ip_address(own_ip))
        except ValueError:
            pass
    if any(addr.version == net.version and addr in net for addr in protected):
        return False, "admin_ip"  # в подсеть попадает адрес администратора
    saved = ban_ip(norm, reason=reason, banned_by=admin_id, hours=hours)
    add_security_event(None, None, "ip_banned", f"IP {saved} заблокирован админом {admin_id}. {reason}".strip())
    return True, saved


def admin_ban_user_ips(target_id, admin_id, reason="", hours=None):
    """Блокирует все адреса, с которых заходил пользователь (кроме адресов админов). Возвращает список заблокированных."""
    banned = []
    for row in get_user_ips(target_id, limit=200):
        ok, _res = admin_ban_ip(row[0], admin_id, reason or f"IP пользователя {target_id}", hours)
        if ok:
            banned.append(row[0])
    return banned


def admin_unban_ip(ip_text, admin_id):
    norm = normalize_ip(ip_text)
    if not norm:
        return False, "invalid_ip"
    if not unban_ip(norm):
        return False, "not_banned"
    add_security_event(None, None, "ip_unbanned", f"IP {norm} разблокирован админом {admin_id}")
    return True, None
