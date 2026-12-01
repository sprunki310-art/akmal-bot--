"""Регистрация всех blueprint-ов HTTP API."""

from app.web.routes.admin_finance import bp as admin_finance_bp
from app.web.routes.admin_games import bp as admin_games_bp
from app.web.routes.admin_import import bp as admin_import_bp
from app.web.routes.admin_pricing import bp as admin_pricing_bp
from app.web.routes.admin_users import bp as admin_users_bp
from app.web.routes.broadcast import bp as broadcast_bp
from app.web.routes.deposits import bp as deposits_bp
from app.web.routes.games import bp as games_bp
from app.web.routes.profile import bp as profile_bp
from app.web.routes.reviews import bp as reviews_bp
from app.web.routes.shop import bp as shop_bp
from app.web.routes.stars import bp as stars_bp
from app.web.routes.tokens import bp as tokens_bp


def register_blueprints(app):
    app.register_blueprint(admin_finance_bp)
    app.register_blueprint(admin_games_bp)
    app.register_blueprint(admin_import_bp)
    app.register_blueprint(admin_pricing_bp)
    app.register_blueprint(admin_users_bp)
    app.register_blueprint(broadcast_bp)
    app.register_blueprint(deposits_bp)
    app.register_blueprint(games_bp)
    app.register_blueprint(profile_bp)
    app.register_blueprint(reviews_bp)
    app.register_blueprint(shop_bp)
    app.register_blueprint(stars_bp)
    app.register_blueprint(tokens_bp)
