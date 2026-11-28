"""Настройки, курс TON, счётчик заказов."""

from app.db.connection import _conn


# ==================== TON КУРС / СЧЁТЧИК ЗАКАЗОВ ====================

def set_ton_rate(rate):
    conn = _conn()
    cursor = conn.cursor()
    cursor.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('ton_rate', ?)", (str(rate),))
    conn.commit()
    conn.close()


def get_ton_rate():
    conn = _conn()
    cursor = conn.cursor()
    cursor.execute("SELECT value FROM settings WHERE key = 'ton_rate'")
    res = cursor.fetchone()
    conn.close()
    return float(res[0]) if res else 75000.0


def get_setting(key, default=None):
    """Универсальный доступ к таблице settings — для редактируемых из админки цен
    (star_price, premium_prices, product_prices и т.п.). Значение хранится как TEXT
    (обычно JSON), парсит сам вызывающий код."""
    conn = _conn()
    cursor = conn.cursor()
    cursor.execute("SELECT value FROM settings WHERE key = ?", (key,))
    res = cursor.fetchone()
    conn.close()
    return res[0] if res else default


def set_setting(key, value):
    conn = _conn()
    cursor = conn.cursor()
    cursor.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", (key, str(value)))
    conn.commit()
    conn.close()


def get_next_order_id():
    conn = _conn()
    cursor = conn.cursor()
    cursor.execute("BEGIN IMMEDIATE")  # чтение и увеличение счётчика — одна транзакция, иначе параллельные заказы получали одинаковый номер
    cursor.execute("SELECT value FROM settings WHERE key = 'order_counter'")
    res = cursor.fetchone()
    current = int(res[0]) if res else 0
    next_id = current + 1
    cursor.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('order_counter', ?)", (str(next_id),))
    conn.commit()
    conn.close()
    return next_id
