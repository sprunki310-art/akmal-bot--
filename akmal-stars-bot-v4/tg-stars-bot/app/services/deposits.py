"""Пополнения: разбор SMS и решения админа по ручным депозитам."""

import re

from app.db import add_transaction, get_manual_deposit, set_manual_deposit_status, update_balance
from app.integrations import notify as tg_notify


def parse_amount_from_sms(text, our_card_number=None):
    """
    Парсит уведомление от @CardXabarBot (UzCard) или @HUMOcardbot (Humo).
    Форматы у провайдеров отличаются:

    CardXabarBot:
        🟢 Perevod na kartu
        ➕ 1 000.00 UZS          <- пробел = тысячи, точка = копейки
        💳 ***4031                <- маскировка: 3+ звёздочки

    HUMOcardbot:
        🎉 **Пополнение**
        ➕ **10.000,00 UZS**     <- обёрнуто в markdown-жирный; точка = тысячи, запятая = копейки
        💳 HUMOCARD *8012        <- маскировка: 1 звёздочка

    Правила:
    1. Учитываем ТОЛЬКО пополнения (строка с ➕), списания (➖) игнорируем полностью.
    2. Разделители тысяч/копеек определяются автоматически по тому, какой символ
       (точка или запятая) стоит ПОСЛЕДНИМ в числе — это и есть разделитель копеек.
    3. Если известен номер нашей карты — сверяем последние 4 цифры (💳 *XXXX или ***XXXX).
    """
    if not text:
        return None

    # Только пополнения — если в тексте есть признак списания, сразу выходим
    if '➖' in text or re.search(r'\bspisanie\b|\bсписание\b', text, re.IGNORECASE):
        return None
    if '➕' not in text:
        return None

    # [*_]* — пропускаем возможную markdown-разметку (**жирный**, __курсив__) вокруг суммы
    amount_match = re.search(
        r'➕\s*[*_]*\s*([\d\s.,\u00A0]+)\s*[*_]*\s*(?:UZS|сум|сўм|so\'?m)',
        text, re.IGNORECASE
    )
    if not amount_match:
        return None

    raw = amount_match.group(1).strip().replace('\u00A0', ' ')
    raw = re.sub(r'\s', '', raw)  # убираем пробелы (могут быть разделителем тысяч)
    if not raw:
        return None

    # Определяем разделитель копеек: последний по позиции символ '.' или ',' в числе.
    # "1000.00" -> копейки после точки. "10.000,00" -> копейки после запятой.
    last_dot = raw.rfind('.')
    last_comma = raw.rfind(',')
    if last_comma > last_dot:
        decimal_sep, thousand_sep = ',', '.'
    else:
        decimal_sep, thousand_sep = '.', ','

    cleaned = raw.replace(thousand_sep, '').replace(decimal_sep, '.')
    try:
        amount = float(cleaned)
    except ValueError:
        return None
    if amount <= 0:
        return None

    if our_card_number:
        card_match = re.search(r'\*+\s*(\d{4})', text)
        if card_match:
            our_last4 = re.sub(r'\D', '', our_card_number)[-4:]
            if card_match.group(1) != our_last4:
                return None  # операция по другой карте — не наша

    return amount


def deposit_admin_approve(deposit_id, admin_id):
    """Подтверждает заявку на пополнение (банкомат): зачисляет баланс и уведомляет клиента."""
    dep = get_manual_deposit(deposit_id)
    if not dep:
        return False, "not_found"
    if dep[5] != "pending":
        return False, "already_decided"
    _, target_id, username, amount, _, _ = dep
    if not set_manual_deposit_status(deposit_id, "approved", admin_id, expected=("pending",)):
        return False, "already_decided"  # второй клик / второй админ — деньги не зачисляем повторно
    update_balance(target_id, amount)
    add_transaction(target_id, amount, "manual_deposit", "success", f"Ручное пополнение, подтверждено админом {admin_id}")
    tg_notify.send_message(target_id, f"✅ *Ваш баланс пополнен!*\n\nПополнено: *+{amount:,.0f} сум*")
    return True, None


def deposit_admin_reject(deposit_id, admin_id, reason=""):
    """Отклоняет заявку на пополнение и уведомляет клиента (причина необязательна)."""
    dep = get_manual_deposit(deposit_id)
    if not dep:
        return False, "not_found"
    if dep[5] != "pending":
        return False, "already_decided"
    if not set_manual_deposit_status(deposit_id, "rejected", admin_id, expected=("pending",)):
        return False, "already_decided"
    tg_notify.send_message(
        dep[1],
        "❌ *Ваш запрос на пополнение баланса не прошёл проверку.*"
        + (f"\n\nПричина: {reason}" if reason else "")
        + "\n\nДля уточнения деталей обратитесь к администратору."
    )
    return True, None
