"""Регрессионные тесты на найденные баги: гонки при зачислении денег, initData, NaN в суммах."""
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
_TMP = tempfile.mkdtemp()
os.environ.update(BOT_TOKEN="123456:TESTTOKEN", ADMIN_ID="1001", DB_PATH=os.path.join(_TMP, "bugs.db"),
                  SMS_WEBHOOK_SECRET="test-secret")

from app import db  # noqa: E402
from app.integrations import notify  # noqa: E402
from app.services import deposits, mystery  # noqa: E402
from app.web import create_app  # noqa: E402
from tests.test_api import init_data  # noqa: E402


def run_parallel(fn, n=8):
    """Вызывает fn одновременно из n потоков, возвращает список результатов."""
    results, barrier = [], threading.Barrier(n)

    def worker():
        barrier.wait()
        results.append(fn())
    threads = [threading.Thread(target=worker) for _ in range(n)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    return results


class RaceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db.init_db()
        cls._patch = mock.patch.object(notify, "send_message", lambda *a, **k: True)
        cls._patch.start()

    @classmethod
    def tearDownClass(cls):
        cls._patch.stop()

    def balance(self, uid):
        return db.get_user(uid)[2]

    def test_manual_deposit_approved_once(self):
        db.create_user(7001, "u7001")
        dep = db.add_manual_deposit(7001, "u7001", 50000, "x")
        results = run_parallel(lambda: deposits.deposit_admin_approve(dep, 1001)[0])
        self.assertEqual(results.count(True), 1)
        self.assertEqual(self.balance(7001), 50000)

    def test_mystery_prize_rejected_refunds_tokens_once(self):
        db.create_user(7002, "u7002")
        db.add_tokens(7002, 1000, "seed", "seed", ref="seed:7002")
        opening = db.add_mystery_opening(7002, "u7002", 1, "premium", "Telegram Premium", "заявка", 500, status="pending_admin")
        results = run_parallel(lambda: mystery.mystery_admin_decide(opening, 1001, "reject", "нет в наличии")[0])
        self.assertEqual(results.count(True), 1)
        self.assertEqual(db.get_token_balance(7002), 1500)  # токены вернулись ровно один раз

    def test_card_deposit_confirmed_once(self):
        db.create_user(7003, "u7003")
        dep_id, _ = db.create_card_auto_deposit(7003, "u7003", 20000, 20001, None, 5)
        results = run_parallel(lambda: db.confirm_card_deposit(dep_id, sms_text="sms"))
        self.assertEqual(results.count(True), 1)

    def test_freedom_payment_credited_once(self):
        db.create_user(7004, "u7004")
        db.add_payment(7004, 1000, "pay-1")
        results = run_parallel(lambda: db.try_mark_payment_succeeded("pay-1"))
        self.assertEqual(results.count(True), 1)

    def test_order_numbers_unique(self):
        ids = run_parallel(db.get_next_order_id, n=12)
        self.assertEqual(len(set(ids)), 12)

    def test_referral_check_is_exact(self):
        db.create_user(7005, "ref")
        db.add_transaction(7005, 1, "referral_bonus", "success", "бонус пользователю x (ID: 123456)")
        self.assertFalse(db.already_rewarded_for(7005, 123))      # раньше LIKE %123% находил 123456
        self.assertTrue(db.already_rewarded_for(7005, 123456))


class AuthAndInputTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db.init_db()
        cls.client = create_app().test_client()

    def get(self, url, header):
        return self.client.get(url, headers={"X-Telegram-Init-Data": header})

    def test_expired_init_data_rejected(self):
        from urllib.parse import parse_qsl, urlencode
        import hashlib
        import hmac
        user = json.dumps({"id": 8001, "first_name": "Old"}, separators=(",", ":"))
        fields = {"auth_date": str(int(time.time()) - 3 * 86400), "user": user}
        check = "\n".join(f"{k}={v}" for k, v in sorted(fields.items()))
        secret = hmac.new(b"WebAppData", os.environ["BOT_TOKEN"].encode(), hashlib.sha256).digest()
        fields["hash"] = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
        self.assertEqual(self.get("/api/profile", urlencode(fields)).status_code, 401)

    def test_percent_in_name_does_not_lock_user_out(self):
        from urllib.parse import urlencode
        import hashlib
        import hmac
        user = json.dumps({"id": 8002, "first_name": 'Sale 50%22 off'}, separators=(",", ":"))
        fields = {"auth_date": str(int(time.time())), "user": user}
        check = "\n".join(f"{k}={v}" for k, v in sorted(fields.items()))
        secret = hmac.new(b"WebAppData", os.environ["BOT_TOKEN"].encode(), hashlib.sha256).digest()
        fields["hash"] = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
        self.assertEqual(self.get("/api/profile", urlencode(fields)).status_code, 200)

    def test_nan_and_infinity_amounts_rejected(self):
        for bad in ("NaN", "Infinity", "-Infinity"):
            r = self.client.post("/api/admin/balance/add", headers={"X-Telegram-Init-Data": init_data(1001),
                                 "Content-Type": "application/json"}, data='{"user_id": 8003, "amount": %s}' % bad)
            self.assertEqual(r.status_code, 400, bad)

    def test_webhook_non_ascii_secret_is_403_not_500(self):
        r = self.client.post("/api/sms/webhook", json={"secret": "пароль", "text": "x"})
        self.assertEqual(r.status_code, 403)


if __name__ == "__main__":
    unittest.main()
