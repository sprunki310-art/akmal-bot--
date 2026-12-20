"""Fragment: протухший токен, не-JSON ответы, отказ в теле 200."""
import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
_TMP = tempfile.mkdtemp()
os.environ.update(BOT_TOKEN="123456:TESTTOKEN", ADMIN_ID="1001", DB_PATH=os.path.join(_TMP, "frag.db"))

from app import db  # noqa: E402
from app.integrations import fragment  # noqa: E402


class Resp:
    def __init__(self, status, body=None, text=None):
        self.status_code = status
        self._body = body
        self.text = text if text is not None else (str(body) if body is not None else "")

    def json(self):
        if self._body is None:
            raise ValueError("no json")
        return self._body


class FragmentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db.init_db()

    def setUp(self):
        fragment.clear_fragment_token()
        p = mock.patch.multiple(fragment, FRAGMENT_API_KEY="k", FRAGMENT_PHONE="+998", FRAGMENT_MNEMONICS="a b c")
        p.start()
        self.addCleanup(p.stop)


    def test_stale_token_403_reauthenticates(self):
        fragment.save_fragment_token("OLD")
        responses = [Resp(403, {"detail": "Invalid token"}), Resp(200, {"token": "NEW"}), Resp(200, {"ok": True})]
        calls = []

        def fake_post(url, **kw):
            calls.append((url, kw.get("headers", {}).get("Authorization")))
            return responses.pop(0)
        with mock.patch.object(fragment, "_post", fake_post):
            ok, _ = fragment.send_stars(fragment.load_fragment_token(), "@user", 50)
        self.assertTrue(ok)
        self.assertEqual(calls[0][1], "JWT OLD")
        self.assertTrue(calls[1][0].endswith("/auth/authenticate/"))
        self.assertEqual(calls[2][1], "JWT NEW")
        self.assertEqual(fragment.load_fragment_token(), "NEW")

    def test_html_error_does_not_crash(self):
        with mock.patch.object(fragment, "_post", lambda url, **kw: Resp(502, None, "<html>Bad gateway</html>")):
            ok, err = fragment.send_premium("T", "user", 3)
        self.assertFalse(ok)
        self.assertIn("Bad gateway", err)

    def test_200_with_failure_body_is_failure(self):
        with mock.patch.object(fragment, "_post", lambda url, **kw: Resp(200, {"success": False, "error": "not enough funds"})):
            ok, err = fragment.send_stars("T", "user", 50)
        self.assertFalse(ok)
        self.assertIn("not enough funds", err)

    def test_auth_failure_clears_nothing_and_returns_none(self):
        with mock.patch.object(fragment, "_post", lambda url, **kw: Resp(400, None, "<html>")):
            self.assertIsNone(fragment.authenticate_fragment())

    def test_user_not_found_400_is_not_treated_as_token(self):
        fragment.save_fragment_token("T")
        with mock.patch.object(fragment, "_post", lambda url, **kw: Resp(400, {"detail": "No Telegram users found"})):
            ok, err = fragment.send_stars("T", "nobody", 50)
        self.assertFalse(ok)
        self.assertEqual(fragment.load_fragment_token(), "T")

    def test_new_api_key_ignores_old_token(self):
        fragment.save_fragment_token("OLD")
        self.assertEqual(fragment.load_fragment_token(), "OLD")
        with mock.patch.object(fragment, "FRAGMENT_API_KEY", "new-key"):
            self.assertIsNone(fragment.load_fragment_token())
            with mock.patch.object(fragment, "_post", lambda url, **kw: Resp(200, {"token": "NEW"})):
                self.assertEqual(fragment.authenticate_fragment(), "NEW")
            self.assertEqual(fragment.load_fragment_token(), "NEW")

    def test_legacy_token_without_fingerprint_is_not_used(self):
        conn = fragment._db()
        conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('fragment_token', 'LEGACY')")
        conn.commit(); conn.close()
        self.assertIsNone(fragment.load_fragment_token())


if __name__ == "__main__":
    unittest.main()
