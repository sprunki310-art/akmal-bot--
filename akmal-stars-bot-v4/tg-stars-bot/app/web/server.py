"""Запуск Flask-сервера Mini App."""
import os

from app.config import logger
from app.web import create_app


def run_webapp(host="0.0.0.0", port=None):
    port = int(port or os.getenv("PORT", os.getenv("WEBAPP_PORT", 5000)))
    logger.info(f"🌐 Запуск Mini App сервера на {host}:{port}")
    create_app().run(host=host, port=port, debug=False, use_reloader=False)
