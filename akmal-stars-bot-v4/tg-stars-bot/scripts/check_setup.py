"""Проверка настройки: что заполнено, что нет и почему может не работать пополнение / отправка Stars через Fragment.

    python scripts/check_setup.py            # проверить настройки и связь с Telegram / Fragment / TON / вашим сайтом
    python scripts/check_setup.py --offline  # только проверить заполненность переменных, без интернета

Секретные значения на экран не выводятся.
"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import requests  # noqa: E402

from app import config as C  # noqa: E402

OFFLINE = "--offline" in sys.argv
OK, WARN, FAIL = "✅", "⚠️ ", "❌"
results = []


def report(status, title, hint=""):
    results.append(status)
    print(f"{status} {title}")
    if hint:
        print(f"     → {hint}")


def env(name):
    return (os.getenv(name) or "").strip()


def check_bot():
    token = C.BOT_TOKEN or ""
    if not token:
        return report(FAIL, "BOT_TOKEN не задан", "Токен от @BotFather. Без него бот не запустится.")
    if not re.fullmatch(r"\d{6,}:[\w-]{30,}", token):
        return report(FAIL, "BOT_TOKEN выглядит неправильно", "Должен быть вида 123456789:AA... (скопируйте из @BotFather целиком).")
    if OFFLINE:
        return report(OK, "BOT_TOKEN задан (связь не проверялась)")
    try:
        data = requests.get(f"https://api.telegram.org/bot{token}/getMe", timeout=15).json()
        if data.get("ok"):
            report(OK, f"Бот найден: @{data['result']['username']}")
            declared = env("BOT_USERNAME").lstrip("@")
            if declared and declared.lower() != data["result"]["username"].lower():
                report(WARN, f"BOT_USERNAME={declared} не совпадает с настоящим именем бота", "Удалите BOT_USERNAME из .env — бот узнает своё имя сам.")
        else:
            report(FAIL, "Telegram отклонил BOT_TOKEN", "Токен отозван или неверный — получите новый в @BotFather → /mybots → API Token.")
    except requests.RequestException as e:
        report(WARN, f"Не удалось связаться с Telegram: {e.__class__.__name__}", "Проверьте интернет/VPN и повторите.")


def check_admins():
    if C.OWNER_IDS:
        report(OK, f"Админов: {len(C.OWNER_IDS)}")
    else:
        report(FAIL, "ADMIN_ID не задан", "Числовые Telegram ID через запятую (узнать у @userinfobot). Без них не работает админка и кнопки «Одобрить».")


def check_webapp():
    url = env("WEBAPP_URL")
    if not url:
        return report(FAIL, "WEBAPP_URL не задан", "Публичный https-адрес сервера (Railway → Settings → Networking → Generate Domain). Без него нет кнопки магазина.")
    if not url.startswith("https://") or re.search(r"your-domain|example\.", url) or url.endswith("/"):
        return report(FAIL, f"WEBAPP_URL={url} выглядит неправильно", "Нужен реальный адрес вида https://имя.up.railway.app — с https и без слеша в конце.")
    if OFFLINE:
        return report(OK, "WEBAPP_URL задан (доступность не проверялась)")
    try:
        r = requests.get(url + "/", timeout=15)
        report(OK if r.status_code == 200 else FAIL, f"Сайт по WEBAPP_URL отвечает: HTTP {r.status_code}",
               "" if r.status_code == 200 else "Сервер запущен? Смотрите логи на Railway.")
        if C.SMS_WEBHOOK_SECRET:
            h = requests.post(url + "/api/sms/webhook", json={"secret": "проверка", "text": ""}, timeout=15)
            report(OK if h.status_code == 403 else FAIL, f"Вебхук автоплатежа доступен (ответ {h.status_code}, ожидался 403 на неверный секрет)",
                   "" if h.status_code == 403 else "Проверьте SMS_WEBHOOK_SECRET на сервере (503 = секрет не задан там).")
    except requests.RequestException as e:
        report(FAIL, f"Сайт по WEBAPP_URL недоступен: {e.__class__.__name__}", "Адрес неверный или сервис не запущен.")


def check_card_payments():
    card = C.MANUAL_CARD_NUMBER
    if not card:
        report(FAIL, "MANUAL_CARD_NUMBER не задан", "Номер карты, на которую клиенты переводят деньги. Без него пополнение картой отключено.")
    elif not re.fullmatch(r"\d{16}", card):
        report(WARN, "MANUAL_CARD_NUMBER — не 16 цифр", "Проверьте номер карты (без пробелов).")
    else:
        report(OK, f"Карта для пополнений: …{card[-4:]}")
    secret = C.SMS_WEBHOOK_SECRET
    if not secret:
        report(FAIL, "SMS_WEBHOOK_SECRET не задан → автоплатёж картой не работает",
               'Сгенерируйте: python -c "import secrets; print(secrets.token_urlsafe(32))" и впишите и в бота, и в слушатель.')
    elif len(secret) < 16:
        report(WARN, "SMS_WEBHOOK_SECRET слишком короткий", "Нужна длинная случайная строка (≥ 24 символа).")
    else:
        report(OK, "SMS_WEBHOOK_SECRET задан")
    missing = [n for n in ("TG_API_ID", "TG_API_HASH", "TG_SESSION_STRING") if not env(n)]
    if missing:
        report(WARN, f"Слушатель SMS не настроен (нет: {', '.join(missing)}) — карточные пополнения подтверждаются только вручную",
               "1) TG_API_ID/TG_API_HASH с https://my.telegram.org  2) python scripts/make_session.py → TG_SESSION_STRING  "
               "3) запустите scripts/telegram_sms_listener.py отдельным сервисом (Dockerfile.listener).")
    else:
        report(OK, "Для слушателя SMS заданы TG_API_ID / TG_API_HASH / TG_SESSION_STRING (запущен ли он — смотрите логи его сервиса)")


def check_fragment():
    missing = [n for n, v in (("FRAGMENT_API_KEY", C.FRAGMENT_API_KEY), ("FRAGMENT_PHONE", C.FRAGMENT_PHONE), ("FRAGMENT_MNEMONICS", C.FRAGMENT_MNEMONICS)) if not v]
    if missing:
        hints = {"FRAGMENT_MNEMONICS": "24 секретных слова кошелька TON, с которого Fragment оплачивает Stars/Premium (из Tonkeeper и т.п.: резервная копия)",
                 "FRAGMENT_API_KEY": "ключ из кабинета fragment-api.com", "FRAGMENT_PHONE": "номер телефона, привязанный к аккаунту fragment-api"}
        return report(FAIL, f"Fragment не настроен (нет: {', '.join(missing)}) → Stars и Premium не отправятся",
                      "; ".join(f"{n}: {hints[n]}" for n in missing))
    words = len(C.FRAGMENT_MNEMONICS.split())
    if words not in (12, 24):
        report(WARN, f"FRAGMENT_MNEMONICS содержит {words} слов", "Обычно 24 слова через пробел, без кавычек и переносов строк.")
    if OFFLINE:
        return report(OK, "Данные Fragment заданы (вход не проверялся)")
    try:
        from app.integrations.fragment import authenticate_fragment
        token = authenticate_fragment()
        report(OK if token else FAIL, "Вход в Fragment API удался" if token else "Вход в Fragment API не удался",
               "" if token else "Ключ, телефон или фраза неверны, либо у Fragment API закончился доступ. Подробности — в логе выше.")
    except Exception as e:  # noqa: BLE001
        report(WARN, f"Не удалось проверить Fragment: {e.__class__.__name__}", "Проверьте интернет/прокси (FRAGMENT_PROXY).")


def check_ton():
    if not C.TON_DEPOSIT_ADDRESS and not C.TON_API_KEY:
        return report(WARN, "TON не настроен — пополнение TON отключено (это нормально, если оно не нужно)")
    if not C.TON_DEPOSIT_ADDRESS or not C.TON_API_KEY:
        return report(FAIL, "TON настроен наполовину", "Нужны оба: TON_DEPOSIT_ADDRESS и TON_API_KEY (toncenter.com).")
    if OFFLINE:
        return report(OK, "TON_DEPOSIT_ADDRESS и TON_API_KEY заданы (связь не проверялась)")
    try:
        r = requests.get("https://toncenter.com/api/v2/getAddressBalance", params={"address": C.TON_DEPOSIT_ADDRESS},
                         headers={"X-API-Key": C.TON_API_KEY}, timeout=15)
        report(OK if r.status_code == 200 else FAIL, f"toncenter ответил HTTP {r.status_code}",
               "" if r.status_code == 200 else "Неверный TON_API_KEY или адрес кошелька.")
    except requests.RequestException as e:
        report(WARN, f"toncenter недоступен: {e.__class__.__name__}", "Проверьте интернет/DNS.")


def check_storage():
    path = C.DB_NAME
    folder = os.path.dirname(path)
    try:
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, ".write_test"), "w") as f:
            f.write("ok")
        os.remove(os.path.join(folder, ".write_test"))
        writable = True
    except OSError:
        writable = False
    if not writable:
        return report(FAIL, f"В папку базы нельзя писать: {folder}")
    persistent = folder.startswith(("/data", "/mnt/data")) or bool(env("DB_PATH"))
    report(OK if persistent else WARN, f"База данных: {path}",
           "" if persistent else "На хостинге примонтируйте Volume в /data (или задайте DB_PATH), иначе база сотрётся при деплое.")


if __name__ == "__main__":
    print("Проверка настройки" + (" (без интернета)" if OFFLINE else "") + "\n")
    for fn in (check_bot, check_admins, check_webapp, check_card_payments, check_fragment, check_ton, check_storage):
        try:
            fn()
        except Exception as e:  # noqa: BLE001
            report(WARN, f"{fn.__name__}: непредвиденная ошибка {e.__class__.__name__}: {e}")
    fails, warns = results.count(FAIL), results.count(WARN)
    print(f"\nИтог: {results.count(OK)} в порядке, {warns} предупреждений, {fails} проблем.")
    sys.exit(1 if fails else 0)
