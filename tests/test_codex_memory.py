"""The desktop capability can use native capture and read-only recall, never administration."""
import io
import json
import sys
import unittest
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"ops"))
import codex_memory as memory

class HookAccess(unittest.TestCase):
    def setUp(self):
        self.db=object()
        self.paired=self.enterContext(patch.object(memory.desktop,"memory_device",return_value={"roots":'["*"]'}))
        self.conn=self.enterContext(patch.object(memory,"HTTPConnection")).return_value
        self.enterContext(patch.object(memory.viking,"Client")).return_value.key="archive-only"
        self.response=self.conn.getresponse.return_value
        self.response.status=200
        self.response.read.return_value=b'{}'

    def forward(self,path,payload=None,method="POST"):
        def start(status,_):self.status=int(status[:3])
        data=json.dumps(payload).encode() if payload else b""
        env={"PATH_INFO":memory.PREFIX+path,"REQUEST_METHOD":method,
             "HTTP_AUTHORIZATION":"Bearer device","HTTP_X_OPENVIKING_AGENT":"owner",
             "HTTP_X_OPENVIKING_ACTOR_PEER":"git.demo","CONTENT_LENGTH":str(len(data)),
             "wsgi.input":io.BytesIO(data)}
        return b"".join(memory.gateway(env,start,lambda:nullcontext(self.db)))

    def test_only_codex_session_writes(self):
        for path,method in [("/api/v1/sessions/cx-test/messages/batch","POST"),
                            ("/api/v1/sessions/cx-test/config","PATCH"),
                            ("/api/v1/sessions/cx-test/commit","POST")]:
            self.forward(path,{"test":True},method)
            self.assertEqual(self.status,200)
            self.paired.assert_called_with(self.db,"device")
            headers=self.conn.request.call_args.args[3]
            self.assertEqual(headers["X-OpenViking-Agent"],"archive")
            self.assertEqual(headers["X-OpenViking-Actor-Peer"],"git.demo")
            self.assertNotIn("Authorization",headers)
        for path in ("/admin/accounts","/sessions/import__codex__x/commit","/sessions/cx-x/../commit","/content/write"):
            self.forward("/api/v1"+path)
            self.assertEqual(self.status,403)

    def test_native_tools_filtered_in_both_transports(self):
        data=b'{"result":{"tools":[{"name":"session_history"},{"name":"rm"}]}}'
        for payload in (data,b"event: message\r\ndata: "+data+b"\r\n\r\n"):
            self.response.read.return_value=payload
            out=self.forward("/mcp",{"method":"tools/list"})
            self.assertIn(b"session_history",out)
            self.assertNotIn(b'"rm"',out)
        self.forward("/mcp",{"method":"tools/call","params":{"name":"rm"}})
        self.assertEqual(self.status,403)

    def test_single_project_and_revocation(self):
        self.paired.return_value={"roots":'["one"]'}
        self.forward("/mcp",{"method":"tools/list"})
        self.assertEqual(self.status,403)
        self.paired.return_value=None
        self.forward("/api/v1/search/find",{"query":"proof"})
        self.assertEqual(self.status,403)
        self.conn.request.assert_not_called()
