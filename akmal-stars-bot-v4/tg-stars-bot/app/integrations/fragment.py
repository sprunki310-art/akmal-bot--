"""
Fragment API — HTTP версия с прокси и сохранением токена в БД
"""

import hashlib
import os
import time
import requests
import sqlite3
from app.config import (
    FRAGMENT_API_URL, FRAGMENT_API_KEY, FRAGMENT_PHONE,
    FRAGMENT_MNEMONICS, DB_NAME, logger
)

FRAGMENT_PROXY = os.getenv("FRAGMENT_PROXY")

def get_proxies():
    if FRAGMENT_PROXY:
        logger.info(f"🔀 Используется прокси: {FRAGMENT_PROXY.split('@')[-1]}")
        return {"http": FRAGMENT_PROXY, "https": FRAGMENT_PROXY}
    return None


FRAGMENT_PROXY_FALLBACK_DIRECT = os.getenv("FRAGMENT_PROXY_FALLBACK_DIRECT", "1") != "0"
FRIENDLY_NET_ERROR = "Сервис временно недоступен, попробуйте позже. Баланс возвращён."


def _post(url, **kwargs):
    """POST через прокси; если прокси мёртв — одна попытка напрямую (отключается FRAGMENT_PROXY_FALLBACK_DIRECT=0)."""
    kwargs.setdefault("timeout", (10, 60))  # (connect, read)
    proxies = get_proxies()
    try:
        return requests.post(url, proxies=proxies, **kwargs)
    except (requests.exceptions.ProxyError, requests.exceptions.ConnectTimeout, requests.exceptions.SSLError) as e:
        if proxies and FRAGMENT_PROXY_FALLBACK_DIRECT:
            logger.warning(f"⚠️ Прокси недоступен ({type(e).__name__}), пробую напрямую...")
            return requests.post(url, proxies=None, **kwargs)
        raise


def _db():
    return sqlite3.connect(DB_NAME, timeout=30)


def _json(res):
    """Тело ответа как dict; HTML/пустой ответ (502 от прокси, Cloudflare) не роняет обработку."""
    try:
        data = res.json()
        return data if isinstance(data, dict) else {"data": data}
    except ValueError:
        return {}


def _key_fingerprint():
    """Отпечаток текущих учётных данных: токен, полученный со старым ключом/телефоном, после замены не используется."""
    raw = f"{(FRAGMENT_API_KEY or '').strip()}|{(FRAGMENT_PHONE or '').strip()}"
    return hashlib.sha256(raw.encode()).hexdigest()[:16]


def load_fragment_token():
    """Загружает токен из БД, только если он получен с теми же FRAGMENT_API_KEY / FRAGMENT_PHONE."""
    try:
        conn = _db()
        try:
            rows = dict(conn.execute(
                "SELECT key, value FROM settings WHERE key IN ('fragment_token', 'fragment_token_key')").fetchall())
        finally:
            conn.close()
        token = rows.get("fragment_token")
        if not token:
            return None
        if rows.get("fragment_token_key") != _key_fingerprint():
            logger.info("🔁 Ключ Fragment изменился — старый токен не используется, нужна новая авторизация.")
            return None
        return token
    except Exception as e:
        logger.error(f"❌ Ошибка чтения токена из БД: {e}")
    return None


def save_fragment_token(token):
    """Сохраняет токен в БД вместе с отпечатком ключа, которым он получен."""
    try:
        conn = _db()
        try:
            conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('fragment_token', ?)", (token,))
            conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('fragment_token_key', ?)", (_key_fingerprint(),))
            conn.commit()
        finally:
            conn.close()
        logger.info("✅ Токен Fragment сохранён в БД.")
    except Exception as e:
        logger.error(f"❌ Ошибка сохранения токена в БД: {e}")


def clear_fragment_token():
    """Удаляет протухший токен, чтобы следующий запрос авторизовался заново, а не повторял ту же ошибку."""
    try:
        conn = _db()
        try:
            conn.execute("DELETE FROM settings WHERE key IN ('fragment_token', 'fragment_token_key')")
            conn.commit()
        finally:
            conn.close()
    except Exception as e:
        logger.error(f"❌ Ошибка удаления токена из БД: {e}")


def authenticate_fragment():
    if not FRAGMENT_API_KEY or not FRAGMENT_PHONE or not FRAGMENT_MNEMONICS:
        logger.error("❌ FRAGMENT_API_KEY / FRAGMENT_PHONE / FRAGMENT_MNEMONICS не заданы.")
        return None

    try:
        payload = {
            "api_key": FRAGMENT_API_KEY.strip(),
            "phone_number": FRAGMENT_PHONE.strip(),
            # фраза могла быть вставлена через запятые, кавычки или переносы строк
            "mnemonics": FRAGMENT_MNEMONICS.replace(",", " ").replace('"', " ").replace("'", " ").split(),
            "version": "V4R2",
        }

        logger.info("🔐 Авторизация в Fragment API...")

        res = None
        for attempt in range(3):
            try:
                res = _post(f"{FRAGMENT_API_URL}/auth/authenticate/", json=payload, timeout=(10, 60))
                break
            except (requests.exceptions.Timeout, requests.exceptions.ConnectionError):
                logger.warning(f"⚠️ Таймаут авторизации, попытка {attempt + 1}/3...")
                if attempt < 2:
                    time.sleep(5)

        if res is None:
            logger.error("❌ Все 3 попытки авторизации завершились таймаутом")
            return None

        if res.status_code in (200, 201):
            token = _json(res).get("token")
            if token:
                save_fragment_token(token)
                logger.info("✅ Авторизация Fragment успешна.")
                return token
            logger.error(f"❌ Токен не получен. Ответ: {res.text[:500]}")
            return None
        logger.error(f"❌ Ошибка авторизации Fragment: {res.status_code} — {res.text[:500]}")
        return None

    except Exception as e:
        logger.error(f"❌ Исключение при авторизации Fragment: {e}")
        return None


_TOKEN_ERROR_MARKERS = ("token", "jwt", "unauthorized", "not authenticated", "credentials", "signature")


def _is_token_error(res):
    """Протухший/чужой токен: Fragment отвечает не только 401, но и 403 / 400 с текстом про токен."""
    if res.status_code == 401:
        return True
    if res.status_code in (400, 403):
        return any(m in res.text.lower() for m in _TOKEN_ERROR_MARKERS)
    return False


def _send_order(token, path, payload, what):
    """Общий код заказа Stars/Premium: одна переавторизация при ошибке токена, понятные ошибки сети."""
    for attempt in range(2):
        try:
            if not token:
                token = authenticate_fragment()
                if not token:
                    return False, "Ошибка авторизации Fragment"
            headers = {"Authorization": f"JWT {token}", "Content-Type": "application/json"}
            logger.info(f"➡️ Fragment {what} → @{payload['username']} (попытка {attempt + 1})")
            res = _post(f"{FRAGMENT_API_URL}{path}", json=payload, headers=headers, timeout=(10, 60))

            if res.status_code in (200, 201):
                body = _json(res)
                if body.get("success") is False or body.get("ok") is False:
                    err = body.get("error") or body.get("message") or res.text
                    logger.error(f"❌ Fragment отклонил {what}: {str(err)[:500]}")
                    return False, str(err)
                logger.info(f"✅ Fragment {what} → @{payload['username']} выполнен")
                return True, "Успешно"

            if _is_token_error(res) and attempt == 0:
                logger.warning(f"⚠️ Токен Fragment недействителен ({res.status_code}), переавторизация...")
                clear_fragment_token()
                token = None
                continue

            logger.error(f"❌ Ошибка Fragment {what}: {res.status_code} — {res.text[:500]}")
            if _is_token_error(res):
                clear_fragment_token()
            return False, res.text or f"HTTP {res.status_code}"

        except requests.exceptions.Timeout:
            logger.error(f"❌ Таймаут Fragment {what}")
            return False, "Таймаут запроса"
        except requests.exceptions.ConnectionError as e:
            logger.error(f"❌ Нет соединения с Fragment API: {e}")
            return False, FRIENDLY_NET_ERROR
        except Exception as e:
            logger.error(f"❌ Исключение Fragment {what}: {e}")
            return False, str(e)

    return False, "Ошибка авторизации Fragment"


def send_stars(token, username, quantity):
    payload = {"username": username.strip().lstrip("@"), "quantity": int(quantity), "show_sender": False}
    return _send_order(token, "/order/stars/", payload, f"{int(quantity)} Stars")


def send_premium(token, username, months):
    payload = {"username": username.strip().lstrip("@"), "months": int(months), "show_sender": False}
    return _send_order(token, "/order/premium/", payload, f"Premium {int(months)} мес.")
