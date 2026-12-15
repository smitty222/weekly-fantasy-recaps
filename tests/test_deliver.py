import io
import json
import os
import unittest
from unittest import mock

from recap.config import LEAGUES_DIR, load_league
from recap.deliver import email_preview


class EmailAddressTests(unittest.TestCase):
    def test_address_is_sent_lowercase_and_trimmed(self):
        league = load_league(LEAGUES_DIR / "the-league.toml")
        sent = {}

        def opener(req, timeout):
            sent.update(json.loads(req.data))
            resp = mock.MagicMock()
            resp.__enter__.return_value = mock.MagicMock(status=200)
            return resp
        env = {"RESEND_API_KEY": "re_test", "RECAP_PREVIEW_TO": " Someone@Example.com\n"}
        with mock.patch.dict(os.environ, env), \
                mock.patch("urllib.request.urlopen", opener), \
                mock.patch("sys.stdout", io.StringIO()):
            status = email_preview(league, 14, {"text": "hi", "warnings": []})
        self.assertEqual(status, "emailed preview (HTTP 200)")
        self.assertEqual(sent["to"], ["someone@example.com"])


if __name__ == "__main__":
    unittest.main()
