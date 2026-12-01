"""Перенос данных из базы старого бота в текущую (слияние, а не замена).

- users: новых добавляем; у уже существующих балансы (сумы, звёзды, токены) СКЛАДЫВАЕМ, остальное не трогаем.
- история (transactions, token_transactions, депозиты, игровые заявки, отзывы, скидки) — дописывается с новыми id.
- NFT, ежедневные карточки, sessions, withdrawals и служебные ключи (fragment_token, ton_rate) не переносятся.
- Повторный импорт того же файла блокируется (метка import_done:<sha256> в settings).
"""

import datetime
import hashlib
import sqlite3

# таблица -> колонки, которые копируем (id не копируем — получат новые)
HISTORY_TABLES = {
    "transactions": ["user_id", "amount", "type", "status", "description", "timestamp"],
    "token_transactions": ["user_id", "amount", "type", "description", "ref", "timestamp"],
    "manual_deposits": ["user_id", "username", "amount", "photo", "status", "admin_id", "created_at", "decided_at"],
    "card_auto_deposits": ["user_id", "username", "requested_amount", "exact_amount", "card_id", "status", "sms_text",
                           "admin_id", "created_at", "expires_at", "confirmed_at"],
    "game_orders": ["user_id", "username", "category", "product_id", "product_name", "price", "extra", "status",
                    "admin_id", "created_at", "updated_at"],
    "reviews": ["user_id", "order_id", "product", "text", "created_at"],
    "user_discounts": ["user_id", "percent", "category", "used", "created_at", "product_id", "product_name", "expires_at"],
    "mystery_box_openings": ["user_id", "username", "prize_id", "prize_type", "prize_label", "result_text", "price",
                             "status", "created_at"],
    "payments": ["user_id", "amount", "payment_id", "status", "timestamp"],
}
# настройки цен: берём из старой базы, только если в текущей ещё не заданы
PRICE_SETTINGS = ("product_prices", "premium_prices", "star_price", "token_box_price")
SKIPPED_TABLES = ("nft_listings", "daily_card_claims", "daily_card_extra_purchases", "daily_card_prizes",
                  "sessions", "withdrawals")


def file_sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _cols(conn, schema, table):
    return [r[1] for r in conn.execute(f'PRAGMA {schema}.table_info("{table}")')]


def _tables(conn, schema):
    return {r[0] for r in conn.execute(f"SELECT name FROM {schema}.sqlite_master WHERE type='table'")}


def merge_database(dst_path, src_path, dry_run=False):
    """Сливает src (старый бот) в dst (текущая база). Возвращает отчёт dict. dry_run — всё откатить."""
    digest = file_sha256(src_path)
    marker = f"import_done:{digest[:16]}"

    check = sqlite3.connect(f"file:{src_path}?mode=ro", uri=True)
    try:
        if check.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise ValueError("source_corrupt")
        if "users" not in _tables(check, "main"):
            raise ValueError("source_has_no_users")
    finally:
        check.close()

    conn = sqlite3.connect(dst_path, timeout=60, isolation_level=None)
    report = {"sha256": digest, "dry_run": dry_run, "tables": {}, "skipped": []}
    try:
        conn.execute("ATTACH DATABASE ? AS old", (src_path,))  # src — временная копия загруженного файла
        conn.execute("BEGIN IMMEDIATE")
        if conn.execute("SELECT 1 FROM main.settings WHERE key = ?", (marker,)).fetchone():
            conn.execute("ROLLBACK")
            return {**report, "error": "already_imported"}

        old_tables = _tables(conn, "old")
        report["skipped"] = sorted(t for t in SKIPPED_TABLES if t in old_tables)

        # --- users ---
        ucols = _cols(conn, "old", "users")
        has = {c: c in ucols for c in ("star_balance", "token_balance", "language", "referrer_id", "created_at")}
        before = conn.execute("SELECT COUNT(*) FROM main.users").fetchone()[0]
        merged = conn.execute(
            "SELECT COUNT(*) FROM old.users o JOIN main.users m ON m.user_id = o.user_id").fetchone()[0]
        conn.execute(f"""
            UPDATE main.users SET
                balance = COALESCE(balance, 0) + COALESCE((SELECT o.balance FROM old.users o WHERE o.user_id = main.users.user_id), 0)
                {", star_balance = COALESCE(star_balance, 0) + COALESCE((SELECT o.star_balance FROM old.users o WHERE o.user_id = main.users.user_id), 0)" if has["star_balance"] else ""}
                {", token_balance = COALESCE(token_balance, 0) + COALESCE((SELECT o.token_balance FROM old.users o WHERE o.user_id = main.users.user_id), 0)" if has["token_balance"] else ""}
                {", referrer_id = COALESCE(referrer_id, (SELECT o.referrer_id FROM old.users o WHERE o.user_id = main.users.user_id))" if has["referrer_id"] else ""}
            WHERE user_id IN (SELECT user_id FROM old.users)
        """)
        new_cols = [c for c in _cols(conn, "main", "users") if c in ucols]
        cl = ", ".join(new_cols)
        conn.execute(f"INSERT INTO main.users ({cl}) SELECT {cl} FROM old.users "
                     f"WHERE user_id NOT IN (SELECT user_id FROM main.users)")
        after = conn.execute("SELECT COUNT(*) FROM main.users").fetchone()[0]
        report["tables"]["users"] = {"added": after - before, "balances_merged": merged}

        # --- история ---
        for table, wanted in HISTORY_TABLES.items():
            if table not in old_tables:
                continue
            src_cols = set(_cols(conn, "old", table))
            dst_cols = set(_cols(conn, "main", table))
            cols = [c for c in wanted if c in src_cols and c in dst_cols]
            cl = ", ".join(cols)
            verb = "INSERT OR IGNORE" if table == "token_transactions" else "INSERT"
            cur = conn.execute(f"{verb} INTO main.{table} ({cl}) SELECT {cl} FROM old.{table} ORDER BY rowid")
            report["tables"][table] = {"added": cur.rowcount}

        # --- призы тайного бокса: только если в текущей базе их ещё нет ---
        if "mystery_box_prizes" in old_tables and not conn.execute("SELECT 1 FROM main.mystery_box_prizes").fetchone():
            cur = conn.execute("INSERT INTO main.mystery_box_prizes (type, label, weight, payload, created_at) "
                               "SELECT type, label, weight, payload, created_at FROM old.mystery_box_prizes")
            report["tables"]["mystery_box_prizes"] = {"added": cur.rowcount}

        # --- настройки ---
        if "settings" in old_tables:
            added = []
            for key in PRICE_SETTINGS:
                cur = conn.execute("INSERT OR IGNORE INTO main.settings (key, value) "
                                   "SELECT key, value FROM old.settings WHERE key = ?", (key,))
                if cur.rowcount:
                    added.append(key)
            old_counter = conn.execute("SELECT value FROM old.settings WHERE key='order_counter'").fetchone()
            cur_counter = conn.execute("SELECT value FROM main.settings WHERE key='order_counter'").fetchone()
            if old_counter:
                value = max(int(old_counter[0] or 0), int((cur_counter or [0])[0] or 0))
                conn.execute("INSERT OR REPLACE INTO main.settings (key, value) VALUES ('order_counter', ?)", (str(value),))
                added.append(f"order_counter={value}")
            report["tables"]["settings"] = {"added": added}

        conn.execute("INSERT INTO main.settings (key, value) VALUES (?, ?)",
                     (marker, datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
        totals = conn.execute("SELECT COUNT(*), ROUND(COALESCE(SUM(balance),0)), COALESCE(SUM(star_balance),0), "
                              "COALESCE(SUM(token_balance),0) FROM main.users").fetchone()
        report["after"] = dict(zip(("users", "balance_sum", "star_sum", "token_sum"), totals))
        conn.execute("ROLLBACK" if dry_run else "COMMIT")
        return report
    except Exception:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    finally:
        try:
            conn.execute("DETACH DATABASE old")
        except Exception:
            pass
        conn.close()


def backup_database(db_path, dest_path):
    """Консистентная копия работающей базы (sqlite backup API, с учётом WAL)."""
    src = sqlite3.connect(db_path, timeout=60)
    dst = sqlite3.connect(dest_path)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
