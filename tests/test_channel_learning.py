"""Use the real personal-channel gateway with synthetic saved learning settings."""
from contextlib import contextmanager
import io
import json
from pathlib import Path
import sqlite3
import sys
import unittest
from unittest.mock import patch
import uuid

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/"ops")]
import app
import autolearn
import knowledge
import studio

from test_learning import Store


class Channels(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(":memory:",check_same_thread=False)
        self.db.row_factory=sqlite3.Row
        self.addCleanup(self.db.close)
        studio.dbinit(self.db)
        self.cfg=dict(active=True,rev="fixture-r1",autoLearning="fixture-g1",
                      knowledge={"id":"fiction"},channels={k:"Sample" for k in ("weixin","feishu","telegram")})
        self.configure()
        self.store=Store()
        self.enterContext(patch.object(autolearn,"channel_learning_key",return_value="test-channel-key"))
        self.enterContext(patch.object(app,"connect",self.connection))
        self.enterContext(patch.multiple(knowledge,read=lambda _:True,route_active=lambda *args:True,
                                         Client=self.store.client))
        self.query="Which paper should we use for project 1729?"
        self.answer="Keep indigo proofs for project 1729."

    def configure(self,**kwargs):
        with self.db:studio.save(self.db,{**self.cfg,**kwargs})

    @contextmanager
    def connection(self):
        with self.db:yield self.db

    def gateway(self,data,*,host="web:8080",key="test-channel-key",**headers):
        payload=json.dumps(data).encode()
        env=dict(HTTP_HOST=host,PATH_INFO="/internal/learning/channel",REQUEST_METHOD="POST",
                 HTTP_AUTHORIZATION="Bearer "+key,CONTENT_LENGTH=str(len(payload)),**headers)
        env["wsgi.input"]=io.BytesIO(payload)
        status=[]
        raw=b"".join(app.app(env,lambda line,h:status.append(line)))
        return int(status[0].split()[0]),json.loads(raw)

    def complete(self,channel,scope,*,event=None,question=None,answer=None):
        return self.gateway(dict(channel=channel,scope=scope,id=event or uuid.uuid4().hex,
                                 question=question or self.query,answer=answer or self.answer))

    def known(self):
        uri="viking://user/personal/memories/experiences/proof.md"
        self.store.docs[uri]=self.answer
        self.store.grants[uri]=[dict(principal="user:personal",level="read")]

    def test_each_channel_uses_same_personal_recall_and_native_submission(self):
        self.known()
        for channel in self.cfg["channels"]:
            status,recall=self.gateway(dict(channel=channel,question=self.query))
            self.assertEqual(status,200)
            self.assertEqual(recall["hint"],self.answer)
            event=uuid.uuid4().hex
            self.assertEqual(self.complete(channel,recall["scope"],event=event),(200,{}))
            self.assertEqual(self.complete(channel,recall["scope"],event=event),(200,{}))
        self.assertEqual(self.store.commits,3)
        self.assertEqual({role for role,sid in self.store.sessions},{"personal"})
        self.assertEqual(self.db.execute("SELECT count(*) FROM learning_receipts").fetchone()[0],3)

    def test_exclusions_revocation_rotation_and_channel_scope(self):
        channel="weixin"
        request=dict(channel=channel,question=self.query)
        self.assertEqual(self.gateway(dict(request,question="这段资料仅这次使用")),(200,{}))
        _,initial=self.gateway(request)
        self.assertEqual(self.complete(channel,initial["scope"],answer="不要记住。"),(200,{}))
        self.configure(autoLearning="")
        self.assertEqual(self.gateway(request),(200,{}))
        self.assertEqual(self.complete(channel,initial["scope"]),(200,{}))
        self.configure(autoLearning="new-generation")
        self.assertEqual(self.complete(channel,initial["scope"]),(200,{}))
        _,fresh=self.gateway(request)
        self.configure(rev="new-binding")
        self.assertEqual(self.complete(channel,fresh["scope"]),(200,{}))
        self.configure(channels={"telegram":"Changed"})
        self.assertEqual(self.gateway(request),(200,{}))
        self.assertEqual(self.gateway(dict(request,channel="api_server"))[0],400)
        self.assertEqual(self.gateway(request,key="bad")[0],403)
        self.assertEqual(self.gateway(request,HTTP_X_FORWARDED_PROTO="https")[0],403)
        self.assertEqual(self.store.commits,0)


if __name__=="__main__":unittest.main()
