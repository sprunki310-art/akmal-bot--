"""ВРЕМЕННЫЙ эндпоинт: перенос базы старого бота в текущую. Удалить после переноса.

Включается только переменной окружения IMPORT_SECRET (длинная случайная строка). Без неё — 404.
    curl -X POST "$URL/api/admin/import-db?dry=1" -H "X-Import-Secret: $SECRET" --data-binary @database.db
dry=1 — посчитать и откатить; без dry — перед слиянием делается копия текущей базы рядом с ней.
"""

import datetime
import hmac
import os
import tempfile

from flask import Blueprint, jsonify, request

from app.config import DB_NAME, logger
from app.db.importer import backup_database, merge_database
from app.web.security import security_alert

bp = Blueprint("admin_import", __name__)


@bp.route("/api/admin/import-db", methods=["POST"])
def api_admin_import_db():
    secret = os.getenv("IMPORT_SECRET", "")
    if len(secret) < 24:
        return jsonify({"error": "not_found"}), 404
    given = request.headers.get("X-Import-Secret", "")
    if not hmac.compare_digest(given.encode("utf-8"), secret.encode("utf-8")):
        security_alert("bad_webhook_secret", details="POST /api/admin/import-db с неверным секретом", ban_button=False)
        return jsonify({"error": "forbidden"}), 403

    data = request.get_data(cache=False)
    if not data.startswith(b"SQLite format 3\x00"):
        return jsonify({"error": "not_sqlite"}), 400
    dry = request.args.get("dry") == "1"

    fd, src = tempfile.mkstemp(suffix=".db")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        backup = None
        if not dry:
            backup = f"{DB_NAME}.before-import-{datetime.datetime.now():%Y%m%d-%H%M%S}.bak"
            backup_database(DB_NAME, backup)
        try:
            report = merge_database(DB_NAME, src, dry_run=dry)
        except ValueError as e:
            return jsonify({"error": str(e)}), 400
        report["backup"] = backup
        logger.warning(f"Импорт базы: dry={dry} report={report}")
        return jsonify(report), (409 if report.get("error") else 200)
    finally:
        try:
            os.remove(src)
        except OSError:
            pass
