import os
import logging
from dotenv import load_dotenv

load_dotenv()

logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)
logger = logging.getLogger(__name__)

# --- Константы магазина ---
STAR_PRICE = 230

PREMIUM_PRICES = {3: 162000, 6: 215000, 12: 415000}

# --- Каталог Brawl Stars (ручное исполнение через Supercell ID) ---
# icon — эмодзи-плейсхолдер вместо картинки (реальные арты Brawl Stars — IP Supercell)
BRAWL_STARS_PRODUCTS = [
    {"id": "brawl_pass",      "name": "Brawl Pass",      "icon": "/brawl-pass.png",      "price": 90000},
    {"id": "brawl_pass_plus", "name": "Brawl Pass Plus", "icon": "/brawl-pass-plus.png", "price": 115000},
    {"id": "pro_pass",        "name": "Pro Pass",        "icon": "/pro-pass.png",        "price": 190000},
    {"id": "gem_30",          "name": "30 Gems",         "icon": "/gems.png", "price": 25000},
    {"id": "gem_80",          "name": "80 Gems",         "icon": "/gems.png", "price": 45000},
    {"id": "gem_170",         "name": "170 Gems",        "icon": "/gems.png", "price": 85000},
    {"id": "gem_360",         "name": "360 Gems",        "icon": "/gems.png", "price": 150000},
    {"id": "gem_950",         "name": "950 Gems",        "icon": "/gems.png", "price": 365000},
    {"id": "gem_2000",        "name": "2000 Gems",       "icon": "/gems.png", "price": 690000},
]

# --- Каталог Roblox (Robux, ручное исполнение через логин/пароль аккаунта) ---
ROBLOX_PRODUCTS = [
    {"id": "robux_40",   "name": "40 Robux",   "icon": "/robux.png", "amount": 40,   "price": 10000},
    {"id": "robux_80",   "name": "80 Robux",   "icon": "/robux.png", "amount": 80,   "price": 20000},
    {"id": "robux_160",  "name": "160 Robux",  "icon": "/robux.png", "amount": 160,  "price": 37000},
    {"id": "robux_400",  "name": "400 Robux",  "icon": "/robux.png", "amount": 400,  "price": 80000},
    {"id": "robux_800",  "name": "800 Robux",  "icon": "/robux.png", "amount": 800,  "price": 135000},
    {"id": "robux_1700", "name": "1700 Robux", "icon": "/robux.png", "amount": 1700, "price": 260000},
]

# --- Каталог Standoff 2 Golda (ручное исполнение через продажу скина на площадке) ---
STANDOFF_GOLD_PRICE_PER_UNIT = 140  # 14 000 сум за каждые 100 golda
STANDOFF_GOLD_PRODUCTS = [
    {"id": f"gold_{n}", "name": f"{n} golda", "icon": "/golda.png", "amount": n, "price": n * STANDOFF_GOLD_PRICE_PER_UNIT}
    for n in range(100, 1001, 100)
]

# Правила, которые покупатель обязан соблюдать до завершения сделки Standoff Golda
STANDOFF_RULES_TEXT = (
    "❗️ *Обязательные правила до завершения сделки:*\n"
    "• не менять аватар;\n"
    "• не менять ник;\n"
    "• не снимать скин с продажи;\n"
    "• не изменять цену;\n"
    "• соблюдать условия до завершения сделки."
)

MIN_STARS = 50
MIN_DEPOSIT = 1000

REFERRAL_BONUS = 3000  # начисляется рефереру за первую покупку приглашённого

# Канал, куда публикуются отзывы покупателей
REVIEW_CHANNEL = os.getenv("REVIEW_CHANNEL", "@akmal_otzivi")

# Реквизиты для ручного пополнения (карта/телефон) — резервный способ,
# проверяется администратором вручную в админ-панели мини-аппа
MANUAL_CARD_NUMBER = os.getenv("MANUAL_CARD_NUMBER", "")  # без значения по умолчанию: чужая карта в коде = деньги клиентов уйдут не туда

# ── Автоплатёж через @CardXabarBot / @HUMOcardbot ──
# Пользователь вводит только сумму (без комментария). Бот-скрипт
# telegram_sms_listener.py слушает уведомления банка в вашем личном
# Telegram-аккаунте и шлёт их сюда, на /api/sms/webhook, где ищется
# pending-заявка с такой же суммой (в пределах CARD_DEPOSIT_TTL_MINUTES).
SMS_WEBHOOK_SECRET = os.getenv("SMS_WEBHOOK_SECRET", "")  # секрет для /api/sms/webhook
CARD_DEPOSIT_TTL_MINUTES = int(os.getenv("CARD_DEPOSIT_TTL_MINUTES", "5"))

WELCOME_MESSAGES = {
    'uz': (
        "👋 *Assalomu alaykum!*\n\n"
        "🌟 *Telegram Stars va Premium sotib olishga xush kelibsiz!*\n\n"
        "👇 Quyidagi tugmani bosib do'konni oching:"
    ),
    'ru': (
        "👋 *Привет!*\n\n"
        "🌟 *Добро пожаловать в Akmal's Stars для покупки Telegram Stars!*\n\n"
        "👇 Нажмите кнопку ниже, чтобы открыть магазин:"
    )
}

# --- Telegram ---
# Всё берётся из переменных окружения (на сервере или из локального .env).
BOT_TOKEN = os.getenv('BOT_TOKEN')
BOT_USERNAME = os.getenv('BOT_USERNAME')  # необязательно: без него username спросим у Telegram
# ID админов — числовые Telegram ID через запятую, например: 810102024,1353187194
ADMIN_ID = os.getenv('ADMIN_ID', '')
# Сколько секунд живёт подпись initData Mini App (защита от повторного использования украденных данных)
INIT_DATA_MAX_AGE = int(os.getenv('INIT_DATA_MAX_AGE', '86400'))
# Сколько прокси стоит перед приложением (Railway/Cloudflare = 1). Нужно, чтобы бан по IP нельзя было обойти
# подделкой заголовка X-Forwarded-For. 0 — приложение открыто напрямую в интернет, заголовок не доверяем.
TRUSTED_PROXY_COUNT = int(os.getenv('TRUSTED_PROXY_COUNT', '1'))
# Кому пишет пользователь по кнопке «Связаться с администратором» (username без @). Если админов несколько — через запятую,
# в ссылку идёт первый. Старое имя переменной NFT_ADMIN_USERNAME тоже читается.
SUPPORT_USERNAME = ([u.strip().lstrip('@') for u in os.getenv('SUPPORT_USERNAME', os.getenv('NFT_ADMIN_USERNAME', 'akmal_adm')).split(',') if u.strip()] or ['akmal_adm'])[0]
# Владельцы: только они назначают/снимают админов в панели. Полный список админов (владельцы +
# назначенные) — app.db.admins.ADMIN_IDS.
OWNER_IDS = [int(i.strip()) for i in ADMIN_ID.split(',') if i.strip().isdigit()]

# URL мини-аппа (Telegram WebApp), который открывается из бота
WEBAPP_URL = os.getenv("WEBAPP_URL", "")

# --- Путь к базе данных ---
# Приоритет: DB_PATH из окружения -> /mnt/data -> /data -> ./persistent_data.
# На сервере примонтируйте volume в /data (или задайте DB_PATH), иначе БД
# будет стираться при каждом передеплое контейнера.
_db_env = os.getenv('DB_PATH')
if _db_env:
    os.makedirs(os.path.dirname(os.path.abspath(_db_env)), exist_ok=True)
    DB_NAME = _db_env
elif os.path.exists('/mnt/data'):
    DB_NAME = '/mnt/data/database.db'
elif os.path.exists('/data'):
    DB_NAME = '/data/database.db'
else:
    BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # корень проекта
    PERSISTENT_DIR = os.path.join(BASE_DIR, 'persistent_data')
    os.makedirs(PERSISTENT_DIR, exist_ok=True)
    DB_NAME = os.path.join(PERSISTENT_DIR, 'database.db')
    logger.warning("⚠️ Постоянный том не найден — БД лежит в %s и пропадёт при передеплое контейнера.", DB_NAME)

# --- Freedom Pay ---
FREEDOM_MERCHANT_ID = os.getenv('FREEDOM_MERCHANT_ID')
FREEDOM_SECRET_KEY = os.getenv('FREEDOM_SECRET_KEY')
FREEDOM_API_URL = os.getenv('FREEDOM_API_URL', 'https://api.freedompay.uz/v1/payments')

# --- TON ---
TON_DEPOSIT_ADDRESS = os.getenv('TON_DEPOSIT_ADDRESS')
TON_API_KEY = os.getenv('TON_API_KEY')

# --- Fragment API ---
FRAGMENT_API_URL = "https://api.fragment-api.com/v1"
FRAGMENT_API_KEY = os.getenv("FRAGMENT_API_KEY")
FRAGMENT_PHONE = os.getenv("FRAGMENT_PHONE")
FRAGMENT_MNEMONICS = os.getenv("FRAGMENT_MNEMONICS")

# --- Проверки конфигурации ---
if not BOT_TOKEN:
    logger.error("❌ BOT_TOKEN не найден в переменных окружения.")

if not OWNER_IDS:
    logger.warning("⚠️ ADMIN_ID не задан (или пуст) — админ-панель и кнопки модерации будут недоступны.")

if not WEBAPP_URL:
    logger.warning("⚠️ WEBAPP_URL не задан — кнопка открытия магазина не будет показана.")

if not FREEDOM_MERCHANT_ID or not FREEDOM_SECRET_KEY:
    logger.warning("⚠️ Учётные данные Freedom Pay не найдены.")

if not FRAGMENT_API_KEY or not FRAGMENT_PHONE or not FRAGMENT_MNEMONICS:
    logger.warning("⚠️ Учётные данные Fragment API не найдены.")

if not MANUAL_CARD_NUMBER:
    logger.warning("⚠️ MANUAL_CARD_NUMBER не задан — пополнение картой недоступно.")
elif not SMS_WEBHOOK_SECRET:
    logger.warning("⚠️ SMS_WEBHOOK_SECRET не установлен — автоподтверждение карточных платежей работать не будет.")
