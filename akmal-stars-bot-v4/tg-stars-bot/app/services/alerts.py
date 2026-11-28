"""Состояние и тексты оповещений админам (безопасность, сбои Fragment)."""

import re
import threading
import time

from app.db.admins import ADMIN_IDS
from app.integrations import notify as tg_notify
from app.utils.formatting import md_escape


# ==================== БЕЗОПАСНОСТЬ: БАНЫ, ОПОВЕЩЕНИЯ АДМИНАМ ====================

SECURITY_ALERT_COOLDOWN = 300   # не чаще одного оповещения одного типа по одному пользователю/IP за 5 минут


_alert_last = {}


_alert_lock = threading.Lock()


SECURITY_TITLES = {
    "forged_initdata": "Подделка авторизации Mini App",
    "admin_access": "Попытка доступа к админ-панели",
    "withdraw_abuse": "Попытка вывести больше разрешённого",
    "double_spend": "Попытка двойной траты баланса (гонка запросов)",
    "bad_webhook_secret": "Неверный секрет SMS-вебхука",
}


def classify_send_error(err_msg):
    """Превращает «сырой» ответ Fragment в короткий код причины. Пользователю показывается только
    понятный текст по этому коду — технические подробности (кошельки, балансы, JSON) ему не отдаются."""
    t = str(err_msg or "").lower()
    if "not enough funds" in t or "insufficient" in t:
        return "service_funds"
    if "авториз" in t or "unauthorized" in t or "jwt" in t:
        return "service_unavailable"
    if "таймаут" in t or "timeout" in t or "timed out" in t:
        return "timeout"
    if "временно недоступен" in t or "connection" in t:
        return "service_unavailable"
    if any(k in t for k in ("no telegram users", "user not found", "username not found", "not found", "не найден")):
        return "user_not_found"
    return "unknown"


_fragment_alert_last = {}


def notify_fragment_failure(reason, raw_err, context):
    """Админам — настоящая причина сбоя (например, не хватает TON на кошельке Fragment), пользователю — нет."""
    if reason == "user_not_found":
        return
    now = time.time()
    with _alert_lock:
        if now - _fragment_alert_last.get(reason, 0) < 600:
            return
        _fragment_alert_last[reason] = now
    raw = str(raw_err or "")
    if reason == "service_funds":
        bal = re.search(r"balance:\s*'?([\d.]+)\s*TON", raw)
        tot = re.search(r"transaction total:\s*([\d.]+)\s*TON", raw)
        extra = ""
        if bal and tot:
            extra = f"\nНа кошельке: *{bal.group(1)} TON*, нужно для заказа: *{tot.group(1)} TON*"
        text = (f"⛔ *На кошельке Fragment не хватает TON!*{extra}\n\n"
                f"Покупки звёзд и Premium сейчас не проходят (пользователям деньги возвращаются). "
                f"Пополните TON-кошелёк.\n📝 {md_escape(context)}")
    else:
        text = f"⚠️ *Сбой отправки через Fragment* ({md_escape(reason)})\n📝 {md_escape(context)}\n❗ {md_escape(raw[:300])}"
    threading.Thread(target=tg_notify.notify_admins, args=(ADMIN_IDS, text), daemon=True).start()
