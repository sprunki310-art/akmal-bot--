"""Telegram-бот. Импорт пакета регистрирует все обработчики."""
from app.bot.instance import bot  # noqa: F401
from app.bot import handlers, callbacks  # noqa: F401  (регистрация через декораторы)
