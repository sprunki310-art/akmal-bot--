"""Общие helpers для JSON-ответов админских решений."""

from flask import jsonify


def _admin_decision_response(result):
    ok, err = result
    if ok:
        return jsonify({"ok": True})
    return jsonify({"error": err}), 404 if err == "not_found" else 400


def _json_id(data, key="id"):
    try:
        return int((data or {}).get(key))
    except (TypeError, ValueError):
        return None


def _json_reason(data, limit=200):
    """Причина отклонения из запроса админа (необязательная), показывается пользователю."""
    return str((data or {}).get("reason") or "").strip()[:limit]
