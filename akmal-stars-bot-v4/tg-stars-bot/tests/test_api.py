"""Smoke-тесты HTTP API и архитектурные правила слоёв.

Запуск:  python -m unittest discover -s tests -v
Сеть не нужна: запросы к Telegram/Fragment падают быстро и обрабатываются кодом приложения.
"""
import ast
import hashlib
import hmac
import json
import os
import sys
import tempfile
import time
import unittest
from urllib.parse import urlencode

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

_TMP = tempfile.mkdtemp()
os.environ.update(
    BOT_TOKEN="123456:TESTTOKEN", ADMIN_ID="1001", TRUSTED_PROXY_COUNT="1", DB_PATH=os.path.join(_TMP, "test.db"),
    WEBAPP_URL="https://example.test", SMS_WEBHOOK_SECRET="test-secret",
)

from app.db import init_db  # noqa: E402
from app.web import create_app  # noqa: E402


def init_data(user_id: int) -> str:
    """Валидная подпись Telegram initData (как у настоящего Mini App)."""
    user = json.dumps({"id": user_id, "first_name": "T", "username": f"u{user_id}"}, separators=(",", ":"))
    fields = {"auth_date": str(int(time.time())), "user": user}
    check = "\n".join(f"{k}={v}" for k, v in sorted(fields.items()))
    secret = hmac.new(b"WebAppData", os.environ["BOT_TOKEN"].encode(), hashlib.sha256).digest()
    fields["hash"] = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    return urlencode(fields)


class ApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = create_app().test_client()

    def call(self, method, url, uid=None, body=None):
        headers = {"X-Telegram-Init-Data": init_data(uid)} if uid else {}
        return self.client.open(url, method=method, headers=headers, json=body)

    def test_routes_registered(self):
        rules = {r.rule for r in create_app().url_map.iter_rules()}
        self.assertGreaterEqual(len(rules), 65)
        for gone in ("/api/nft/market", "/api/daily-card/status", "/api/withdraw/create"):
            self.assertNotIn(gone, rules, gone)  # NFT, карточки и выводы удалены
        for must in ("/", "/api/profile", "/api/buy/stars", "/api/sms/webhook", "/api/admin/stats", "/api/admin/ban-ip", "/api/stars/withdraw"):
            self.assertIn(must, rules)

    def test_index_served(self):
        self.assertEqual(self.call("GET", "/").status_code, 200)

    def test_unauthorized_without_init_data(self):
        self.assertEqual(self.call("GET", "/api/profile").status_code, 401)

    def test_profile_and_language(self):
        self.assertEqual(self.call("GET", "/api/profile", 5001).get_json()["language"], "ru")
        self.assertEqual(self.call("POST", "/api/language", 5001, {"lang": "uz"}).status_code, 200)
        self.assertEqual(self.call("GET", "/api/profile", 5001).get_json()["language"], "uz")

    def test_admin_access_control(self):
        self.assertEqual(self.call("GET", "/api/admin/stats", 5001).status_code, 403)
        self.assertEqual(self.call("GET", "/api/admin/stats", 1001).status_code, 200)

    def test_input_validation(self):
        self.assertEqual(self.call("POST", "/api/buy/stars", 5001, {"quantity": 1}).status_code, 400)
        self.assertEqual(self.call("POST", "/api/stars/withdraw", 5001, {}).status_code, 400)  # звёздный баланс пуст

    def test_sms_webhook_secret(self):
        self.assertEqual(self.call("POST", "/api/sms/webhook", None, {"secret": "bad", "text": "x"}).status_code, 403)
        ok = self.call("POST", "/api/sms/webhook", None, {"secret": "test-secret", "text": "no amount here"})
        self.assertEqual(ok.status_code, 200)

    def test_admin_balance_and_ban_flow(self):
        self.call("GET", "/api/profile", 5003)  # создаёт пользователя
        r = self.call("POST", "/api/admin/balance/add", 1001, {"user_id": 5003, "amount": 1000})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.call("GET", "/api/profile", 5003).get_json()["balance"], 1000)
        self.assertEqual(self.call("POST", "/api/admin/ban", 1001, {"user_id": 5003, "reason": "t"}).status_code, 200)
        self.assertEqual(self.call("POST", "/api/admin/unban", 1001, {"user_id": 5003}).status_code, 200)


class ArchitectureTests(unittest.TestCase):
    """Правила зависимостей между слоями: db ← services ← web/bot."""

    FORBIDDEN = {
        "db": ("app.web", "app.services", "app.bot", "app.utils", "app.integrations"),
        "utils": ("app.web", "app.services", "app.bot", "app.db", "app.integrations"),
        "services": ("app.web", "app.bot"),
        "integrations": ("app.web", "app.bot", "app.services"),
    }

    def test_layers(self):
        problems = []
        for layer, banned in self.FORBIDDEN.items():
            base = os.path.join(ROOT, "app", layer)
            for d, _, files in os.walk(base):
                for f in filter(lambda x: x.endswith(".py"), files):
                    path = os.path.join(d, f)
                    with open(path, encoding="utf-8") as fh:
                        tree = ast.parse(fh.read())
                    for node in ast.walk(tree):
                        mods = []
                        if isinstance(node, ast.ImportFrom) and node.module:
                            mods = [node.module]
                        elif isinstance(node, ast.Import):
                            mods = [a.name for a in node.names]
                        for m in mods:
                            if any(m == b or m.startswith(b + ".") for b in banned):
                                problems.append(f"{os.path.relpath(path, ROOT)} импортирует {m}")
        self.assertEqual(problems, [])


if __name__ == "__main__":
    unittest.main()
