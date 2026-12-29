"""Slow OpenViking submission cannot hold a saved reply or document response."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

from test_learning import knowledge, studio, viking
import app
import autolearn
import team


class BackgroundLearning(unittest.TestCase):
    def setUp(self):
        folder=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(app,"STATE",folder))
        self.enterContext(patch.object(autolearn,"BACKGROUND",None))
        self.cfg=dict(active=True,knowledge={"id":"fiction"},autoLearning="first")
        with app.connect() as db:
            studio.dbinit(db)
            studio.save(db,self.cfg)
        self.enterContext(patch.multiple(knowledge,read=lambda key:True,route_active=lambda *args:True))
        self.pool=autolearn.launch(app.connect)
        self.addCleanup(self.pool.shutdown)
        self.started=threading.Event()
        self.release=threading.Event()
        self.addCleanup(self.release.set)
        self.enterContext(patch.object(knowledge,"Client",return_value=Mock()))
        self.enterContext(patch.object(studio,"gateway",return_value=({"choices":[{"message":{"content":"Indigo proof confirmed"}}]},{})))

    def chat(self):
        with app.connect() as db:
            cid=studio.chats(db,"new",dict(persona="personal"))["id"]
        with app.connect() as db:
            return studio.chats(db,"say",dict(id=cid,value="Check project 1729"))

    def delayed_submit(self,client,sid,state,name,data,current):
        self.started.set()
        if not self.release.wait(12):raise TimeoutError("the UI waited for native learning")
        return dict(status="queued",session=sid,task="sample-job")

    def drain(self):
        self.release.set()
        self.pool.shutdown(wait=True)

    def receipt(self):
        with app.connect() as db:
            autolearn.schema(db)
            return db.execute("SELECT role,kind,source,state FROM learning_receipts").fetchall()

    def test_reply_and_document_return_while_native_learning_waits(self):
        doc=dict(kind="knowledge",title="Printed paper",text="Use dark blue")
        document_reads=Mock(return_value=dict(uri=viking.LIBRARY+"/Printed_paper.md",title=doc["title"]))
        delayed=self.enterContext(patch.object(knowledge,"task_record",side_effect=self.delayed_submit))
        with patch.object(knowledge,"create_document") as create, \
             patch.object(knowledge,"saved_detail",document_reads):
            self.assertEqual(self.chat(),{"answer":"Indigo proof confirmed"})
            self.assertTrue(self.started.wait(2))
            with app.connect() as db:
                self.assertEqual(db.execute("SELECT answer FROM turns").fetchone()[0],"Indigo proof confirmed")
            self.assertEqual(self.receipt(),[])
            doc["uri"]=""
            with app.connect() as db:
                self.assertEqual(knowledge.handle(db,"save",doc)["title"],doc["title"])
            create.assert_called_once()
            self.assertEqual(self.receipt(),[])
        self.drain()
        self.assertEqual(delayed.call_count,2)
        self.assertEqual({(r["kind"],r["state"]) for r in self.receipt()},
                         {("conversation","queued"),("document","queued")})

    def test_failed_native_submit_leaves_one_unconfirmed_receipt_and_saved_edit(self):
        doc=dict(uri=viking.LIBRARY+"/check.md",kind="knowledge",title="Check",text="Corrected",version="3")
        old=dict(editable=True,title="Check",version="3")
        client=Mock()
        client.write.return_value={"uri":doc["uri"]}
        with patch.object(knowledge,"Client",return_value=client), \
             patch.object(knowledge,"detail",side_effect=[old,dict(uri=doc["uri"],title="Check",version="4")]), \
             patch.object(knowledge,"check_document"), \
             patch.object(knowledge,"task_record",side_effect=TimeoutError) as failed:
            with app.connect() as db:
                self.assertEqual(knowledge.handle(db,"save",doc)["version"],"4")
            self.drain()
        client.write.assert_called_once()
        failed.assert_called_once()
        self.assertEqual([(r["kind"],r["source"],r["state"]) for r in self.receipt()],
                         [("document","Check","unconfirmed")])

    def test_team_share_returns_confirmed_permissions_while_learning_waits(self):
        doc=dict(kind="knowledge",title="Printed paper",text="Use dark blue")
        saved=dict(uri=viking.INBOX+"/dot/Printed_paper.md",shared=True)
        def share():
            with app.connect() as db:
                return team.execute(db,"dot","knowledge_share",doc)
        with patch.object(knowledge,"collaborate",side_effect=[saved,dict(uri=saved["uri"],status="already_exists")]), \
                patch.object(knowledge,"task_record",side_effect=self.delayed_submit) as learn, \
                ThreadPoolExecutor(max_workers=1) as pool:
            future=pool.submit(share)
            try:
                self.assertTrue(self.started.wait(2))
                self.assertEqual(future.result(timeout=2),saved)
                self.assertEqual(self.receipt(),[])
                self.assertEqual(share()["status"],"already_exists")
            finally:self.release.set()
            self.drain()
            learn.assert_called_once()
        self.assertEqual([(r["role"],r["kind"],r["state"]) for r in self.receipt()],
                         [("dot","outcome","queued")])

    def test_pause_or_model_change_before_worker_prevents_submission(self):
        submit=autolearn.submit
        def wait_and_submit(*args):
            self.started.set()
            if not self.release.wait(12):raise TimeoutError
            submit(*args)
        with patch.object(autolearn,"submit",side_effect=wait_and_submit), \
             patch.object(knowledge,"task_record") as native:
            self.assertEqual(self.chat(),{"answer":"Indigo proof confirmed"})
            self.assertTrue(self.started.wait(2))
            with app.connect() as db:
                autolearn.toggle(db,{"enable":"0"})
                # Re-enable with a different grant, regardless of its active state now.
                studio.save(db,dict(self.cfg,autoLearning="second",knowledge={"id":"new-model"}))
            self.drain()
            native.assert_not_called()
        self.assertEqual(self.receipt(),[])


if __name__=="__main__":unittest.main()
