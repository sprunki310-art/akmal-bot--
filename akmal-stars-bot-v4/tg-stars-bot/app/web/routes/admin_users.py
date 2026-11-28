"""HTTP-эндпоинты: admin users."""

from flask import Blueprint, jsonify, request

from app.config import logger
from app.db.admins import ADMIN_IDS, add_admin, is_owner, list_admins, remove_admin
from app.db import (
    add_transaction,
    get_activity_feed,
    get_admin_stats,
    get_banned_ips,
    get_banned_users,
    get_recent_security_events,
    get_stars_given_today,
    get_stars_pool_stats,
    get_top_star_holders,
    get_top_token_holders,
    get_user,
    get_user_history,
    get_user_history_summary,
    get_user_ips,
    get_users_by_ip,
    get_user_language,
    list_users_filtered,
    update_balance,
)
from app.integrations import notify as tg_notify
from app.services.alerts import SECURITY_TITLES
from app.services.moderation import (
    admin_ban, admin_ban_ip, admin_ban_user_ips, admin_unban, admin_unban_ip, resolve_user_id,
)
from app.utils.formatting import md_escape
from app.utils.validation import finite_float
from app.web.auth import require_admin, require_owner
from app.web.security import _client_ip


bp = Blueprint("admin_users", __name__)


def _hours(data):
    """Срок бана в часах из запроса; пусто / 0 — навсегда."""
    try:
        hours = float(data.get("hours") or 0)
    except (TypeError, ValueError):
        return None
    return hours if 0 < hours <= 24 * 365 else None


def _target_user(data):
    """Кого банить/разбанивать: ID, @username или любое из полей user_id / username / target."""
    return resolve_user_id(data.get("user_id") or data.get("username") or data.get("target"))


@bp.route("/api/admin/ban", methods=["POST"])
@require_admin
def api_admin_ban():
    """Бан пользователя по ID или @username. Необязательно: hours (срок), ban_ips (заодно забанить все его IP)."""
    data = request.get_json(force=True, silent=True) or {}
    if not (data.get("user_id") or data.get("username") or data.get("target")):
        return jsonify({"error": "invalid_input"}), 400
    target_id = _target_user(data)
    if not target_id:
        return jsonify({"error": "user_not_found"}), 404
    admin_id = request.tg_user["id"]
    reason = str(data.get("reason") or "").strip()[:200]
    hours = _hours(data)
    ok, err = admin_ban(target_id, admin_id, reason, hours)
    if not ok:
        return jsonify({"error": err}), 400
    banned_ips = admin_ban_user_ips(target_id, admin_id, reason, hours) if data.get("ban_ips") else []
    return jsonify({"ok": True, "user_id": target_id, "banned_ips": banned_ips})


@bp.route("/api/admin/unban", methods=["POST"])
@require_admin
def api_admin_unban():
    data = request.get_json(force=True, silent=True) or {}
    target_id = _target_user(data)
    if not target_id:
        return jsonify({"error": "user_not_found"}), 404
    ok, err = admin_unban(target_id, request.tg_user["id"])
    if not ok:
        return jsonify({"error": err}), 400
    return jsonify({"ok": True, "user_id": target_id})


@bp.route("/api/admin/ban-ip", methods=["POST"])
@require_admin
def api_admin_ban_ip():
    """Бан IP-адреса или подсети (1.2.3.4 или 1.2.3.0/24). Необязательно: reason, hours."""
    data = request.get_json(force=True, silent=True) or {}
    ok, res = admin_ban_ip(str(data.get("ip") or ""), request.tg_user["id"], str(data.get("reason") or "").strip()[:200],
                           _hours(data), own_ip=_client_ip())
    if not ok:
        return jsonify({"error": res}), 400
    return jsonify({"ok": True, "ip": res})


@bp.route("/api/admin/unban-ip", methods=["POST"])
@require_admin
def api_admin_unban_ip():
    data = request.get_json(force=True, silent=True) or {}
    ok, err = admin_unban_ip(str(data.get("ip") or ""), request.tg_user["id"])
    if not ok:
        return jsonify({"error": err}), 400
    return jsonify({"ok": True})


@bp.route("/api/admin/bans")
@require_admin
def api_admin_bans():
    bans = [{"user_id": r[0], "username": r[1] or "", "reason": r[2] or "", "banned_by": r[3], "banned_at": r[4],
             "expires_at": r[5]} for r in get_banned_users()]
    ip_bans = [{"ip": r[0], "reason": r[1] or "", "banned_by": r[2], "banned_at": r[3], "expires_at": r[4]}
               for r in get_banned_ips()]
    events = [{"id": r[0], "user_id": r[1], "username": r[2] or "", "kind": r[3], "details": r[4] or "",
               "ip": r[5] or "", "created_at": r[6]} for r in get_recent_security_events(40)
              if r[3] not in ("banned", "unbanned", "ip_banned", "ip_unbanned")]
    return jsonify({"bans": bans, "ip_bans": ip_bans, "events": events, "titles": SECURITY_TITLES})


@bp.route("/api/admin/users/<int:user_id>/ips")
@require_admin
def api_admin_user_ips(user_id):
    """С каких IP заходил пользователь и какие ещё аккаунты заходили с тех же адресов (мультиаккаунты)."""
    ips = []
    for ip, first_seen, last_seen, hits in get_user_ips(user_id):
        others = get_users_by_ip(ip, exclude_user_id=user_id)
        ips.append({"ip": ip, "first_seen": first_seen, "last_seen": last_seen, "hits": hits,
                    "others": [{"user_id": o[0], "username": o[1], "last_seen": o[2]} for o in others]})
    return jsonify({"ips": ips})


# ==================== АДМИН-ПАНЕЛЬ ====================

@bp.route("/api/admin/stats")
@require_admin
def api_admin_stats():
    # «Баланс всех» не включает админов (владелец и разработчик): их баланс служебный
    return jsonify(get_admin_stats(exclude_user_ids=ADMIN_IDS))


@bp.route("/api/admin/activity")
@require_admin
def api_admin_activity():
    """Единая лента: ВСЕ действия пользователей и админов (пополнения, ручные начисления/списания,
    покупки, игры и Steam, токены). ?group=deposit|admin|purchase|game|stars|other."""
    group = request.args.get("group", "").strip() or None
    if group not in (None, "deposit", "admin", "purchase", "game", "stars", "other"):
        group = None
    try:
        limit = max(1, min(int(request.args.get("limit", 60)), 200))
        offset = max(int(request.args.get("offset", 0)), 0)
    except (TypeError, ValueError):
        limit, offset = 60, 0
    return jsonify({"events": get_activity_feed(limit=limit, offset=offset, group=group)})


@bp.route("/api/admin/users")
@require_admin
def api_admin_users():
    """Список пользователей. ?filter=all|high|low (высокий/низкий баланс — только те, у кого баланс > 0),
    ?q= поиск по ID/username (работает вместе с фильтром), ?limit=&offset= для «Показать ещё»."""
    q = request.args.get("q", "").strip()
    mode = request.args.get("filter", "all").strip()
    if mode not in ("all", "high", "low"):
        mode = "all"
    try:
        limit = max(1, min(int(request.args.get("limit", 30)), 100))
        offset = max(0, int(request.args.get("offset", 0)))
    except (TypeError, ValueError):
        limit, offset = 30, 0
    rows, total = list_users_filtered(mode, q, limit=limit, offset=offset)
    banned_ids = {b[0] for b in get_banned_users(100000)}
    return jsonify({
        "users": [
            {"user_id": r[0], "username": r[1] or "—", "balance": r[2], "referrer_id": r[3], "created_at": r[4],
             "banned": r[0] in banned_ids}
            for r in rows
        ],
        "total": total, "filter": mode, "offset": offset, "limit": limit,
    })


@bp.route("/api/admin/users/<int:user_id>/history")
@require_admin
def api_admin_user_history(user_id):
    """История одного пользователя: пополнения, траты, игровые донаты, токены."""
    summary = get_user_history_summary(user_id)
    if not summary:
        return jsonify({"error": "not_found"}), 404
    return jsonify({"summary": summary, "events": get_user_history(user_id, limit=200)})


@bp.route("/api/admin/stars/monitor")
@require_admin
def api_admin_stars_monitor():
    """Сколько звёзд роздано призами за сегодня + у кого сколько накоплено (без нулевых)."""
    rows, holders, total = get_top_star_holders(limit=50)
    return jsonify({
        "pool": get_stars_pool_stats(),
        "given_today": get_stars_given_today(),
        "holders": [{"user_id": r[0], "username": r[1] or "—", "stars": r[2]} for r in rows],
        "holders_count": holders, "stars_total": total,
    })


@bp.route("/api/admin/tokens/monitor")
@require_admin
def api_admin_tokens_monitor():
    """Рейтинг пользователей по токенам (без нулевых) + общие цифры."""
    rows, overview = get_top_token_holders(limit=50)
    return jsonify({
        "holders": [{"user_id": r[0], "username": r[1] or "—", "tokens": r[2]} for r in rows],
        "overview": overview,
    })


@bp.route("/api/admin/balance/add", methods=["POST"])
@require_admin
def api_admin_balance_add():
    admin_id = request.tg_user["id"]
    data = request.get_json(force=True) or {}
    try:
        target_id = int(data.get("user_id"))
        amount = finite_float(data.get("amount"))
    except (TypeError, ValueError):
        return jsonify({"error": "invalid_input"}), 400
    if amount <= 0:
        return jsonify({"error": "invalid_amount"}), 400

    target = get_user(target_id)
    if not target:
        return jsonify({"error": "user_not_found"}), 404

    update_balance(target_id, amount)
    add_transaction(target_id, amount, "admin_deposit", "success", f"Ручное пополнение администратором {admin_id}")
    new_balance = get_user(target_id)[2]

    tg_notify.send_message(
        target_id,
        f"💰 *Ваш баланс пополнен!*\n\nНачислено: *+{amount:,.0f} сум*\nТекущий баланс: *{new_balance:,.0f} сум*"
    )
    return jsonify({"ok": True, "balance": new_balance})


@bp.route("/api/admin/balance/remove", methods=["POST"])
@require_admin
def api_admin_balance_remove():
    admin_id = request.tg_user["id"]
    data = request.get_json(force=True) or {}
    try:
        target_id = int(data.get("user_id"))
        amount = finite_float(data.get("amount"))
    except (TypeError, ValueError):
        return jsonify({"error": "invalid_input"}), 400
    if amount <= 0:
        return jsonify({"error": "invalid_amount"}), 400

    target = get_user(target_id)
    if not target:
        return jsonify({"error": "user_not_found"}), 404

    current_balance = target[2]
    if current_balance < amount:
        return jsonify({"error": "insufficient_balance", "balance": current_balance}), 400

    update_balance(target_id, -amount)
    add_transaction(target_id, amount, "admin_remove", "completed", f"Удалено админом {admin_id}: {amount} сумов")
    new_balance = get_user(target_id)[2]

    lang = get_user_language(target_id)
    if lang == "uz":
        msg = f"⚠️ Balansdan {amount:,.0f} so'm olib tashlandi\n📊 Yangi balans: {new_balance:,.0f} so'm"
    else:
        msg = f"⚠️ С вашего баланса списано {amount:,.0f} сумов\n📊 Новый баланс: {new_balance:,.0f} сумов"
    tg_notify.send_message(target_id, msg)

    return jsonify({"ok": True, "balance": new_balance})


# ==================== АДМИНЫ (назначение ролей) ====================

@bp.route("/api/admin/admins")
@require_admin
def api_admin_admins():
    """Список админов. can_manage — может ли текущий админ назначать/снимать (только владельцы)."""
    return jsonify({
        "can_manage": is_owner(request.tg_user["id"]),
        "admins": [
            {"user_id": uid, "username": uname, "added_by": by, "added_at": at, "is_owner": owner}
            for uid, uname, by, at, owner in list_admins()
        ],
    })


@bp.route("/api/admin/admins/add", methods=["POST"])
@require_owner
def api_admin_admins_add():
    """Назначить админа по Telegram ID или @username (по username — только если человек уже заходил в бота)."""
    data = request.get_json(force=True, silent=True) or {}
    target = str(data.get("target") or data.get("user_id") or data.get("username") or "").strip()
    if not target:
        return jsonify({"error": "invalid_input"}), 400
    target_id = resolve_user_id(target)
    if not target_id:
        return jsonify({"error": "user_not_found"}), 404
    if target_id in ADMIN_IDS:
        return jsonify({"error": "already_admin"}), 400
    row = get_user(target_id)
    username = row[1] if row else (target.lstrip("@") if not target.isdigit() else None)
    me = request.tg_user
    if not add_admin(target_id, username, me["id"]):
        return jsonify({"error": "already_admin"}), 400
    logger.warning(f"Назначен админ {target_id} (@{username}) владельцем {me['id']}")
    tg_notify.send_message(target_id, "👑 Вам выданы права администратора Akmal's Stars.\n"
                                      "Откройте магазин — появится раздел «Админ».", parse_mode=None)
    others = [o for o in ADMIN_IDS if is_owner(o) and o != me["id"]]
    tg_notify.notify_admins(others, f"👑 @{md_escape(me.get('username') or me['id'])} назначил админа "
                                    f"@{md_escape(username or '—')} · 🆔 `{target_id}`")
    return jsonify({"ok": True, "user_id": target_id, "username": username})


@bp.route("/api/admin/admins/remove", methods=["POST"])
@require_owner
def api_admin_admins_remove():
    data = request.get_json(force=True, silent=True) or {}
    target_id = resolve_user_id(str(data.get("user_id") or data.get("target") or ""))
    if not target_id:
        return jsonify({"error": "user_not_found"}), 404
    if is_owner(target_id):
        return jsonify({"error": "cannot_remove_owner"}), 400
    if not remove_admin(target_id):
        return jsonify({"error": "not_admin"}), 404
    me = request.tg_user
    logger.warning(f"Снят админ {target_id} владельцем {me['id']}")
    tg_notify.send_message(target_id, "ℹ️ Ваши права администратора Akmal's Stars отозваны.", parse_mode=None)
    return jsonify({"ok": True, "user_id": target_id})
