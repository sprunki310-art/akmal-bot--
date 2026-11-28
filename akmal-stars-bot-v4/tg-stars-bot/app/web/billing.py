"""Атомарное списание баланса с защитой от гонок (используется эндпоинтами покупок)."""

from flask import jsonify, request

from app.db import get_user, try_deduct_balance
from app.utils.formatting import fmt_amount
from app.web.security import security_alert


def _charge_or_fail(user_id, cost, tg_user=None):
    """Атомарно списывает cost с баланса. Возвращает None, если списано, иначе готовый ответ-ошибку.
    Предыдущая проверка «balance < cost» + отдельное списание позволяли потратить один и тот же баланс
    несколько раз, отправив много запросов одновременно. Теперь проверка и списание — один SQL-запрос."""
    if try_deduct_balance(user_id, cost):
        return None
    row = get_user(user_id)
    balance = row[2] if row else 0
    security_alert(
        "double_spend", user_id, (tg_user or {}).get("username"),
        f"{request.path}: списание {fmt_amount(cost)} сум не прошло после проверки баланса ({fmt_amount(balance)} сум)",
        min_events=2,
    )
    return jsonify({"error": "not_enough_balance", "balance": balance, "cost": cost}), 400
