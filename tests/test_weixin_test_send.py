"""WeChat notification tests use synthetic Hermes account data only."""
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"ops"))
import weixin_send


class WeixinTestSend(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.env = dict(HERMES_HOME=temp.name, WEIXIN_ACCOUNT_ID="account", WEIXIN_ALLOWED_USERS="peer")
        self.file = Path(temp.name)/"weixin/accounts/account.context-tokens.json"
        self.file.parent.mkdir(parents=True)

    def test_no_contact_does_not_send(self):
        for data in ({}, {"someone-else":"test"}, {"peer":""}):
            self.file.write_text(json.dumps(data))
            with patch.dict(os.environ, self.env), patch.object(sys, "argv", ["sender", "--test"]), patch.object(sys, "stdout", io.StringIO()) as output:
                weixin_send.main()
                self.assertEqual(json.loads(output.getvalue()), {"success":False, "inactive":True})

    def test_receipt_requires_peer_context_for_tests_only(self):
        self.file.write_text(json.dumps({"peer":"sample"}))
        result = dict(success=True, context_token_used=True, message_id="local-id")
        self.assertTrue(weixin_send.accepted(result, True, self.env))
        for invalid in [dict(skipped=True), dict(success=False), dict(context_token_used=False), dict(message_id="")]:
            self.assertFalse(weixin_send.accepted({**result, **invalid}, True, self.env))
        self.file.write_text("{}")
        self.assertFalse(weixin_send.accepted(result, True, self.env))
        self.assertTrue(weixin_send.accepted({"success":True}, False, self.env))
