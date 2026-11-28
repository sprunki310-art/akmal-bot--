"""Блокировка по IP: проверка перед каждым запросом к API."""
from flask import jsonify, request

from app.db.admins import ADMIN_IDS
from app.db import get_ip_ban
from app.web.auth import get_user_from_request
from app.web.security import _client_ip

# Вебхук банка шлёт запросы с нашего же слушателя, а не от клиентов — его IP-баны не касаются
_EXEMPT_PATHS = ("/api/sms/webhook",)


def ip_ban_guard():
    if not request.path.startswith("/api/") or request.path in _EXEMPT_PATHS:
        return None
    ban = get_ip_ban(_client_ip())
    if not ban:
        return None
    tg_user = get_user_from_request()
    if tg_user and tg_user.get("id") in ADMIN_IDS:
        return None  # админа не блокируем, даже если его адрес попал под бан подсети
    return jsonify({"error": "banned", "scope": "ip", "reason": ban["reason"], "expires_at": ban["expires_at"]}), 403
