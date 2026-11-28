"""HTTP-эндпоинты: admin games."""

import json
from flask import Blueprint, jsonify, request

from app.db import get_active_game_orders
from app.services.game_orders import game_order_admin_cancel, game_order_admin_complete
from app.web.auth import require_admin
from app.web.responses import _json_reason


bp = Blueprint("admin_games", __name__)


@bp.route("/api/admin/game-orders/pending")
@require_admin
def api_admin_game_orders_pending():
    category = request.args.get("category")
    rows = get_active_game_orders(category)
    orders = []
    for r in rows:
        o_id, o_user_id, o_username, o_category, o_product_id, o_product_name, o_price, o_extra, o_status, o_created_at = r
        try:
            extra = json.loads(o_extra) if o_extra else {}
        except (TypeError, ValueError):
            extra = {}
        orders.append({
            "id": o_id, "user_id": o_user_id, "username": o_username or "—",
            "category": o_category, "product_id": o_product_id, "product_name": o_product_name,
            "price": o_price, "extra": extra, "status": o_status, "created_at": o_created_at,
        })
    return jsonify({"orders": orders})


@bp.route("/api/admin/game-orders/complete", methods=["POST"])
@require_admin
def api_admin_game_order_complete():
    data = request.get_json(force=True) or {}
    try:
        order_id = int(data.get("id"))
    except (TypeError, ValueError):
        return jsonify({"error": "invalid_input"}), 400
    ok, err = game_order_admin_complete(order_id, request.tg_user["id"])
    if not ok:
        return jsonify({"error": err}), 404 if err == "not_found" else 400
    return jsonify({"ok": True})


@bp.route("/api/admin/game-orders/cancel", methods=["POST"])
@require_admin
def api_admin_game_order_cancel():
    data = request.get_json(force=True) or {}
    try:
        order_id = int(data.get("id"))
    except (TypeError, ValueError):
        return jsonify({"error": "invalid_input"}), 400
    ok, err = game_order_admin_cancel(order_id, request.tg_user["id"], _json_reason(data))
    if not ok:
        return jsonify({"error": err}), 404 if err == "not_found" else 400
    return jsonify({"ok": True})
