"""Определение IP клиента и оповещения админов о подозрительных событиях."""

import threading
import time
from flask import request

from app.config import TRUSTED_PROXY_COUNT, logger
from app.db.admins import ADMIN_IDS
from app.db import add_security_event, count_security_events, is_banned
from app.integrations import notify as tg_notify
from app.services.alerts import _alert_last, _alert_lock, SECURITY_ALERT_COOLDOWN, SECURITY_TITLES
from app.utils.formatting import md_escape


def _client_ip():
    """IP клиента. За прокси берём адрес, добавленный ДОВЕРЕННЫМ прокси (N-й справа в X-Forwarded-For):
    левые элементы заголовка клиент пишет сам, и по ним бан по IP обходился бы одним заголовком."""
    xff = [p.strip() for p in request.headers.get("X-Forwarded-For", "").split(",") if p.strip()]
    if TRUSTED_PROXY_COUNT > 0 and len(xff) >= TRUSTED_PROXY_COUNT:
        return xff[-TRUSTED_PROXY_COUNT]
    return request.remote_addr or "?"


def security_alert(kind, user_id=None, username=None, details="", ban_button=True, min_events=1):
    """Пишет событие в журнал безопасности и оповещает админов в Telegram.
    Оповещение уходит не чаще SECURITY_ALERT_COOLDOWN на пару (тип, пользователь/IP), чтобы
    атакующий не мог завалить админов сообщениями. min_events — слать оповещение только если
    таких событий у пользователя за последние 10 минут набралось не меньше (для «мягких» случаев).
    Кнопка «Забанить» ставится только для подтверждённого пользователя (не для подделанных данных)
    и никогда — для админов."""
    try:
        ip = _client_ip()
        add_security_event(user_id, username, kind, details, ip)
        logger.warning(f"🚨 SECURITY {kind}: user={user_id} @{username} ip={ip} {details}")

        if min_events > 1 and user_id and count_security_events(user_id, 10, kind) < min_events:
            return
        key = (kind, user_id or ip)
        now = time.time()
        with _alert_lock:
            if now - _alert_last.get(key, 0) < SECURITY_ALERT_COOLDOWN:
                return
            _alert_last[key] = now

        who = ""
        if user_id:
            who = f"👤 @{md_escape(username or '—')} · 🆔 `{user_id}`\n"
        text = (
            f"🚨 *{SECURITY_TITLES.get(kind, kind)}*\n\n"
            f"{who}🌐 IP: `{ip}`\n"
            f"📝 {md_escape(str(details)[:300])}"
        )
        markup = None
        if ban_button and user_id and user_id not in ADMIN_IDS and not is_banned(user_id):
            markup = {"inline_keyboard": [[{"text": "🚫 Забанить", "callback_data": f"ban:{user_id}"}]]}
        threading.Thread(
            target=tg_notify.notify_admins, args=(ADMIN_IDS, text), kwargs={"reply_markup": markup}, daemon=True
        ).start()
    except Exception as e:
        logger.error(f"security_alert: ошибка {e}")
