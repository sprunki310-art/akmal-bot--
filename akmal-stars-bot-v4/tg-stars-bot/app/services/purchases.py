"""Общая логика покупок: кэшбэк, реферальная награда, анонс в канале, получатель."""

from app.config import logger, REFERRAL_BONUS, REVIEW_CHANNEL
from app.db import (
    add_tokens,
    add_transaction,
    already_rewarded_for,
    calc_cashback_tokens,
    count_successful_purchases,
    get_token_balance,
    get_user,
    update_balance,
)
from app.integrations import notify as tg_notify
from app.utils.locks import key_lock


def _award_cashback(user_id, cost, ref, what):
    """Начисляет токены-кэшбэк за успешную покупку. Идемпотентно по ref.
    Возвращает (начислено, новый_баланс_токенов); ошибки токенов не ломают покупку."""
    try:
        tokens = calc_cashback_tokens(cost)
        earned = tokens if tokens > 0 and add_tokens(user_id, tokens, "cashback", f"Кэшбэк: {what}", ref=ref) else 0
        return earned, get_token_balance(user_id)
    except Exception as e:
        logger.warning(f"Не удалось начислить токены user={user_id} ref={ref}: {e}")
        return 0, 0


# ==================== ПОКУПКА ЗВЁЗД ====================

def _resolve_recipient(tg_user, data):
    """mode: 'self' | 'friend'. Возвращает (target_username, is_self)."""
    mode = data.get("mode", "self")
    if mode == "friend":
        username = (data.get("username") or "").strip().lstrip("@")
        if username.startswith("https://t.me/"):
            username = username.replace("https://t.me/", "")
        if not username or len(username) < 4:
            return None, False
        return username, False
    username = tg_user.get("username")
    return username, True


def _reward_referrer_if_first_purchase(buyer_id, buyer_username):
    try:
        buyer_row = get_user(buyer_id)
        referrer_id = buyer_row[3] if buyer_row else None
        if not referrer_id:
            return
        with key_lock(("referral", buyer_id)):  # две первые покупки одновременно не должны дать бонус дважды
            if count_successful_purchases(buyer_id) > 1 or already_rewarded_for(referrer_id, buyer_id):
                return
            update_balance(referrer_id, REFERRAL_BONUS)
            add_transaction(
                referrer_id, REFERRAL_BONUS, "referral_bonus", "success",
                f"Реферальный бонус за первую покупку пользователя {buyer_username} (ID: {buyer_id})"
            )
        tg_notify.send_message(
            referrer_id,
            f"💸 *Реферальный бонус!*\n\nВаш реферал @{buyer_username} совершил свою первую покупку!\n"
            f"💰 Вам начислено: *+{REFERRAL_BONUS:,} сум*",
        )
    except Exception as e:
        logger.error(f"Ошибка начисления реферального бонуса: {e}")


def _announce_order_in_channel(order_id, buyer_username):
    try:
        text = f"🛒 *Новый заказ №{order_id}*\n⏳ Ожидаем отзыв от @{buyer_username}..."
        tg_notify.send_message(REVIEW_CHANNEL, text)
    except Exception as e:
        logger.warning(f"Не удалось отправить уведомление в канал: {e}")
