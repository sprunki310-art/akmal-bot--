"""Мелкие форматтеры текста (суммы, экранирование Markdown)."""




def fmt_amount(value):
    """Форматирует сумму с разделителем разрядов для текста уведомлений, напр. 1 234 567."""
    try:
        return f"{float(value):,.0f}".replace(",", " ")
    except (TypeError, ValueError):
        return str(value)


def md_escape(text):
    """Экранирует спецсимволы Telegram Markdown (legacy) в пользовательском тексте
    (названия товаров, ники и т.п.), чтобы случайная одиночная *, _ или `
    в вводе не ломала парсинг ВСЕГО сообщения на стороне Telegram — без экранирования
    Bot API просто отклоняет отправку целиком, и уведомление тихо теряется."""
    if not text:
        return text
    text = str(text)
    for ch in ("_", "*", "`", "["):
        text = text.replace(ch, "\\" + ch)
    return text
