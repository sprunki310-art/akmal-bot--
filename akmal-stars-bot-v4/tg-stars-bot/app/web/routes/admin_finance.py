"""HTTP-эндпоинты: admin finance."""

import io
import os
from flask import Blueprint, jsonify, request, send_file

from app.db import (
    add_transaction,
    cancel_card_deposit,
    confirm_card_deposit,
    expire_stale_card_deposits,
    get_card_deposit,
    get_pending_card_deposits,
    get_pending_manual_deposits,
    update_balance,
)
from app.integrations import notify as tg_notify
from app.services.deposits import deposit_admin_approve, deposit_admin_reject
from app.web.auth import require_admin
from app.web.responses import _admin_decision_response, _json_id, _json_reason


bp = Blueprint("admin_finance", __name__)


@bp.route("/api/admin/deposits/pending")
@require_admin
def api_admin_deposits_pending():
    rows = get_pending_manual_deposits()
    return jsonify({
        "deposits": [
            {
                "id": r[0], "user_id": r[1], "username": r[2] or "—", "amount": r[3],
                "photo": r[4], "created_at": r[5],
            }
            for r in rows
        ]
    })


@bp.route("/api/admin/deposits/approve", methods=["POST"])
@require_admin
def api_admin_deposit_approve():
    deposit_id = _json_id(request.get_json(force=True))
    if deposit_id is None:
        return jsonify({"error": "invalid_input"}), 400
    return _admin_decision_response(deposit_admin_approve(deposit_id, request.tg_user["id"]))


@bp.route("/api/admin/deposits/reject", methods=["POST"])
@require_admin
def api_admin_deposit_reject():
    data = request.get_json(force=True, silent=True) or {}
    deposit_id = _json_id(data)
    if deposit_id is None:
        return jsonify({"error": "invalid_input"}), 400
    return _admin_decision_response(deposit_admin_reject(deposit_id, request.tg_user["id"], _json_reason(data)))


@bp.route("/api/admin/card-deposits/pending")
@require_admin
def api_admin_card_deposits_pending():
    expire_stale_card_deposits()
    rows = get_pending_card_deposits()
    return jsonify({
        "deposits": [
            {
                "id": r[0], "user_id": r[1], "username": r[2] or "—",
                "requested_amount": r[3], "exact_amount": r[4],
                "card_label": "Карта",
                "created_at": r[6], "expires_at": r[7],
            }
            for r in rows
        ]
    })


@bp.route("/api/admin/card-deposits/confirm", methods=["POST"])
@require_admin
def api_admin_card_deposit_confirm():
    admin_id = request.tg_user["id"]
    data = request.get_json(force=True) or {}
    try:
        deposit_id = int(data.get("id"))
    except (TypeError, ValueError):
        return jsonify({"error": "invalid_input"}), 400

    dep = get_card_deposit(deposit_id)
    if not dep:
        return jsonify({"error": "not_found"}), 404
    if dep[6] != "pending":
        return jsonify({"error": "already_decided"}), 400

    _, target_id, username, requested_amount, exact_amount, card_id, _, _ = dep
    if not confirm_card_deposit(deposit_id, sms_text="(подтверждено администратором вручную)", admin_id=admin_id):
        return jsonify({"error": "already_decided"}), 400  # уже подтверждено SMS-вебхуком или другим админом
    update_balance(target_id, exact_amount)
    add_transaction(target_id, exact_amount, "card_auto_deposit", "success", f"Автопополнение картой, подтверждено вручную админом {admin_id}")

    tg_notify.send_message(target_id, f"✅ *Ваш баланс пополнен!*\n\nПолучили перевод: *{exact_amount:,.0f} сум*")
    return jsonify({"ok": True})


@bp.route("/api/admin/card-deposits/cancel", methods=["POST"])
@require_admin
def api_admin_card_deposit_cancel():
    admin_id = request.tg_user["id"]
    data = request.get_json(force=True) or {}
    try:
        deposit_id = int(data.get("id"))
    except (TypeError, ValueError):
        return jsonify({"error": "invalid_input"}), 400

    dep = get_card_deposit(deposit_id)
    if not dep:
        return jsonify({"error": "not_found"}), 404
    if dep[6] != "pending":
        return jsonify({"error": "already_decided"}), 400

    if not cancel_card_deposit(deposit_id, admin_id=admin_id):
        return jsonify({"error": "already_decided"}), 400  # успели подтвердить по SMS
    reason = _json_reason(data)
    tg_notify.send_message(
        dep[1],
        f"❌ *Ваша заявка на пополнение №{deposit_id} отменена.*" + (f"\n\nПричина: {reason}" if reason else "")
        + "\n\nЕсли вы уже оплатили, свяжитесь с администратором."
    )
    return jsonify({"ok": True})


@bp.route("/api/admin/export")
@require_admin
def api_admin_export():
    from app.services.excel_export import export_database_to_excel
    filename = export_database_to_excel()
    if not filename or not os.path.exists(filename):
        return jsonify({"error": "export_failed"}), 500
    # Отдаём из памяти и сразу удаляем файл: раньше каждая выгрузка навсегда оставалась в temp_exports/
    with open(filename, "rb") as fh:
        payload = io.BytesIO(fh.read())
    os.remove(filename)
    return send_file(payload, as_attachment=True, download_name=os.path.basename(filename))
