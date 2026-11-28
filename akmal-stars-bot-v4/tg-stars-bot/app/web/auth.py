"""Авторизация Mini App: проверка Telegram initData (HMAC), декораторы require_user / require_admin."""

import hashlib
import hmac
import json
import time
from flask import jsonify, request
from urllib.parse import parse_qsl

from app.config import BOT_TOKEN, INIT_DATA_MAX_AGE, logger
from app.db.admins import ADMIN_IDS, is_owner
from app.db import create_user, get_user, is_banned, record_user_ip
from app.web.security import security_alert, _client_ip


# ==================== ПРОВЕРКА TELEGRAM INIT DATA ====================

def _signed_fields(init_data: str) -> dict | None:
    """Поля initData, если HMAC-подпись Telegram верна, иначе None (возраст данных здесь не проверяется)."""
    if not init_data or not BOT_TOKEN:
        return None
    try:
        parsed = dict(parse_qsl(init_data, keep_blank_values=True))
        received_hash = parsed.pop("hash", None)
        if not received_hash:
            return None

        data_check_string = "\n".join(f"{k}={v}" for k, v in sorted(parsed.items()))
        secret_key = hmac.new(b"WebAppData", BOT_TOKEN.encode(), hashlib.sha256).digest()
        calculated_hash = hmac.new(secret_key, data_check_string.encode(), hashlib.sha256).hexdigest()

        if not hmac.compare_digest(calculated_hash, received_hash):
            return None
        return parsed
    except Exception as e:
        logger.error(f"Ошибка проверки initData: {e}")
        return None


def verify_telegram_data(init_data: str) -> dict | None:
    """Проверяет подпись и свежесть initData от Telegram WebApp. Возвращает dict с user или None."""
    parsed = _signed_fields(init_data)
    if parsed is None:
        return None
    try:
        # Подпись валидна вечно, поэтому утёкшие initData иначе работали бы бесконечно.
        if INIT_DATA_MAX_AGE:
            if time.time() - int(parsed.get("auth_date", "0")) > INIT_DATA_MAX_AGE:
                return None
        user_json = parsed.get("user")
        # parse_qsl уже декодировал значения; повторный unquote ломал JSON у имён с «%…» (человека не пускало в приложение)
        return json.loads(user_json) if user_json else None
    except (ValueError, TypeError) as e:
        logger.error(f"Ошибка разбора initData: {e}")
        return None


def _remember_ip(user_id: int) -> None:
    """Запоминает IP пользователя (для банов по IP и поиска мультиаккаунтов). Сбой здесь не должен ломать запрос."""
    try:
        record_user_ip(user_id, _client_ip())
    except Exception as e:
        logger.warning(f"Не удалось записать IP пользователя {user_id}: {e}")


def _looks_forged() -> bool:
    """initData прислана, но подпись не сходится (подделка / чужой токен). Просто протухшая подпись — не подделка."""
    header = request.headers.get("X-Telegram-Init-Data")
    return bool(header) and _signed_fields(header) is None


def get_user_from_request():
    init_data = request.headers.get("X-Telegram-Init-Data", "")
    return verify_telegram_data(init_data)


def ensure_user(tg_user):
    """Гарантирует, что пользователь есть в БД, возвращает строку users."""
    user_id = tg_user["id"]
    username = tg_user.get("username") or tg_user.get("first_name") or f"id{user_id}"
    db_user = get_user(user_id)
    if not db_user:
        create_user(user_id, username)
        db_user = get_user(user_id)
    return db_user


def require_user(f):
    from functools import wraps

    @wraps(f)
    def wrapper(*args, **kwargs):
        tg_user = get_user_from_request()
        if not tg_user:
            if _looks_forged():
                security_alert("forged_initdata", details=f"{request.method} {request.path}", ban_button=False)
            return jsonify({"error": "unauthorized"}), 401
        if tg_user["id"] not in ADMIN_IDS and is_banned(tg_user["id"]):
            return jsonify({"error": "banned"}), 403
        request.tg_user = tg_user
        _remember_ip(tg_user["id"])
        return f(*args, **kwargs)
    return wrapper


def require_admin(f):
    from functools import wraps

    @wraps(f)
    def wrapper(*args, **kwargs):
        tg_user = get_user_from_request()
        if not tg_user:
            if _looks_forged():
                security_alert("forged_initdata", details=f"{request.method} {request.path}", ban_button=False)
            return jsonify({"error": "unauthorized"}), 401
        if tg_user["id"] not in ADMIN_IDS:
            if is_banned(tg_user["id"]):
                return jsonify({"error": "banned"}), 403
            security_alert("admin_access", tg_user["id"], tg_user.get("username"), f"{request.method} {request.path}")
            return jsonify({"error": "forbidden"}), 403
        request.tg_user = tg_user
        _remember_ip(tg_user["id"])
        return f(*args, **kwargs)
    return wrapper


def require_owner(f):
    """Только владельцы (ADMIN_ID в окружении): управление списком админов."""
    from functools import wraps

    @wraps(f)
    @require_admin
    def wrapper(*args, **kwargs):
        if not is_owner(request.tg_user["id"]):
            security_alert("admin_access", request.tg_user["id"], request.tg_user.get("username"),
                           f"{request.method} {request.path} (не владелец)", ban_button=False)
            return jsonify({"error": "owner_only"}), 403
        return f(*args, **kwargs)
    return wrapper
