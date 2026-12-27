"""WeChat notification tests use synthetic Hermes account data only."""
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"ops"))
import weixin_send


class WeixinTestSend(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.env = dict(HERMES_HOME=temp.name, WEIXIN_ACCOUNT_ID="account", WEIXIN_ALLOWED_USERS="peer")
        self.file = Path(temp.name)/"weixin/accounts/account.context-tokens.json"
        self.file.parent.mkdir(parents=True)
        self.plugin=Mock()
        self.store=self.plugin.ContextTokenStore.return_value
        self.env.update(WEIXIN_BASE_URL="https://fixture.invalid",WEIXIN_TOKEN="fixture")

    def test_no_contact_does_not_send(self):
        self.file.write_text("metadata only")
        self.store.get.return_value=None
        entry=Mock(adapter_factory=SimpleNamespace(__module__="fixture_adapter"))
        registry=Mock()
        registry.get.return_value=entry
        modules={"hermes_cli.plugins":Mock(),"gateway.platform_registry":SimpleNamespace(platform_registry=registry),
                 "gateway.config":Mock(),"fixture_adapter":self.plugin}
        with patch.dict(sys.modules,modules), patch.dict(os.environ,self.env), patch.object(sys,"path",sys.path.copy()), \
             patch.object(sys,"argv",["sender","--test"]), patch.object(sys,"stdout",io.StringIO()) as output, \
             patch.object(sys,"stdin",SimpleNamespace(buffer=io.BytesIO(b"fixture"))):
            weixin_send.main()
            self.assertEqual(json.loads(output.getvalue()), {"success":False,"inactive":True})
        self.store.restore.assert_called_once_with("account")
        self.store.get.assert_called_once_with("account","peer")
        entry.standalone_sender_fn.assert_not_called()

    def test_only_confirmed_remainder_is_resumable(self):
        raw={"partial_overflow":True,"delivered_message_ids":["id-1"],
             "undelivered_client_ids":["id-2"],"undelivered_chunks":["two"]}
        result=SimpleNamespace(success=False,error="session not ready: expired",raw_response=raw)
        reply=weixin_send.receipt(result,["one","two"],"hash")
        self.assertTrue(reply["inactive"])
        self.assertEqual(reply["resume"],{"digest":"hash","sent":["id-1"],"tail":["id-2"]})
        self.assertEqual(weixin_send.receipt(result,["one","changed"],"hash"),{"success":False})
        raw["delivery_uncertain"]=True
        self.assertEqual(weixin_send.receipt(result,["one","two"],"hash"),{"success":False})

    def test_receipt_requires_peer_context_for_tests_only(self):
        self.file.write_text("metadata only")
        self.store.get.return_value="sample"
        result = dict(success=True, context_token_used=True, message_id="local-id")
        self.assertTrue(weixin_send.accepted(result, True, self.env, self.plugin))
        for invalid in [dict(skipped=True), dict(success=False), dict(context_token_used=False), dict(message_id="")]:
            self.assertFalse(weixin_send.accepted({**result, **invalid}, True, self.env, self.plugin))
        self.store.get.return_value=None
        self.assertFalse(weixin_send.accepted(result, True, self.env, self.plugin))
        self.assertTrue(weixin_send.accepted({"success":True}, False, self.env, self.plugin))
