"""Роли админов: владельцы (ADMIN_ID) назначают и снимают админов в панели, доступ меняется сразу."""
import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
_TMP = tempfile.mkdtemp()
os.environ.update(BOT_TOKEN="123456:TESTTOKEN", ADMIN_ID="1001", DB_PATH=os.path.join(_TMP, "admins.db"),
                  SMS_WEBHOOK_SECRET="test-secret", TRUSTED_PROXY_COUNT="1")

from app import db  # noqa: E402
from app.db.admins import ADMIN_IDS  # noqa: E402
from app.integrations import notify  # noqa: E402
from app.web import create_app  # noqa: E402
from tests.test_api import init_data  # noqa: E402

OWNER = 1001


class AdminRoleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db.init_db()
        cls._patch = mock.patch.object(notify, "send_message", lambda *a, **k: True)
        cls._patch.start()
        cls.client = create_app().test_client()

    @classmethod
    def tearDownClass(cls):
        cls._patch.stop()

    def call(self, method, url, uid=None, body=None):
        headers = {"X-Forwarded-For": "203.0.113.10"}
        if uid:
            headers["X-Telegram-Init-Data"] = init_data(uid)
        return self.client.open(url, method=method, headers=headers, json=body)

    def test_owner_assigns_and_revokes_admin(self):
        uid = 7001
        self.call("GET", "/api/profile", uid)  # пользователь заходил в бота
        self.assertEqual(self.call("GET", "/api/admin/stats", uid).status_code, 403)
        self.assertFalse(self.call("GET", "/api/profile", uid).get_json()["is_admin"])

        r = self.call("POST", "/api/admin/admins/add", OWNER, {"target": str(uid)})
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertIn(uid, ADMIN_IDS)
        self.assertEqual(self.call("GET", "/api/admin/stats", uid).status_code, 200)
        prof = self.call("GET", "/api/profile", uid).get_json()
        self.assertTrue(prof["is_admin"])
        self.assertFalse(prof["is_owner"])
        self.assertEqual(self.call("POST", "/api/admin/admins/add", OWNER, {"target": str(uid)}).get_json()["error"], "already_admin")

        listing = self.call("GET", "/api/admin/admins", uid).get_json()
        self.assertFalse(listing["can_manage"])
        self.assertLessEqual({OWNER, uid}, {a["user_id"] for a in listing["admins"]})
        self.assertTrue(next(a for a in listing["admins"] if a["user_id"] == OWNER)["is_owner"])
        self.assertTrue(self.call("GET", "/api/admin/admins", OWNER).get_json()["can_manage"])

        r = self.call("POST", "/api/admin/admins/remove", OWNER, {"user_id": uid})
        self.assertEqual(r.status_code, 200)
        self.assertNotIn(uid, ADMIN_IDS)
        self.assertEqual(self.call("GET", "/api/admin/stats", uid).status_code, 403)

    def test_only_owner_manages_and_owner_cannot_be_removed(self):
        helper, other = 7101, 7102
        self.call("GET", "/api/profile", other)
        self.assertEqual(self.call("POST", "/api/admin/admins/add", OWNER, {"target": str(helper)}).status_code, 200)
        r = self.call("POST", "/api/admin/admins/add", helper, {"target": str(other)})
        self.assertEqual((r.status_code, r.get_json()["error"]), (403, "owner_only"))
        r = self.call("POST", "/api/admin/admins/remove", helper, {"user_id": OWNER})
        self.assertEqual(r.status_code, 403)
        r = self.call("POST", "/api/admin/admins/remove", OWNER, {"user_id": OWNER})
        self.assertEqual(r.get_json()["error"], "cannot_remove_owner")
        self.assertEqual(self.call("POST", "/api/admin/admins/add", other, {"target": "1"}).status_code, 403)
        # назначенного админа нельзя забанить, пока он админ
        self.assertEqual(self.call("POST", "/api/admin/ban", OWNER, {"user_id": helper}).get_json()["error"], "cannot_ban_admin")

    def test_add_by_username_and_unknown_user(self):
        self.client.open("/api/profile", headers={"X-Telegram-Init-Data": init_data(7201)})  # username u7201
        r = self.call("POST", "/api/admin/admins/add", OWNER, {"target": "@U7201"})
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual(r.get_json()["user_id"], 7201)
        r = self.call("POST", "/api/admin/admins/add", OWNER, {"target": "@nobody_here"})
        self.assertEqual((r.status_code, r.get_json()["error"]), (404, "user_not_found"))
        self.assertEqual(self.call("POST", "/api/admin/admins/add", OWNER, {}).status_code, 400)


if __name__ == "__main__":
    unittest.main()
