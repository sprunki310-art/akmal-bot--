"""Статистика, фильтры и лента активности для админки."""

import datetime
import json

from app.db.connection import _conn


# ==================== СТАТИСТИКА ДЛЯ АДМИН-ПАНЕЛИ ====================

def get_admin_stats(exclude_user_ids=None):
    """Сводка для админки.

    exclude_user_ids — id, чей баланс не входит в «Баланс всех» (админы/разработчик):
    их баланс — служебный, а не деньги клиентов.
    Выручка и число заказов за сегодня считают не только звёзды/Premium,
    но и донаты в игры (game_orders; отменённые/возвращённые не учитываются).
    """
    conn = _conn()
    cursor = conn.cursor()
    exclude_user_ids = [int(i) for i in (exclude_user_ids or [])]

    cursor.execute("SELECT COUNT(*) FROM users")
    total_users = cursor.fetchone()[0]

    if exclude_user_ids:
        ph = ",".join("?" * len(exclude_user_ids))
        cursor.execute(f"SELECT COALESCE(SUM(balance),0) FROM users WHERE user_id NOT IN ({ph})", exclude_user_ids)
    else:
        cursor.execute("SELECT COALESCE(SUM(balance),0) FROM users")
    total_balance = cursor.fetchone()[0]

    today = datetime.datetime.now().strftime("%Y-%m-%d")
    cursor.execute(
        "SELECT COUNT(*), COALESCE(SUM(-amount),0) FROM transactions "
        "WHERE type IN ('buy_stars','buy_premium') AND status='success' AND timestamp LIKE ?",
        (f"{today}%",)
    )
    orders_stars, revenue_stars = cursor.fetchone()

    # Игровые донаты: платные заказы (price > 0), кроме отменённых (по ним деньги вернули)
    cursor.execute(
        "SELECT COUNT(*), COALESCE(SUM(price),0) FROM game_orders "
        "WHERE price > 0 AND status != 'cancelled' AND created_at LIKE ?",
        (f"{today}%",)
    )
    orders_games, revenue_games = cursor.fetchone()

    cursor.execute("SELECT COUNT(*) FROM manual_deposits WHERE status='pending'")
    pending_deposits = cursor.fetchone()[0]

    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    cursor.execute("SELECT COUNT(*) FROM card_auto_deposits WHERE status='pending' AND expires_at > ?", (now,))
    pending_card_auto = cursor.fetchone()[0]

    conn.close()
    return {
        "total_users": total_users or 0,
        "total_balance": float(total_balance or 0),
        "orders_today": (orders_stars or 0) + (orders_games or 0),
        "revenue_today": float(revenue_stars or 0) + float(revenue_games or 0),
        "revenue_stars_today": float(revenue_stars or 0),
        "revenue_games_today": float(revenue_games or 0),
        "pending_deposits": pending_deposits or 0,
        "pending_card_auto": pending_card_auto or 0,
    }


# ==================== АДМИН: ФИЛЬТРЫ ПОЛЬЗОВАТЕЛЕЙ, ИСТОРИЯ, МОНИТОРИНГ ====================

def list_users_filtered(mode="all", q=None, limit=30, offset=0):
    """Список пользователей для «Админ → Пользователи».

    mode:
      all  — все пользователи (новые сверху);
      high — только с балансом > 0, от самого большого к меньшему;
      low  — только с балансом > 0, от самого маленького к большему.
    q — необязательный поиск по ID (префикс) или username (подстрока), работает вместе с фильтром.
    Возвращает (rows, total): rows — (user_id, username, balance, referrer_id, created_at).
    """
    where, params = [], []
    q = (q or "").strip().lstrip("@")
    if q:
        if q.isdigit():
            where.append("CAST(user_id AS TEXT) LIKE ?")
            params.append(f"{q}%")
        else:
            where.append("username LIKE ?")
            params.append(f"%{q}%")
    if mode in ("high", "low"):
        where.append("COALESCE(balance, 0) > 0")
    where_sql = ("WHERE " + " AND ".join(where)) if where else ""

    if mode == "high":
        order = "ORDER BY balance DESC, user_id"
    elif mode == "low":
        order = "ORDER BY balance ASC, user_id"
    else:
        order = "ORDER BY created_at DESC, user_id DESC"

    conn = _conn()
    cursor = conn.cursor()
    cursor.execute(f"SELECT COUNT(*) FROM users {where_sql}", params)
    total = cursor.fetchone()[0]
    cursor.execute(
        f"SELECT user_id, username, balance, referrer_id, created_at FROM users {where_sql} {order} LIMIT ? OFFSET ?",
        params + [int(limit), int(offset)]
    )
    rows = cursor.fetchall()
    conn.close()
    return rows, total


GAME_CATEGORY_TITLES = {"brawlstars": "Brawl Stars", "roblox": "Roblox", "standoff": "Standoff 2", "steam": "Steam"}


def get_user_history(user_id, limit=200):
    """Полная история активности одного пользователя: пополнения, покупки, игровые
    донаты (с названием игры и товара), ручные корректировки, возвраты,
    заявки на пополнение «в ожидании/отклонено» и операции с токенами.
    Возвращает список событий, новые сверху:
      {kind, title, detail, amount, unit, status, timestamp}
    kind — группа для фильтра: deposit | spend | game | other.
    """
    conn = _conn()
    cursor = conn.cursor()
    events = []

    # Деньги: таблица transactions. Игровые заказы берём из game_orders (там видна игра и статус),
    # поэтому type='game_order' здесь пропускаем, чтобы не дублировать.
    cursor.execute(
        "SELECT type, amount, status, description, timestamp FROM transactions "
        "WHERE user_id = ? AND type != 'game_order' ORDER BY id DESC LIMIT ?",
        (user_id, limit)
    )
    for tx_type, amount, status, description, ts in cursor.fetchall():
        if tx_type in ("deposit", "manual_deposit", "card_auto_deposit", "admin_deposit"):
            kind = "deposit"
        elif tx_type in ("buy_stars", "buy_premium", "admin_remove"):
            kind = "spend"
        else:
            kind = "other"
        events.append({
            "kind": kind, "type": tx_type, "title": _TX_ACTIVITY.get(tx_type, (None, None))[1], "detail": description or "",
            "amount": float(amount or 0), "unit": "сум", "status": status, "timestamp": ts or "",
        })

    cursor.execute(
        "SELECT id, category, product_name, price, status, created_at FROM game_orders "
        "WHERE user_id = ? ORDER BY id DESC LIMIT ?",
        (user_id, limit)
    )
    for order_id, category, product_name, price, status, created_at in cursor.fetchall():
        game = GAME_CATEGORY_TITLES.get(category, category or "Игра")
        price = float(price or 0)
        events.append({
            "kind": "game", "type": "game_order", "title": f"{game}: {product_name}",
            "detail": f"Заявка №{order_id}" + (" · приз с карточки (бесплатно)" if price == 0 else ""),
            "amount": -price, "unit": "сум", "status": status, "timestamp": created_at or "",
        })

    # Заявки на пополнение, которые ещё не превратились в зачисление
    cursor.execute(
        "SELECT amount, status, created_at FROM manual_deposits WHERE user_id = ? AND status != 'approved' "
        "ORDER BY id DESC LIMIT ?",
        (user_id, limit)
    )
    for amount, status, created_at in cursor.fetchall():
        events.append({
            "kind": "deposit", "type": "manual_deposit_request", "title": "Заявка на пополнение (банкомат)",
            "detail": "Скрин чека отправлен на проверку", "amount": float(amount or 0), "unit": "сум",
            "status": "pending" if status == "pending" else "rejected", "timestamp": created_at or "",
        })

    # Токены
    cursor.execute(
        "SELECT amount, type, description, timestamp FROM token_transactions WHERE user_id = ? ORDER BY id DESC LIMIT ?",
        (user_id, limit)
    )
    for amount, tx_type, description, ts in cursor.fetchall():
        events.append({
            "kind": "other", "type": "token_" + (tx_type or ""), "title": "Токены",
            "detail": description or "", "amount": float(amount or 0), "unit": "токенов",
            "status": "success", "timestamp": ts or "",
        })

    conn.close()
    events.sort(key=lambda e: e["timestamp"], reverse=True)
    return events[:limit]


def get_user_history_summary(user_id):
    """Шапка истории: баланс, звёзды, токены и итоговые суммы пополнений/трат."""
    conn = _conn()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT username, COALESCE(balance,0), COALESCE(star_balance,0), COALESCE(token_balance,0), created_at "
        "FROM users WHERE user_id = ?", (user_id,)
    )
    row = cursor.fetchone()
    if not row:
        conn.close()
        return None
    username, balance, stars, tokens, created_at = row

    cursor.execute(
        "SELECT COALESCE(SUM(amount),0) FROM transactions WHERE user_id=? AND status='success' "
        "AND type IN ('deposit','manual_deposit','card_auto_deposit','admin_deposit')", (user_id,)
    )
    deposited = cursor.fetchone()[0]
    cursor.execute(
        "SELECT COALESCE(SUM(-amount),0) FROM transactions WHERE user_id=? AND status='success' "
        "AND type IN ('buy_stars','buy_premium')", (user_id,)
    )
    spent_stars = cursor.fetchone()[0]
    cursor.execute(
        "SELECT COALESCE(SUM(price),0) FROM game_orders WHERE user_id=? AND status != 'cancelled'", (user_id,)
    )
    spent_games = cursor.fetchone()[0]
    conn.close()
    return {
        "user_id": user_id, "username": username or "—", "balance": float(balance),
        "star_balance": int(stars), "token_balance": int(tokens), "created_at": created_at,
        "total_deposited": float(deposited or 0),
        "total_spent_stars": float(spent_stars or 0),
        "total_spent_games": float(spent_games or 0),
    }


def get_top_star_holders(limit=50):
    """Пользователи с накопленными звёздами (star_balance > 0), от большего к меньшему."""
    conn = _conn()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT user_id, username, star_balance FROM users WHERE COALESCE(star_balance,0) > 0 "
        "ORDER BY star_balance DESC, user_id LIMIT ?", (limit,)
    )
    rows = cursor.fetchall()
    cursor.execute("SELECT COUNT(*), COALESCE(SUM(star_balance),0) FROM users WHERE COALESCE(star_balance,0) > 0")
    holders, total = cursor.fetchone()
    conn.close()
    return rows, int(holders or 0), int(total or 0)


def get_stars_given_today():
    """Сколько звёзд роздано призами тайного бокса за сегодня.
    В БД число звёзд лежит только в тексте результата («25 Stars — Зачислены…»),
    поэтому достаём его оттуда — так работает и для старых записей."""
    import re
    today = datetime.date.today().isoformat()
    conn = _conn()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT result_text FROM mystery_box_openings WHERE prize_type = 'stars' AND status = 'completed' "
        "AND created_at LIKE ?", (f"{today}%",)
    )
    rows = [r[0] or "" for r in cursor.fetchall()]
    conn.close()

    total = 0
    for text in rows:
        m = re.match(r"\s*(\d+)\s*Stars", text)
        if m:
            total += int(m.group(1))
    return {"total": total, "mystery_box": total, "claims": len(rows)}


def get_top_token_holders(limit=50):
    """Рейтинг по токенам: у кого больше всего (token_balance > 0) и ниже по убыванию."""
    conn = _conn()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT user_id, username, token_balance FROM users WHERE COALESCE(token_balance,0) > 0 "
        "ORDER BY token_balance DESC, user_id LIMIT ?", (limit,)
    )
    rows = cursor.fetchall()
    cursor.execute("SELECT COUNT(*), COALESCE(SUM(token_balance),0) FROM users WHERE COALESCE(token_balance,0) > 0")
    holders, total = cursor.fetchone()
    today = datetime.date.today().isoformat()
    cursor.execute(
        "SELECT COALESCE(SUM(CASE WHEN amount > 0 THEN amount END),0), COALESCE(SUM(CASE WHEN amount < 0 THEN -amount END),0) "
        "FROM token_transactions WHERE timestamp LIKE ?", (f"{today}%",)
    )
    earned_today, spent_today = cursor.fetchone()
    conn.close()
    return rows, {
        "holders": int(holders or 0), "total": int(total or 0),
        "earned_today": int(earned_today or 0), "spent_today": int(spent_today or 0),
    }


# ==================== АДМИН: ЕДИНАЯ ЛЕНТА АКТИВНОСТИ ====================

_TX_ACTIVITY = {
    # type: (группа, подпись)
    "deposit": ("deposit", "Пополнение (шлюз)"),
    "manual_deposit": ("deposit", "Пополнение (банкомат)"),
    "card_auto_deposit": ("deposit", "Пополнение (перевод)"),
    "admin_deposit": ("admin", "Начислено админом"),
    "admin_remove": ("admin", "Списано админом"),
    "buy_stars": ("purchase", "Покупка звёзд"),
    "buy_premium": ("purchase", "Покупка Premium"),
    "star_withdrawal": ("stars", "Вывод звёзд"),
    "refund": ("other", "Возврат"),
    "referral_bonus": ("other", "Реферальный бонус"),
}


def _sign(amount):
    return "+" if amount > 0 else ("-" if amount < 0 else "")


def get_activity_feed(limit=60, offset=0, group=None):
    """Единая лента «Админ → Активность»: ВСЕ действия пользователей и админов.

    Источники: transactions (пополнения, покупки, ручные начисления/списания админом,
    возвраты…), game_orders (донаты в игры и Steam, включая бесплатные призы),
    заявки на пополнение (банкомат), призы тайного бокса,
    операции с токенами. Игровые 'game_order' из transactions пропускаются: их показывает
    game_orders (там видны игра, товар и статус).

    group: deposit | admin | purchase | game | stars | other | None (всё).
    Возвращает события новые сверху: id, user_id, username, group, type, title, detail,
    amount, sign, unit, status, timestamp.
    """
    SRC_LIMIT = 500
    conn = _conn()
    cursor = conn.cursor()
    ev = []

    cursor.execute(
        "SELECT t.id, t.user_id, u.username, t.amount, t.type, t.status, t.description, t.timestamp "
        "FROM transactions t LEFT JOIN users u ON u.user_id = t.user_id "
        "WHERE t.type != 'game_order' ORDER BY t.id DESC LIMIT ?", (SRC_LIMIT,)
    )
    for tid, uid, uname, amount, tx_type, status, desc, ts in cursor.fetchall():
        grp, title = _TX_ACTIVITY.get(tx_type, ("other", tx_type or "Операция"))
        amount = float(amount or 0)
        ev.append({
            "id": f"t{tid}", "user_id": uid, "username": uname or "—", "group": grp, "type": tx_type,
            "title": title, "detail": desc or "", "amount": amount, "sign": _sign(amount),
            "unit": "сум", "status": status or "", "timestamp": ts or "",
        })

    cursor.execute(
        "SELECT id, user_id, username, category, product_name, price, extra, status, created_at "
        "FROM game_orders ORDER BY id DESC LIMIT ?", (SRC_LIMIT,)
    )
    for oid, uid, uname, cat, pname, price, extra, status, created in cursor.fetchall():
        price = float(price or 0)
        game = GAME_CATEGORY_TITLES.get(cat, cat or "Игра")
        detail = f"Заявка №{oid}"
        if cat == "steam":
            try:
                x = json.loads(extra) if extra else {}
            except (TypeError, ValueError):
                x = {}
            if x.get("login"):
                detail += f" · логин: {x['login']}"
        if price == 0:
            detail += " · приз с карточки (бесплатно)"
        ev.append({
            "id": f"g{oid}", "user_id": uid, "username": uname or "—", "group": "game", "type": "game_order",
            "title": f"{game}: {pname}", "detail": detail, "amount": -price, "sign": _sign(-price),
            "unit": "сум", "status": status or "", "timestamp": created or "",
        })

    cursor.execute(
        "SELECT id, user_id, username, amount, status, created_at FROM manual_deposits "
        "WHERE status != 'approved' ORDER BY id DESC LIMIT ?", (SRC_LIMIT,)
    )
    for did, uid, uname, amount, status, created in cursor.fetchall():
        amount = float(amount or 0)
        ev.append({
            "id": f"d{did}", "user_id": uid, "username": uname or "—", "group": "deposit",
            "type": "manual_deposit_request", "title": "Заявка на пополнение (банкомат)",
            "detail": f"Заявка №{did} · скрин чека отправлен на проверку", "amount": amount, "sign": _sign(amount),
            "unit": "сум", "status": "pending" if status == "pending" else "rejected", "timestamp": created or "",
        })

    cursor.execute(
        "SELECT id, user_id, username, prize_label, result_text, price, status, created_at FROM mystery_box_openings "
        "ORDER BY id DESC LIMIT ?", (SRC_LIMIT,)
    )
    for mid, uid, uname, label, result, price, status, created in cursor.fetchall():
        try:
            price = float(price or 0)
        except (TypeError, ValueError):
            price = 0.0
        ev.append({
            "id": f"m{mid}", "user_id": uid, "username": uname or "—", "group": "stars", "type": "mystery_box",
            "title": "Тайный приз", "detail": result or label or "", "amount": -price, "sign": _sign(-price),
            "unit": "сум", "status": "pending" if status == "pending_admin" else ("rejected" if status == "rejected" else "success"), "timestamp": created or "",
        })

    cursor.execute(
        "SELECT tt.id, tt.user_id, u.username, tt.amount, tt.type, tt.description, tt.timestamp "
        "FROM token_transactions tt LEFT JOIN users u ON u.user_id = tt.user_id ORDER BY tt.id DESC LIMIT ?",
        (SRC_LIMIT,)
    )
    for tid, uid, uname, amount, tx_type, desc, ts in cursor.fetchall():
        amount = float(amount or 0)
        ev.append({
            "id": f"k{tid}", "user_id": uid, "username": uname or "—", "group": "other", "type": "token",
            "title": "Токены", "detail": desc or "", "amount": amount, "sign": _sign(amount),
            "unit": "токенов", "status": "success", "timestamp": ts or "",
        })
    conn.close()

    if group:
        ev = [e for e in ev if e["group"] == group]
    ev.sort(key=lambda e: e["timestamp"], reverse=True)
    return ev[offset:offset + limit]


# ==================== АДМИН: ЗВЁЗДЫ ПО ПУЛАМ КАРТОЧЕК ====================

def get_stars_pool_stats(top=20):
    """Звёзды, розданные призами тайного бокса.
    Число звёзд хранится только в тексте результата («25 Stars — …»), поэтому парсим его.
    Возвращает today/all (сумма и число выпадений) и топ получателей за всё время."""
    import re
    today = datetime.date.today().isoformat()
    conn = _conn()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT user_id, username, result_text, created_at FROM mystery_box_openings "
        "WHERE prize_type = 'stars' AND status = 'completed'"
    )
    rows = cursor.fetchall()
    conn.close()

    today_total = today_count = all_total = all_count = 0
    per_user = {}
    for uid, uname, text, day in rows:
        m = re.match(r"\s*(\d+)\s*Stars", text or "")
        if not m:
            continue
        n = int(m.group(1))
        all_total += n
        all_count += 1
        if (day or "").startswith(today):
            today_total += n
            today_count += 1
        u = per_user.setdefault(uid, {"user_id": uid, "username": uname or "—", "stars": 0, "count": 0})
        u["stars"] += n
        u["count"] += 1
    winners = sorted(per_user.values(), key=lambda x: (-x["stars"], x["user_id"]))[:top]
    return {
        "pool": "mystery",
        "today_total": today_total, "today_count": today_count,
        "all_total": all_total, "all_count": all_count, "winners": winners,
    }
