"""Flask-приложение Mini App: фабрика create_app()."""
import os

from flask import Flask

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def create_app() -> Flask:
    app = Flask(__name__, static_folder=os.path.join(ROOT_DIR, "webapp_static"), static_url_path="")
    app.config["MAX_CONTENT_LENGTH"] = 12 * 1024 * 1024  # 12 MB — хватает на сжатый скрин чека

    from app.web.ipban import ip_ban_guard
    from app.web.routes import register_blueprints
    app.before_request(ip_ban_guard)
    register_blueprints(app)
    return app
