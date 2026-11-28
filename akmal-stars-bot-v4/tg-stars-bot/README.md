# Akmal's Stars — Telegram-бот + Mini App

Магазин Telegram Stars, Premium и игровых товаров (Brawl Stars, Roblox, Standoff 2, Steam). Бот только
приветствует и открывает Mini App (`/start`), вся логика — в HTTP API (Flask), которым пользуется
фронтенд `webapp_static/index.html`.

## Быстрый старт

```bash
pip install -r requirements.txt
cp .env.example .env            # заполните BOT_TOKEN, ADMIN_ID, WEBAPP_URL
python scripts/check_setup.py     # покажет, что не заполнено и почему не работают пополнение / Fragment
python main.py                    # бот + Mini App
python -m unittest discover -s tests -v
```

## Архитектура

Зависимости идут в одну сторону: `web` / `bot` → `services` → `db` / `integrations` → `config`.
Это проверяется тестом (`tests/test_api.py::ArchitectureTests`).

```
main.py                    # точка входа: БД → TON-монитор → Flask (поток) → бот (polling)
app/
  config.py                # переменные окружения и константы
  db/                      # SQLite по доменам: users, bans, tokens, payments, games, mystery, stars, ...
    schema.py              #   создание таблиц и миграции
    __init__.py            #   фасад: `from app.db import get_user, ...`
  services/                # бизнес-логика без Flask и Telegram: pricing, purchases, deposits, game_orders,
                           #   mystery (призы), moderation (баны), alerts, broadcast, excel_export
  integrations/            # fragment (Stars/Premium), freedom (карта), ton, notify (уведомления в Telegram)
  utils/                   # форматирование, base64, блокировки, разбор чисел
  web/
    __init__.py            #   create_app() + проверка IP-банов перед каждым запросом
    auth.py security.py ipban.py billing.py responses.py
    routes/                #   blueprint-ы: profile, shop, tokens, stars, games, deposits, reviews, broadcast,
                           #   admin_users (баны, статистика), admin_finance, admin_pricing, admin_games
  bot/                     # /start, кнопки «Одобрить/Отклонить» в уведомлениях админам, фоновый цикл TON
scripts/
  check_setup.py           # диагностика настройки
  make_session.py          # создаёт TG_SESSION_STRING для слушателя SMS
  telegram_sms_listener.py # слушает банковских ботов → /api/sms/webhook
webapp_static/             # фронтенд Mini App
tests/                     # API, гонки при зачислении денег, баны, правила слоёв
Dockerfile  Dockerfile.listener  railway.json
```

Где что менять: новая ручка → `app/web/routes/` (+ логика в `app/services/`, SQL в `app/db/`).

## Что умеет админка

- **Депозиты, игровые заявки, тайные призы**: у каждой заявки «Подтвердить» и «Отклонить / Отменить».
  При отклонении можно указать **причину**, её получит пользователь в Telegram. Деньги/токены возвращаются автоматически,
  повторное нажатие (второй админ, двойной клик) ничего не вернёт второй раз.
- **Баны** (вкладка «Баны»): по Telegram ID, по @username, по IP-адресу или подсети (`203.0.113.0/24`),
  навсегда или на срок (1 ч … 30 дней), с причиной. Кнопка «IP» у пользователя показывает адреса, с которых он
  заходил, и другие аккаунты с тех же адресов (мультиаккаунты). Опция «заблокировать и все его IP».
  Защита от ошибок: нельзя забанить админа, адрес админа и слишком широкую подсеть (шире /16);
  админы не блокируются по IP.

- **Админы** (вкладка «Админы»): владельцы — ID из переменной `ADMIN_ID` — назначают админов по Telegram ID
  или @username (если человек уже открывал бота) и снимают их. Назначенный админ сразу видит админку и получает
  заявки, без перезапуска. Владельца из панели снять нельзя — только убрав его ID из `ADMIN_ID`.

> Бан по IP работает за прокси корректно только при верном `TRUSTED_PROXY_COUNT` (Railway = 1, напрямую = 0).
> Осторожно: у мобильных операторов один адрес могут делить сотни людей.

## Настройка пополнения и Fragment

`python scripts/check_setup.py` (без аргументов проверяет и связь) покажет, чего не хватает.

**Пополнение вручную** (чек/скрин → админ подтверждает) работает сразу: нужны `ADMIN_ID`, `MANUAL_CARD_NUMBER`.

**Автоплатёж картой** (подтверждение само по SMS от @CardXabarBot / @HUMOcardbot):
1. `SMS_WEBHOOK_SECRET` — длинная случайная строка, одинаковая у бота и слушателя.
2. На https://my.telegram.org → API development tools получите `TG_API_ID` и `TG_API_HASH`.
3. У себя на компьютере: `pip install -r requirements-listener.txt`, затем `python scripts/make_session.py` —
   введите телефон аккаунта, который получает сообщения банковских ботов, и код из Telegram.
   Скрипт выдаст `TG_SESSION_STRING` (ключ от аккаунта, храните как пароль).
4. Запустите слушатель **отдельным сервисом**: на Railway — New Service из того же репозитория,
   Settings → Build → Dockerfile Path = `Dockerfile.listener`; переменные: `TG_API_ID`, `TG_API_HASH`,
   `TG_SESSION_STRING`, `WEBAPP_URL`, `SMS_WEBHOOK_SECRET`.
5. Клиент вводит сумму, получает точную сумму с копейками-«меткой», платит — слушатель присылает SMS на вебхук,
   заявка подтверждается по совпадению суммы.

**Fragment** (отправка Stars и Premium): `FRAGMENT_API_KEY`, `FRAGMENT_PHONE` и `FRAGMENT_MNEMONICS`
(24 слова кошелька TON, с которого Fragment оплачивает заказы). Без любого из трёх Stars не отправятся.

**TON** (необязательно): `TON_DEPOSIT_ADDRESS` + `TON_API_KEY` (toncenter.com).
**Freedom Pay** (необязательно): `FREEDOM_MERCHANT_ID` + `FREEDOM_SECRET_KEY`.

## Деплой на Railway

1. Загрузите содержимое папки проекта в репозиторий GitHub (`.env` не загружайте — он в `.gitignore`).
2. New Project → Deploy from GitHub → Railway соберёт `Dockerfile`.
3. Variables → вставьте переменные из `.env` (кроме `WEBAPP_URL`).
4. Settings → Volumes → добавьте Volume, mount path `/data` (иначе база сотрётся при деплое).
5. Settings → Networking → Generate Domain → полученный адрес впишите в `WEBAPP_URL` (без слеша в конце).
6. Не увеличивайте число экземпляров: бот работает в одном процессе.
7. Для автоплатежа — второй сервис со слушателем (см. выше).
8. После первого запуска перевыпустите токены, которые светились в переписках или файлах.
