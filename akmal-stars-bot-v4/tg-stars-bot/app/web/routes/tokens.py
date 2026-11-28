"""HTTP-эндпоинты: tokens."""

import json
import random
import time
from flask import Blueprint, jsonify, request

from app.config import logger
from app.db.admins import ADMIN_IDS
from app.db import (
    add_mystery_opening,
    add_mystery_prize,
    add_tokens,
    delete_mystery_prize,
    get_mystery_prizes,
    get_pending_mystery_openings,
    get_token_balance,
    get_token_history,
    get_token_settings,
    set_setting,
    spend_tokens,
    update_mystery_prize,
)
from app.integrations import notify as tg_notify
from app.services.mystery import (
    _mystery_prize_is_available,
    deliver_prize,
    mystery_admin_decide,
    MYSTERY_MANUAL_TYPES,
    MYSTERY_PRIZE_TYPES,
)
from app.utils.validation import finite_float
from app.web.auth import ensure_user, require_admin, require_user
from app.web.responses import _admin_decision_response, _json_id, _json_reason


bp = Blueprint("tokens", __name__)


@bp.route("/api/tokens")
@require_user
def api_tokens():
    user_id = request.tg_user["id"]
    ensure_user(request.tg_user)
    st = get_token_settings()
    history = [
        {"amount": a, "type": t, "description": d, "timestamp": ts}
        for a, t, d, ts in get_token_history(user_id, 30)
    ]
    return jsonify({
        "balance": get_token_balance(user_id),
        "cashback_percent": st["cashback_percent"],
        "box_price": st["box_price"],
        "box_available": bool(get_mystery_prizes(only_active=True)),
        "history": history,
    })


@bp.route("/api/tokens/box/open", methods=["POST"])
@require_user
def api_tokens_box_open():
    tg_user = request.tg_user
    user_id = tg_user["id"]
    username = tg_user.get("username") or f"id{user_id}"
    ensure_user(tg_user)

    # Пул призов, которые реально можно выдать
    pool = []
    for pid, ptype, plabel, pweight, praw in get_mystery_prizes(only_active=True):
        try:
            payload = json.loads(praw) if praw else {}
        except (TypeError, ValueError, json.JSONDecodeError):
            payload = {}
        if ptype in MYSTERY_PRIZE_TYPES and _mystery_prize_is_available(ptype, payload):
            pool.append((pid, ptype, plabel, float(pweight), payload))
    if not pool:
        return jsonify({"error": "no_prizes"}), 400

    price = get_token_settings()["box_price"]
    if not spend_tokens(user_id, price, "box", "Тайный приз"):
        return jsonify({"error": "not_enough_tokens", "price": price, "token_balance": get_token_balance(user_id)}), 400

    try:
        prize_id, prize_type, prize_label, _w, payload = random.choices(pool, weights=[p[3] for p in pool], k=1)[0]

        if prize_type in MYSTERY_MANUAL_TYPES:
            category_label = "Telegram Premium"
            result_text = "Администратор скоро свяжется с вами для передачи приза."
            extra = {"icon": "premium"}
            display_title = prize_label
            opening_id = add_mystery_opening(
                user_id, username, prize_id, prize_type, prize_label,
                f"{prize_label} — заявка передана администратору", price, status="pending_admin"
            )
            tg_notify.notify_admins(
                ADMIN_IDS,
                f"🎁 *Тайный приз: {prize_label}*\n\n"
                f"👤 Победитель: @{username}\n🆔 ID: `{user_id}`\n\n"
                f"Заявка №{opening_id}\n"
                f"Свяжитесь с победителем, выдайте приз и подтвердите в «Админ → Токены»."
            )
        else:
            display_title, result_text, category_label, extra = deliver_prize(
                user_id, username, prize_type, prize_label, payload
            )
            add_mystery_opening(
                user_id, username, prize_id, prize_type, prize_label,
                f"{display_title} — {result_text}", price, status="completed"
            )
    except Exception as e:
        logger.exception(f"Ошибка выдачи тайного приза user={user_id}: {e}")
        add_tokens(user_id, price, "box_refund", "Возврат: ошибка выдачи тайного приза",
                   ref=f"box_refund:{user_id}:{time.time_ns()}")
        return jsonify({"error": "open_failed", "token_balance": get_token_balance(user_id)}), 500

    return jsonify({
        "ok": True,
        "prize_type": prize_type,
        "prize_label": display_title,
        "category_label": category_label,
        "result_text": result_text,
        "extra": extra,
        "token_balance": get_token_balance(user_id),
    })


@bp.route("/api/admin/tokens/settings", methods=["GET", "POST"])
@require_admin
def api_admin_tokens_settings():
    if request.method == "POST":
        data = request.get_json(force=True) or {}
        try:
            if "cashback_percent" in data:
                pct = finite_float(data["cashback_percent"])
                if not 0 <= pct <= 50:
                    return jsonify({"error": "invalid_input"}), 400
                set_setting("token_cashback_percent", pct)
            if "box_price" in data:
                price = int(data["box_price"])
                if price < 1:
                    return jsonify({"error": "invalid_input"}), 400
                set_setting("token_box_price", price)
        except (TypeError, ValueError):
            return jsonify({"error": "invalid_input"}), 400
    return jsonify(get_token_settings())


# ---------- тайный приз: админка ----------

@bp.route("/api/admin/mystery/prizes")
@require_admin
def api_admin_mystery_prizes():
    rows = get_mystery_prizes()
    prizes = [{"id": r[0], "type": r[1], "label": r[2], "weight": r[3], "payload": json.loads(r[4]) if r[4] else {}} for r in rows]
    return jsonify({"prizes": prizes, "box_price": get_token_settings()["box_price"]})


@bp.route("/api/admin/mystery/prizes/save", methods=["POST"])
@require_admin
def api_admin_mystery_prize_save():
    data = request.get_json(force=True) or {}
    prize_type = data.get("type")
    label = (data.get("label") or "").strip()[:100]
    try:
        weight = finite_float(data.get("weight", 0))
    except (TypeError, ValueError):
        weight = 0
    if prize_type not in MYSTERY_PRIZE_TYPES or not label or weight < 0:
        return jsonify({"error": "invalid_input"}), 400
    payload_json = json.dumps(data.get("payload") or {}, ensure_ascii=False)
    prize_id = data.get("id")
    if prize_id:
        update_mystery_prize(int(prize_id), label, weight, payload_json)
        return jsonify({"ok": True, "id": int(prize_id)})
    return jsonify({"ok": True, "id": add_mystery_prize(prize_type, label, weight, payload_json)})


@bp.route("/api/admin/mystery/prizes/delete", methods=["POST"])
@require_admin
def api_admin_mystery_prize_delete():
    data = request.get_json(force=True) or {}
    try:
        prize_id = int(data.get("id"))
    except (TypeError, ValueError):
        return jsonify({"error": "invalid_id"}), 400
    delete_mystery_prize(prize_id)
    return jsonify({"ok": True})


@bp.route("/api/admin/mystery/pending")
@require_admin
def api_admin_mystery_pending():
    rows = get_pending_mystery_openings()
    return jsonify({"items": [
        {"id": r[0], "user_id": r[1], "username": r[2], "type": r[3], "label": r[4], "created_at": r[7]}
        for r in rows
    ]})


@bp.route("/api/admin/mystery/confirm", methods=["POST"])
@require_admin
def api_admin_mystery_confirm():
    opening_id = _json_id(request.get_json(force=True, silent=True))
    if opening_id is None:
        return jsonify({"error": "invalid_input"}), 400
    return _admin_decision_response(mystery_admin_decide(opening_id, request.tg_user["id"], "confirm"))


@bp.route("/api/admin/mystery/reject", methods=["POST"])
@require_admin
def api_admin_mystery_reject():
    """Отклонить приз, который нужно выдавать вручную: токены возвращаются, пользователь видит причину."""
    data = request.get_json(force=True, silent=True) or {}
    opening_id = _json_id(data)
    if opening_id is None:
        return jsonify({"error": "invalid_input"}), 400
    return _admin_decision_response(mystery_admin_decide(opening_id, request.tg_user["id"], "reject", _json_reason(data)))
