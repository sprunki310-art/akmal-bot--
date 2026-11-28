"""Inline-кнопки в уведомлениях админам: одобрить / отклонить / забанить.

Бизнес-логика живёт в app/services — те же функции вызывают и HTTP-эндпоинты админки.
"""
from app.bot.instance import bot
from app.config import logger
from app.db.admins import ADMIN_IDS
from app.services.deposits import deposit_admin_approve, deposit_admin_reject
from app.services.game_orders import game_order_admin_complete, game_order_admin_cancel, standoff_screenshot_decide
from app.services.moderation import admin_ban, admin_unban


# ==================== ИГРОВЫЕ ЗАЯВКИ (Steam): КНОПКИ «ВЫПОЛНЕНО / ОТМЕНИТЬ» ====================

@bot.callback_query_handler(func=lambda call: bool(call.data) and call.data.startswith(("game_ok:", "game_no:")))
def game_order_callback(call):
    """Админ подтверждает или отменяет игровую заявку прямо из уведомления.
    Та же логика, что в «Админ → Игры» (сервисы из app/services): при выполнении клиенту
    уходит сообщение об успешном пополнении, при отмене деньги возвращаются на баланс."""
    try:
        if call.from_user.id not in ADMIN_IDS:
            bot.answer_callback_query(call.id, "Нет доступа", show_alert=True)
            return
        action, _, raw_id = call.data.partition(":")
        try:
            order_id = int(raw_id)
        except ValueError:
            bot.answer_callback_query(call.id, "Некорректная заявка")
            return

        done = action == "game_ok"
        ok, err = (game_order_admin_complete if done else game_order_admin_cancel)(order_id, call.from_user.id)
        verdict = None
        if ok:
            verdict = "✅ Выполнено" if done else "❌ Отменено, деньги возвращены"
            bot.answer_callback_query(call.id, verdict)
        else:
            reasons = {"not_found": "Заявка не найдена", "already_decided": "По этой заявке уже принято решение"}
            bot.answer_callback_query(call.id, reasons.get(err, "Ошибка"), show_alert=True)

        try:
            bot.edit_message_reply_markup(call.message.chat.id, call.message.message_id, reply_markup=None)
            if verdict:
                who = f"@{call.from_user.username}" if call.from_user.username else str(call.from_user.id)
                bot.edit_message_text(f"{call.message.text or ''}\n\n{verdict} · {who}",
                                      call.message.chat.id, call.message.message_id)
        except Exception as e:
            logger.warning(f"Не удалось обновить сообщение с игровой заявкой: {e}")
    except Exception as e:
        logger.error(f"Ошибка обработки кнопки игровой заявки: {e}")
        try:
            bot.answer_callback_query(call.id, "Ошибка, откройте «Админ → Игры» в мини-аппе")
        except Exception:
            pass


# ==================== ПОПОЛНЕНИЯ, СКРИНШОТЫ: КНОПКИ В УВЕДОМЛЕНИЯХ ====================

# префикс callback_data -> (сервисная функция, аргумент action или None, текст итога)
ADMIN_DECISIONS = {
    "dep_ok": (deposit_admin_approve, None, "✅ Пополнение зачислено"),
    "dep_no": (deposit_admin_reject, None, "❌ Отклонено"),
    "so_ok": (standoff_screenshot_decide, "confirm", "✅ Скриншот принят"),
    "so_no": (standoff_screenshot_decide, "reject", "❌ Скриншот отклонён"),
    # кнопки из оповещений безопасности (подозрительная активность)
    "ban": (admin_ban, None, "🚫 Пользователь заблокирован"),
    "unban": (admin_unban, None, "✅ Пользователь разблокирован"),
}


@bot.callback_query_handler(func=lambda call: bool(call.data) and call.data.split(":")[0] in ADMIN_DECISIONS)
def admin_decision_callback(call):
    """Единый обработчик кнопок «Одобрить / Отклонить» в уведомлениях админам.
    Логика — та же, что в соответствующих разделах «Админ» мини-аппа (общие сервисы app/services)."""
    try:
        if call.from_user.id not in ADMIN_IDS:
            bot.answer_callback_query(call.id, "Нет доступа", show_alert=True)
            return
        prefix, _, raw_id = call.data.partition(":")
        try:
            item_id = int(raw_id)
        except ValueError:
            bot.answer_callback_query(call.id, "Некорректная заявка")
            return

        func, action, verdict = ADMIN_DECISIONS[prefix]
        ok, err = func(item_id, action, call.from_user.id) if action else func(item_id, call.from_user.id)

        if ok:
            bot.answer_callback_query(call.id, verdict)
        else:
            reasons = {
                "not_found": "Заявка не найдена",
                "already_decided": "По этой заявке уже принято решение",
                "invalid_status": "По этой заявке уже принято решение",
                "already_banned": "Пользователь уже заблокирован",
                "cannot_ban_admin": "Нельзя заблокировать администратора",
                "not_banned": "Пользователь не заблокирован",
            }
            verdict = None
            bot.answer_callback_query(call.id, reasons.get(err, "Ошибка"), show_alert=True)

        # убираем кнопки и дописываем итог (подпись у фото, текст у обычного сообщения)
        try:
            bot.edit_message_reply_markup(call.message.chat.id, call.message.message_id, reply_markup=None)
            if verdict:
                who = f"@{call.from_user.username}" if call.from_user.username else str(call.from_user.id)
                new_text = f"{(call.message.caption or call.message.text or '')}\n\n{verdict} · {who}"
                if call.message.content_type == "photo":
                    bot.edit_message_caption(new_text, call.message.chat.id, call.message.message_id)
                else:
                    bot.edit_message_text(new_text, call.message.chat.id, call.message.message_id)
        except Exception as e:
            logger.warning(f"Не удалось обновить сообщение с заявкой: {e}")
    except Exception as e:
        logger.error(f"Ошибка обработки кнопки администратора: {e}")
        try:
            bot.answer_callback_query(call.id, "Ошибка, откройте нужный раздел «Админ» в мини-аппе")
        except Exception:
            pass
