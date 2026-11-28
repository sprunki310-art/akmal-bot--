"""Рассылка админа: состояние и фоновый воркер."""

import threading
import time

from app.config import logger
from app.integrations import notify as tg_notify


# ==================== РАССЫЛКА (админ пишет всем, кто нажимал /start) ====================

_broadcast_lock = threading.Lock()


_broadcast_state = {"running": False, "total": 0, "sent": 0, "failed": 0}


def _broadcast_worker(text, user_ids):
    global _broadcast_state
    sent, failed = 0, 0
    for uid in user_ids:
        ok = tg_notify.send_message(uid, text)
        if ok:
            sent += 1
        else:
            failed += 1
        with _broadcast_lock:
            _broadcast_state["sent"] = sent
            _broadcast_state["failed"] = failed
        # Telegram Bot API допускает ~30 сообщений/сек — держим запас, чтобы не словить 429
        time.sleep(0.05)
    with _broadcast_lock:
        _broadcast_state["running"] = False
    logger.info(f"📢 Рассылка завершена: доставлено {sent}, не удалось {failed} из {len(user_ids)}")
