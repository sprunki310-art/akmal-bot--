import os
import sys
import asyncio
import inspect
import sqlite3
import threading
import importlib
import traceback

import app.config

logger = app.config.logger


def run_in_thread(func, *args, **kwargs):
    def runner():
        try:
            if inspect.iscoroutinefunction(func):
                asyncio.run(func(*args, **kwargs))
            else:
                func(*args, **kwargs)
        except Exception:
            logger.error(f"Поток {func.__name__} упал:\n{traceback.format_exc()}")

    t = threading.Thread(target=runner, daemon=True)
    t.start()
    return t


def import_first(name, candidates):
    errors = []
    for module_path, attr in candidates:
        try:
            module = importlib.import_module(module_path)
            obj = getattr(module, attr)
            logger.info(f"{name}: найден {module_path}.{attr}")
            return obj
        except Exception as e:
            errors.append(f"  {module_path}.{attr} -> {type(e).__name__}: {e}")
    raise ImportError(f"{name} не найден. Пробовал:\n" + "\n".join(errors))


def has_users():
    c = sqlite3.connect(app.config.DB_NAME)
    try:
        return bool(c.execute(
            "select 1 from sqlite_master where type='table' and name='users'"
        ).fetchone())
    finally:
        c.close()


def setup_db():
    init_db = import_first("init_db", [
        ("app.db.init_db", "init_db"),
        ("app.db", "init_db"),
    ])
    init_db()
    if not has_users():
        import app.db.schema as schema
        schema.init_db()
    if not has_users():
        raise RuntimeError("Таблица users так и не создана")
    logger.info(f"БД готова: {app.config.DB_NAME}")


def patch_parse_errors(bot):
    """При ошибке разметки повторяет отправку простым текстом."""
    import telebot

    def wrap(name):
        orig = getattr(bot, name)

        def wrapper(*args, **kwargs):
            try:
                return orig(*args, **kwargs)
            except telebot.apihelper.ApiTelegramException as e:
                if "can't parse entities" not in str(e):
                    raise
                logger.warning(f"{name}: ошибка разметки, повторяю без parse_mode")
                kwargs["parse_mode"] = None
                old = getattr(bot, "parse_mode", None)
                bot.parse_mode = None
                try:
                    return orig(*args, **kwargs)
                finally:
                    bot.parse_mode = old

        setattr(bot, name, wrapper)

    for n in ("send_message", "edit_message_text", "send_photo",
              "edit_message_caption", "send_video", "send_animation", "send_document"):
        if hasattr(bot, n):
            wrap(n)
    logger.info("Защита от ошибок разметки подключена")


def find_ton_loop():
    mod = importlib.import_module("app.integrations.ton")
    for name in ("ton_background_loop", "monitor_deposits"):
        if hasattr(mod, name):
            return getattr(mod, name)
    raise ImportError("Функция TON-мониторинга не найдена")


def main():
    try:
        setup_db()
    except Exception:
        logger.error(f"Ошибка инициализации БД:\n{traceback.format_exc()}")
        sys.exit(1)

    try:
        run_in_thread(find_ton_loop())
        logger.info("✅ TON-мониторинг запущен")
    except Exception as e:
        logger.warning(f"TON-мониторинг не запущен: {e}")

    try:
        run_webapp = import_first("run_webapp", [("app.web.server", "run_webapp")])
        port = int(os.getenv("WEBAPP_PORT", os.getenv("PORT", "5000")))
        run_in_thread(run_webapp, port=port)
        logger.info(f"✅ Mini App запущен на порту {port}")
    except Exception:
        logger.error(f"Mini App не запущен:\n{traceback.format_exc()}")

    try:
        bot = import_first("bot", [("app.bot", "bot")])
        patch_parse_errors(bot)
        logger.info("🚀 Бот запущен (polling)")
        bot.infinity_polling()
    except Exception:
        logger.error(f"Бот упал:\n{traceback.format_exc()}")
        sys.exit(1)


if __name__ == "__main__":
    main()