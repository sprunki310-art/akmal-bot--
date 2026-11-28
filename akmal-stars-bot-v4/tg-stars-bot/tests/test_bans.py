"""Баны: пользователь (ID / @username), срок, IP и подсети, защита админа, мультиаккаунты."""
import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
_TMP = tempfile.mkdtemp()
os.environ.update(BOT_TOKEN="123456:TESTTOKEN", ADMIN_ID="1001", DB_PATH=os.path.join(_TMP, "bans.db"),
                  SMS_WEBHOOK_SECRET="test-secret", TRUSTED_PROXY_COUNT="1")

from app import db  # noqa: E402
from app.db import bans  # noqa: E402
from app.integrations import notify  # noqa: E402
from app.web import create_app  # noqa: E402
from tests.test_api import init_data  # noqa: E402


class BanTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db.init_db()
        cls._patch = mock.patch.object(notify, "send_message", lambda *a, **k: True)
        cls._patch.start()
        cls.client = create_app().test_client()

    @classmethod
    def tearDownClass(cls):
        cls._patch.stop()

    def call(self, method, url, uid=None, body=None, ip="203.0.113.10"):
        headers = {"X-Forwarded-For": f"6.6.6.6, {ip}"}  # слева — подделка клиента, справа — адрес от прокси
        if uid:
            headers["X-Telegram-Init-Data"] = init_data(uid)
        return self.client.open(url, method=method, headers=headers, json=body)

    # ---------- пользователи ----------
    def test_ban_by_id_and_username_and_unban(self):
        self.call("GET", "/api/profile", 2001)  # создаёт пользователя u2001
        r = self.call("POST", "/api/admin/ban", 1001, {"username": "@U2001", "reason": "спам"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.call("GET", "/api/profile", 2001).status_code, 403)
        self.assertEqual(self.call("POST", "/api/admin/ban", 1001, {"user_id": 2001}).get_json()["error"], "already_banned")
        self.assertEqual(self.call("POST", "/api/admin/unban", 1001, {"user_id": 2001}).status_code, 200)
        self.assertEqual(self.call("GET", "/api/profile", 2001).status_code, 200)

    def test_unknown_username_and_admin_protection(self):
        self.assertEqual(self.call("POST", "/api/admin/ban", 1001, {"username": "@nobody_here"}).status_code, 404)
        self.assertEqual(self.call("POST", "/api/admin/ban", 1001, {"user_id": 1001}).get_json()["error"], "cannot_ban_admin")

    def test_temporary_ban_expires(self):
        self.call("GET", "/api/profile", 2002)
        self.assertEqual(self.call("POST", "/api/admin/ban", 1001, {"user_id": 2002, "hours": 2}).status_code, 200)
        self.assertTrue(bans.is_banned(2002))
        conn = db._conn()
        conn.execute("UPDATE banned_users SET expires_at = '2000-01-01 00:00:00' WHERE user_id = 2002")
        conn.commit(); conn.close()
        self.assertFalse(bans.is_banned(2002))                                   # срок вышел — бан не действует
        self.assertEqual(self.call("GET", "/api/profile", 2002).status_code, 200)

    # ---------- IP ----------
    def test_ip_ban_blocks_and_unban_restores(self):
        self.assertEqual(self.call("GET", "/api/profile", 2003, ip="198.51.100.7").status_code, 200)
        r = self.call("POST", "/api/admin/ban-ip", 1001, {"ip": "198.51.100.7", "reason": "бот"})
        self.assertEqual(r.status_code, 200)
        blocked = self.call("GET", "/api/profile", 2003, ip="198.51.100.7")
        self.assertEqual((blocked.status_code, blocked.get_json()["error"]), (403, "banned"))
        self.assertEqual(self.call("GET", "/api/profile", 2003, ip="198.51.100.8").status_code, 200)  # другой адрес — можно
        self.assertEqual(self.call("POST", "/api/admin/unban-ip", 1001, {"ip": "198.51.100.7"}).status_code, 200)
        self.assertEqual(self.call("GET", "/api/profile", 2003, ip="198.51.100.7").status_code, 200)

    def test_cidr_ban(self):
        self.assertEqual(self.call("POST", "/api/admin/ban-ip", 1001, {"ip": "192.0.2.0/24"}).status_code, 200)
        self.assertEqual(self.call("GET", "/api/profile", 2004, ip="192.0.2.99").status_code, 403)
        self.assertEqual(self.call("GET", "/api/profile", 2004, ip="192.0.3.1").status_code, 200)

    def test_forged_forwarded_for_does_not_bypass_ban(self):
        self.call("POST", "/api/admin/ban-ip", 1001, {"ip": "203.0.113.200"})
        r = self.client.get("/api/profile", headers={"X-Telegram-Init-Data": init_data(2005),
                                                     "X-Forwarded-For": "1.1.1.1, 203.0.113.200"})
        self.assertEqual(r.status_code, 403)
        # клиент подставил в НАЧАЛО чужой адрес — реальный (последний) всё равно виден
        r = self.client.get("/api/profile", headers={"X-Telegram-Init-Data": init_data(2005),
                                                     "X-Forwarded-For": "203.0.113.200, 1.1.1.1"})
        self.assertEqual(r.status_code, 200)

    def test_admin_and_webhook_are_never_blocked_by_ip(self):
        self.call("GET", "/api/admin/stats", 1001, ip="198.18.0.5")           # админ зашёл — адрес запомнен
        r = self.call("POST", "/api/admin/ban-ip", 1001, {"ip": "198.18.0.5"})
        self.assertEqual(r.get_json()["error"], "admin_ip")                  # нельзя забанить адрес админа
        self.call("POST", "/api/admin/ban-ip", 1001, {"ip": "198.19.0.0/24"})
        self.assertEqual(self.call("GET", "/api/admin/stats", 1001, ip="198.19.0.9").status_code, 200)
        hook = self.call("POST", "/api/sms/webhook", None, {"secret": "bad", "text": "x"}, ip="198.19.0.9")
        self.assertEqual(hook.status_code, 403)                              # дошёл до проверки секрета, а не «banned»
        self.assertNotEqual(hook.get_json().get("error"), "banned")

    def test_ip_ban_validation(self):
        self.assertEqual(self.call("POST", "/api/admin/ban-ip", 1001, {"ip": "not-an-ip"}).get_json()["error"], "invalid_ip")
        self.assertEqual(self.call("POST", "/api/admin/ban-ip", 1001, {"ip": "10.0.0.0/8"}).get_json()["error"], "range_too_large")
        self.assertEqual(self.call("POST", "/api/admin/unban-ip", 1001, {"ip": "45.45.45.45"}).get_json()["error"], "not_banned")

    # ---------- мультиаккаунты ----------
    def test_user_ips_and_related_accounts_and_ban_with_ips(self):
        for uid in (2010, 2011):
            self.assertEqual(self.call("GET", "/api/profile", uid, ip="100.64.1.1").status_code, 200)
        data = self.call("GET", "/api/admin/users/2010/ips", 1001).get_json()
        self.assertEqual(data["ips"][0]["ip"], "100.64.1.1")
        self.assertEqual([o["user_id"] for o in data["ips"][0]["others"]], [2011])   # второй аккаунт с того же адреса
        r = self.call("POST", "/api/admin/ban", 1001, {"user_id": 2010, "ban_ips": True, "hours": 24}).get_json()
        self.assertEqual(r["banned_ips"], ["100.64.1.1"])
        self.assertEqual(self.call("GET", "/api/profile", 2011, ip="100.64.1.1").status_code, 403)
        listing = self.call("GET", "/api/admin/bans", 1001).get_json()
        self.assertIn("100.64.1.1", [b["ip"] for b in listing["ip_bans"]])
        self.assertIn(2010, [b["user_id"] for b in listing["bans"]])


if __name__ == "__main__":
    unittest.main()
