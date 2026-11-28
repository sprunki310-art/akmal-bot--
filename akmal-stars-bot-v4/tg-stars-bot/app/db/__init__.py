"""Слой доступа к SQLite. Все функции доступны как `from app.db import ...`.

Код разбит по доменам: users, bans, tokens, payments, games, mystery, security, ...
"""

from app.db.admin_stats import (
    GAME_CATEGORY_TITLES,
    get_activity_feed,
    get_admin_stats,
    get_stars_given_today,
    get_stars_pool_stats,
    get_top_star_holders,
    get_top_token_holders,
    get_user_history,
    get_user_history_summary,
    list_users_filtered,
)
from app.db.bans import (
    ban_ip,
    ban_user,
    find_user_id_by_username,
    get_ban,
    get_banned_ips,
    get_banned_users,
    get_ip_ban,
    get_user_ips,
    get_users_by_ip,
    is_banned,
    normalize_ip,
    record_user_ip,
    unban_ip,
    unban_user,
)
from app.db.discounts import (
    add_user_discount,
    get_active_user_discount,
    get_active_user_discounts,
    mark_user_discount_used,
)
from app.db.games import (
    create_game_order,
    get_active_game_orders,
    get_game_order,
    get_user_game_orders,
    set_game_order_extra,
    set_game_order_status,
)
from app.db.mystery import (
    add_mystery_opening,
    add_mystery_prize,
    delete_mystery_prize,
    get_mystery_opening,
    get_mystery_prizes,
    get_pending_mystery_openings,
    set_mystery_opening_status,
    update_mystery_prize,
)
from app.db.payments import (
    add_manual_deposit,
    add_payment,
    cancel_card_deposit,
    confirm_card_deposit,
    create_card_auto_deposit,
    expire_stale_card_deposits,
    find_pending_card_match,
    get_card_deposit,
    get_manual_deposit,
    get_payment,
    get_pending_card_deposits,
    get_pending_manual_deposits,
    set_manual_deposit_status,
    try_mark_payment_succeeded,
)
from app.db.referrals import (
    get_referral_list,
    get_referral_stats,
)
from app.db.reviews import (
    add_review,
)
from app.db.schema import (
    init_db,
)
from app.db.security import (
    add_security_event,
    count_security_events,
    get_recent_security_events,
)
from app.db.settings import (
    get_next_order_id,
    get_setting,
    get_ton_rate,
    set_setting,
    set_ton_rate,
)
from app.db.stars import (
    get_star_balance,
    try_deduct_star_balance,
    update_star_balance,
)
from app.db.tokens import (
    TOKEN_DEFAULT_BOX_PRICE,
    TOKEN_DEFAULT_CASHBACK_PERCENT,
    add_tokens,
    calc_cashback_tokens,
    get_token_balance,
    get_token_history,
    get_token_settings,
    spend_tokens,
)
from app.db.transactions import (
    add_transaction,
    already_rewarded_for,
    count_successful_purchases,
    mark_transaction_status,
)
from app.db.users import (
    create_user,
    get_all_user_ids,
    get_user,
    get_user_language,
    set_user_language,
    try_deduct_balance,
    update_balance,
    update_username,
)

from app.db.connection import _conn  # noqa: F401  (используется модулями app.db.*)


def init_db():
    """Создаёт таблицы и применяет миграции (идемпотентно)."""
    from app.db.schema import init_db as _schema_init
    return _schema_init()