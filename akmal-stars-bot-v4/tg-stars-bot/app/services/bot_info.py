"""Username бота (из .env или через getMe, с кэшем)."""

from app.config import BOT_TOKEN, BOT_USERNAME, logger


_bot_username_cache = BOT_USERNAME or None


def get_bot_username():
    """Возвращает username бота: из .env, либо через getMe (с кэшем)."""
    global _bot_username_cache
    if _bot_username_cache:
        return _bot_username_cache
    try:
        import requests
        res = requests.get(f"https://api.telegram.org/bot{BOT_TOKEN}/getMe", timeout=10)
        data = res.json()
        username = data.get("result", {}).get("username")
        if username:
            _bot_username_cache = username
            return username
    except Exception as e:
        logger.warning(f"Не удалось получить username бота: {e}")
    return "bot"
