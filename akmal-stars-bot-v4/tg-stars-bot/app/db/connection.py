"""Подключение к SQLite."""

import sqlite3

from app.config import DB_NAME


def _conn():
    conn = sqlite3.connect(DB_NAME, timeout=30)  # ждём освободившуюся блокировку, а не падаем через 5 с
    conn.execute("PRAGMA journal_mode=WAL")
    return conn
