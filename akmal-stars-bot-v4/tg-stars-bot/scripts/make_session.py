"""Создаёт TG_SESSION_STRING для scripts/telegram_sms_listener.py. Запускается ОДИН РАЗ на вашем компьютере.

Зачем: слушатель читает сообщения банковских ботов (@CardXabarBot, @HUMOcardbot) от имени вашего Telegram-аккаунта.
На сервере (Railway) вводить код из Telegram некому, поэтому вход делаем здесь, а результат — длинную строку —
кладём в переменную TG_SESSION_STRING.

Что понадобится:
  1. TG_API_ID и TG_API_HASH — получить на https://my.telegram.org → API development tools.
  2. Номер телефона аккаунта, который получает уведомления от банковских ботов, и код из Telegram.

ВАЖНО: строка сессии даёт полный доступ к аккаунту. Храните её как пароль и никому не показывайте.

Запуск:  python scripts/make_session.py
"""
import os
import sys

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

try:
    from telethon.sessions import StringSession
    from telethon.sync import TelegramClient
except ImportError:
    sys.exit("Установите зависимости: pip install -r requirements-listener.txt")


def main():
    api_id = os.getenv("TG_API_ID") or input("TG_API_ID: ").strip()
    api_hash = os.getenv("TG_API_HASH") or input("TG_API_HASH: ").strip()
    if not api_id.isdigit() or not api_hash:
        sys.exit("TG_API_ID должен быть числом, TG_API_HASH — строкой с my.telegram.org")
    print("Сейчас Telegram пришлёт код входа (и, если включена, попросит пароль двухэтапной защиты).")
    with TelegramClient(StringSession(), int(api_id), api_hash) as client:  # спросит телефон, код и пароль
        session = client.session.save()
    print("\n" + "=" * 70)
    print("Готово. Добавьте в .env (или в Variables на Railway):\n")
    print(f"TG_API_ID={api_id}")
    print(f"TG_API_HASH={api_hash}")
    print(f"TG_SESSION_STRING={session}")
    print("=" * 70)
    print("Никому не показывайте эту строку: с ней можно войти в ваш аккаунт.")


if __name__ == "__main__":
    main()
