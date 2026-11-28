"""HTTP-эндпоинты: broadcast."""

import threading
from flask import Blueprint, jsonify, request

from app.db import get_all_user_ids
from app.services.broadcast import _broadcast_lock, _broadcast_state, _broadcast_worker
from app.web.auth import require_admin


bp = Blueprint("broadcast", __name__)


@bp.route("/api/admin/broadcast", methods=["POST"])
@require_admin
def api_admin_broadcast():
    with _broadcast_lock:
        if _broadcast_state["running"]:
            return jsonify({"error": "already_running"}), 400

    data = request.get_json(force=True) or {}
    text = (data.get("text") or "").strip()
    if not text:
        return jsonify({"error": "empty_text"}), 400
    if len(text) > 4000:
        return jsonify({"error": "text_too_long"}), 400

    user_ids = get_all_user_ids()
    if not user_ids:
        return jsonify({"error": "no_users"}), 400

    with _broadcast_lock:
        _broadcast_state.update({"running": True, "total": len(user_ids), "sent": 0, "failed": 0})

    threading.Thread(target=_broadcast_worker, args=(text, user_ids), daemon=True).start()
    return jsonify({"ok": True, "recipients": len(user_ids)})


@bp.route("/api/admin/broadcast/status")
@require_admin
def api_admin_broadcast_status():
    with _broadcast_lock:
        return jsonify(dict(_broadcast_state))
