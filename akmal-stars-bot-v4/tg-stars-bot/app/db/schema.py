"""Схема БД: создание таблиц и миграции."""

import sqlite3

from app.config import logger
from app.db.connection import _conn


def init_db():
    conn = _conn()
    cursor = conn.cursor()

    # 1. Пользователи
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            username TEXT,
            balance REAL DEFAULT 0.0,
            referrer_id INTEGER,
            language TEXT DEFAULT 'ru',
            created_at TEXT
        )
    ''')

    # 2. Транзакции (покупки, начисления, возвраты)
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS transactions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            amount REAL,
            type TEXT,
            status TEXT,
            description TEXT,
            timestamp TEXT
        )
    ''')

    # 3. Платежи Freedom Pay
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS payments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            amount REAL,
            payment_id TEXT UNIQUE,
            status TEXT,
            timestamp TEXT
        )
    ''')

    # 5. Настройки / курс TON / счётчик заказов
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY,
            value TEXT
        )
    ''')

    # 6. Заявки на ручное пополнение (карта/телефон + скрин), теперь модерируются
    #    из админ-панели мини-аппа, а не в чате с ботом.
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS manual_deposits (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            username TEXT,
            amount REAL,
            photo TEXT,
            status TEXT DEFAULT 'pending',
            admin_id INTEGER,
            created_at TEXT,
            decided_at TEXT
        )
    ''')

    # 7. Отзывы, оставленные после покупки
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS reviews (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            order_id INTEGER,
            product TEXT,
            text TEXT,
            created_at TEXT
        )
    ''')

    # 8. Заявки на автоплатёж по картам (Uzcard/Humo/Visa) — подтверждаются
    #    автоматически по входящей банковской SMS через /api/sms/webhook
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS card_auto_deposits (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            username TEXT,
            requested_amount REAL,
            exact_amount REAL,
            card_id TEXT,
            status TEXT DEFAULT 'pending',
            sms_text TEXT,
            admin_id INTEGER,
            created_at TEXT,
            expires_at TEXT,
            confirmed_at TEXT
        )
    ''')

    # 9. Заявки на игровые товары (Brawl Stars, Roblox, Standoff и т.п.) —
    #    оплачиваются с баланса, исполняются администратором вручную.
    #    extra — JSON с доп. данными по категории (email, логин/пароль, скин...).
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS game_orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            username TEXT,
            category TEXT,
            product_id TEXT,
            product_name TEXT,
            price REAL,
            extra TEXT,
            status TEXT DEFAULT 'new',
            admin_id INTEGER,
            created_at TEXT,
            updated_at TEXT
        )
    ''')

    # Активные скидки, выпавшие из тайного бокса (одноразовые, на конкретную игру
    # или на любую) — применяются автоматически при следующей покупке.
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS user_discounts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            percent REAL,
            category TEXT,
            used INTEGER DEFAULT 0,
            created_at TEXT
        )
    ''')

    # Безопасный фикс структуры, если таблица users уже существовала без поля language
    try:
        cursor.execute("ALTER TABLE users ADD COLUMN language TEXT DEFAULT 'ru'")
    except sqlite3.OperationalError:
        pass
    try:
        cursor.execute("ALTER TABLE users ADD COLUMN star_balance INTEGER DEFAULT 0")
    except sqlite3.OperationalError:
        pass
    try:
        cursor.execute("ALTER TABLE user_discounts ADD COLUMN product_id TEXT DEFAULT 'all'")
    except sqlite3.OperationalError:
        pass
    try:
        cursor.execute("ALTER TABLE user_discounts ADD COLUMN product_name TEXT DEFAULT ''")
    except sqlite3.OperationalError:
        pass
    try:
        cursor.execute("ALTER TABLE user_discounts ADD COLUMN expires_at TEXT")
    except sqlite3.OperationalError:
        pass

    # Внутренняя валюта (токены): баланс в users + журнал операций
    try:
        cursor.execute("ALTER TABLE users ADD COLUMN token_balance INTEGER DEFAULT 0")
    except sqlite3.OperationalError:
        pass
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS token_transactions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            amount INTEGER,
            type TEXT,
            description TEXT,
            ref TEXT,
            timestamp TEXT
        )
    ''')
    # Тайный приз (бокс за токены): пул призов, который задаёт админ, и журнал открытий
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS mystery_box_prizes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            type TEXT NOT NULL,
            label TEXT NOT NULL,
            weight REAL NOT NULL DEFAULT 0,
            payload TEXT,
            created_at TEXT
        )
    ''')
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS mystery_box_openings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            username TEXT,
            prize_id INTEGER,
            prize_type TEXT,
            prize_label TEXT,
            result_text TEXT,
            price INTEGER,
            status TEXT DEFAULT 'completed',
            created_at TEXT
        )
    ''')
    # 3x. Блокировки пользователей (бан по ID) и журнал событий безопасности
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS banned_users (
            user_id INTEGER PRIMARY KEY,
            username TEXT,
            reason TEXT,
            banned_by INTEGER,
            banned_at TEXT,
            expires_at TEXT
        )
    ''')
    # Миграция: срок временного бана (в старых базах колонки ещё нет)
    try:
        cursor.execute("ALTER TABLE banned_users ADD COLUMN expires_at TEXT")
    except sqlite3.OperationalError:
        pass
    # Баны по IP-адресу или подсети (например, 203.0.113.0/24)
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS banned_ips (
            ip TEXT PRIMARY KEY,
            reason TEXT,
            banned_by INTEGER,
            banned_at TEXT,
            expires_at TEXT
        )
    ''')
    # Админы, назначенные в админ-панели (владельцы — в переменной ADMIN_ID)
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS admins (
            user_id INTEGER PRIMARY KEY,
            username TEXT,
            added_by INTEGER,
            added_at TEXT
        )
    ''')
    # С каких IP пользователь пользовался приложением (поиск мультиаккаунтов, баны по IP)
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS user_ips (
            user_id INTEGER,
            ip TEXT,
            first_seen TEXT,
            last_seen TEXT,
            hits INTEGER DEFAULT 1,
            PRIMARY KEY (user_id, ip)
        )
    ''')
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_user_ips_ip ON user_ips (ip)")
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS security_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            username TEXT,
            kind TEXT,
            details TEXT,
            ip TEXT,
            created_at TEXT
        )
    ''')
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_sec_events_user ON security_events (user_id, kind, id DESC)")

    cursor.execute("CREATE INDEX IF NOT EXISTS idx_token_tx_user ON token_transactions (user_id, id DESC)")
    cursor.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_token_tx_ref ON token_transactions (type, ref) WHERE ref IS NOT NULL")

    conn.commit()
    conn.close()
    logger.info("✅ База данных успешно инициализирована, все таблицы проверены.")
