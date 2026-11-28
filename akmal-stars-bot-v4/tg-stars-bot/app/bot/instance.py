"""Экземпляр Telegram-бота (создаётся один раз)."""
import telebot

from app.config import BOT_TOKEN, logger

if not BOT_TOKEN:
    logger.critical("❌ BOT_TOKEN не найден в переменных окружения! Бот не может быть запущен.")
    raise ValueError("BOT_TOKEN is missing")

bot = telebot.TeleBot(BOT_TOKEN)
