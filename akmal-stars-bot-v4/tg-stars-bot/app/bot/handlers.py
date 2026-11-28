"""Команда /start: регистрация пользователя, реферальная ссылка, кнопка Mini App."""
from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton, WebAppInfo, Message

from app.bot.instance import bot
from app.config import WEBAPP_URL, WELCOME_MESSAGES, logger
from app.db.admins import ADMIN_IDS
from app.db import get_user, create_user, update_username, get_user_language, is_banned


def open_app_keyboard(lang: str) -> InlineKeyboardMarkup:
    markup = InlineKeyboardMarkup()
    if WEBAPP_URL:
        label = "🛍️ Do'konni ochish" if lang == "uz" else "🛍️ Открыть магазин"
        markup.add(InlineKeyboardButton(label, web_app=WebAppInfo(url=WEBAPP_URL)))
    return markup


@bot.message_handler(commands=['start'])
def start_command(message: Message):
    try:
        user_id = message.from_user.id
        username = message.from_user.username or ""

        # Заблокированным магазин не открываем (админов бан не касается)
        if user_id not in ADMIN_IDS and is_banned(user_id):
            bot.send_message(message.chat.id, "🚫 Ваш доступ к магазину заблокирован.\n\nЕсли это ошибка — свяжитесь с администратором.")
            return

        referrer_id = None
        args = message.text.split()
        if len(args) > 1 and args[1].startswith('ref_'):
            try:
                ref_val = int(args[1].split('_')[1])
                if ref_val != user_id:
                    referrer_id = ref_val
            except (IndexError, ValueError):
                pass

        user = get_user(user_id)
        is_new = not user
        if is_new:
            create_user(user_id, username, referrer_id)
            if referrer_id:
                try:
                    bot.send_message(
                        referrer_id,
                        f"🎉 *Новый реферал!*\n\nПо вашей ссылке зарегистрировался пользователь "
                        f"@{username or user_id}.\n💰 Вы получите бонус *3 000 сум*, когда он совершит "
                        f"свою первую покупку!",
                        parse_mode='Markdown'
                    )
                except Exception as e:
                    logger.warning(f"Не удалось уведомить реферера {referrer_id}: {e}")
        else:
            update_username(user_id, username)

        lang = get_user_language(user_id)
        welcome_text = WELCOME_MESSAGES.get(lang, WELCOME_MESSAGES['ru'])

        if not WEBAPP_URL:
            bot.send_message(
                message.chat.id,
                welcome_text + "\n\n⚠️ Магазин временно недоступен (не настроен WEBAPP_URL).",
                parse_mode='Markdown'
            )
            return

        bot.send_message(
            message.chat.id,
            welcome_text,
            reply_markup=open_app_keyboard(lang),
            parse_mode='Markdown'
        )
    except Exception as e:
        logger.error(f"Критическая ошибка обработки команды /start: {e}")
