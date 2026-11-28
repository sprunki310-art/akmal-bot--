"""HTTP-эндпоинты: reviews."""

from flask import Blueprint, jsonify, request

from app.config import REVIEW_CHANNEL
from app.db import add_review
from app.integrations import notify as tg_notify
from app.utils.images import b64_to_bytes
from app.web.auth import require_user


bp = Blueprint("reviews", __name__)


# ==================== ОТЗЫВЫ ====================

@bp.route("/api/review", methods=["POST"])
@require_user
def api_review():
    tg_user = request.tg_user
    user_id = tg_user["id"]
    data = request.get_json(force=True) or {}

    order_id = data.get("order_id", "?")
    product = (data.get("product") or "—")[:200]
    text = (data.get("text") or "").strip()[:1000]
    photo_b64 = data.get("photo")

    if not text:
        return jsonify({"error": "empty_text"}), 400

    add_review(user_id, order_id, product, text)

    buyer_username = tg_user.get("username") or f"id{user_id}"
    first_name = tg_user.get("first_name") or buyer_username
    caption = (
        f"⭐ *Отзыв от {first_name}:*\n_{text}_\n\n"
        f"━━━━━━━━━━━━━━━\n"
        f"📋 *Заказ №{order_id}*\n\n"
        f"👤 Покупатель: {first_name}\n"
        f"🛍️ Покупка: *{product}*"
    )

    photo_bytes = b64_to_bytes(photo_b64)
    if photo_bytes:
        tg_notify.send_photo_bytes(REVIEW_CHANNEL, photo_bytes, caption=caption)
    else:
        tg_notify.send_message(REVIEW_CHANNEL, caption)

    return jsonify({"ok": True})
