"""Exercise the actual cabinet handle with a versioned in-memory KV substitute."""
import json
import sqlite3
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from copy import deepcopy
import sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/"ops")]
import cabinet, studio


class Recovery(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(":memory:")
        self.db.row_factory=sqlite3.Row
        self.addCleanup(self.db.close)
        self.db.execute("CREATE TABLE owner(zone)")
        self.db.execute("INSERT INTO owner VALUES('UTC')")
        self.db.commit()
        self.records={}
        self.deleted=set()
        self.form=dict(name="example",kind="note",values=json.dumps(dict(note="private fixture")))
        self.enterContext(patch.object(cabinet,"Store",return_value=self))

    def read(self,key,version=None):
        rows=self.records.get(key,[])
        version=version or len(rows)
        if not rows or (key,version) in self.deleted:
            raise HTTPError("",404,"missing",{},None)
        return deepcopy(rows[version-1])

    def put(self,key,body,expected):
        rows=self.records.setdefault(key,[])
        self.assertEqual(expected,len(rows))
        rows.append(dict(body,version=expected+1))
        return deepcopy(rows[-1])

    def call(self,op,key,data=None):
        if op=="metadata":
            return dict(current_version=len(self.records[key]),
                        versions={str(i):dict(created_time="time",destroyed=False,deletion_time="time" if (key,i) in self.deleted else "")
                                  for i in range(1,len(self.records[key])+1)})
        self.assertIn(op,("delete","undelete"))
        (self.deleted.add if op=="delete" else self.deleted.remove)((key,data["versions"][0]))

    def send(self,action="save",**kw):
        with self.db:return cabinet.handle(self.db,action,kw or self.form)

    def interrupt(self,action="save",**kw):
        with patch.object(cabinet,"sync",side_effect=OSError("interrupted")), self.assertRaises(OSError):
            self.send(action,**kw)

    def test_same_retry_reuses_pending_but_completed_creates_are_independent(self):
        self.interrupt()
        first=self.send()
        self.assertEqual(list(self.records),[first["id"]])
        self.assertEqual(self.send("list")["total"],1)
        self.assertNotEqual(first["id"],self.send()["id"])
        self.assertNotIn("private fixture"," ".join(self.db.iterdump()))

    def test_different_secret_does_not_claim_pending_and_list_recovers_it(self):
        self.interrupt()
        second=self.send(**dict(self.form,values=json.dumps(dict(note="different"))))
        self.assertEqual(len(self.records),2)
        self.assertEqual(self.send("list")["total"],2)
        self.assertEqual(self.read(second["id"])["values"]["note"],"different")

    def test_lost_put_acknowledgment(self):
        original=self.put
        def interrupted(*args):
            original(*args)
            raise TimeoutError()
        with patch.object(self,"put",side_effect=interrupted),self.assertRaises(TimeoutError):
            self.send()
        self.assertEqual([self.send()["id"]],list(self.records))

    def test_interrupted_edit_rejects_alternate_and_does_not_append_again(self):
        key=self.send()["id"]
        edit=dict(self.form,id=key,version="1",name="updated")
        self.interrupt(**edit)
        with self.assertRaises(studio.Issue):self.send(**dict(edit,name="other"))
        self.assertEqual(self.send(**edit)["version"],2)
        self.assertEqual(len(self.records[key]),2)
        with self.assertRaises(studio.Issue):self.send(**edit)

    def test_deleted_then_undeleted_index_repair_no_double_version(self):
        key=self.send()["id"]
        self.interrupt("delete",id=key,version="1")
        self.assertTrue(self.send("delete",id=key,version="1")["removed"])
        self.assertEqual(self.send("list",filter="trash")["total"],1)
        self.interrupt("undelete",id=key,version="2")
        self.assertEqual(self.send("undelete",id=key,version="2")["grants"],[])
        self.assertEqual(len(self.records[key]),2)
        self.assertEqual(self.send("list")["total"],1)

    def test_soft_delete_interruption_does_not_grant_or_duplicate(self):
        values=dict(auth="bearer",endpoint="https://fiction.invalid",model="fiction",secret="fixture")
        for after_delete in (False,True):
            with self.subTest(after_delete=after_delete):
                key=self.send(kind="api",name="fiction",values=json.dumps(values))["id"]
                self.send("grant",id=key,version="1",knowledge="1")
                original=self.call
                writes=[]
                def interrupted(op,*args):
                    if op=="delete":
                        writes.append(op)
                        if after_delete:original(op,*args)
                        raise TimeoutError()
                    return original(op,*args)
                with patch.object(self,"call",side_effect=interrupted):
                    with self.assertRaises(TimeoutError):
                        self.send("delete",id=key,version="2")
                    active=self.send("list")["items"]
                    trash=self.send("list",filter="trash")["items"]
                    self.assertEqual(writes,["delete"])
                self.assertFalse(self.records[key][-1]["grants"])
                self.assertEqual(any(row["id"]==key for row in trash),after_delete)
                if not after_delete:
                    self.assertTrue(next(row for row in active if row["id"]==key)["deletePending"])
                    detail=self.send("read",id=key)
                    self.assertTrue(detail["deletePending"])
                    self.assertEqual(detail["grants"],[])
                with patch.object(self,"call",wraps=self.call) as calls:
                    self.assertTrue(self.send("delete",id=key,version="2" if after_delete else "3")["removed"])
                    self.assertEqual([args[0] for args,_ in calls.call_args_list],
                                     ["metadata"] if after_delete else ["metadata","delete"])
                self.assertEqual(len(self.records[key]),3)
                self.assertTrue(self.send("delete",id=key,version="2")["removed"])
                self.assertFalse(self.db.execute("SELECT 1 FROM cabinet_pending WHERE id=?",(key,)).fetchone())

    def test_lost_http_reply_same_request_different_content_and_history(self):
        form=dict(self.form,request="b"*32)
        first=self.send(**form)
        self.assertEqual(self.send(**form),first)
        with self.assertRaises(studio.Issue):self.send(**dict(form,name="diff"))
        self.assertEqual(len(self.records),1)
        self.assertEqual(self.send("history",id=first["id"])["items"][0]["action"],"create")

    def test_grant_and_restore_interrupted_and_rollback(self):
        form=dict(name="fiction",kind="api",values=json.dumps(dict(
            auth="bearer",endpoint="https://fiction.invalid",model="fake",secret="test")))
        key=self.send(**form)["id"]
        self.interrupt("grant",id=key,version="1",knowledge="1")
        with self.assertRaises(studio.Issue):self.send("grant",id=key,version="1",dot="1")
        self.assertEqual(self.send("grant",id=key,version="1",knowledge="1")["grants"],["knowledge"])
        self.interrupt("restore",id=key,version="2",target="1")
        self.assertEqual(self.send("restore",id=key,version="2",target="1")["grants"],[])
        self.assertEqual(len(self.records[key]),3)

    def test_write_failed_before_kv_does_not_block_later_export(self):
        for request in ("","a"*32):
            form=dict(self.form,request=request)
            with patch.object(self,"put",side_effect=TimeoutError()),self.assertRaises(TimeoutError):
                self.send(**form)
            with cabinet.MUTATIONS:cabinet.reconcile(self.db,self)
            self.assertFalse(self.db.execute("SELECT 1 FROM cabinet_pending").fetchone())
            key=self.send(**form)["id"]
            with patch.object(self,"put",side_effect=TimeoutError()),self.assertRaises(TimeoutError):
                self.send(**dict(self.form,id=key,version="1",name="other"))
            with cabinet.MUTATIONS:cabinet.reconcile(self.db,self)
            self.assertFalse(self.db.execute("SELECT 1 FROM cabinet_pending").fetchone())
            self.assertEqual(self.read(key)["name"],"example")

    def test_interrupted_undelete_before_write_keeps_removed_projection(self):
        key=self.send()["id"]
        self.send("delete",id=key,version="1")
        original=self.call
        def fail(op,*args):
            if op=="undelete":raise TimeoutError()
            return original(op,*args)
        with patch.object(self,"call",side_effect=fail),self.assertRaises(TimeoutError):
            self.send("undelete",id=key,version="2")
        self.assertEqual(self.send("list",filter="trash")["total"],1)
        self.assertFalse(self.db.execute("SELECT 1 FROM cabinet_pending").fetchone())

    def test_server_day_controls_expired_grants_and_still_allows_withdrawal(self):
        values=dict(auth="bearer",endpoint="https://fiction.invalid",model="fake",secret="fixture")
        key=self.send(kind="api",name="fixture",values=json.dumps(values),expires="2026-12-28")["id"]
        with patch.object(cabinet,"today",return_value="2026-12-28"):
            self.send("grant",id=key,version="1",knowledge="1",dot="1")
        with patch.object(cabinet,"today",return_value="2026-12-29"):
            with self.assertRaisesRegex(studio.Issue,"object_denied"):
                self.send("grant",id=key,version="2",knowledge="1",codex="1")
            self.assertEqual(len(self.records[key]),2)
            self.assertEqual(self.send("grant",id=key,version="2",dot="1")["grants"],["dot"])
            self.assertEqual(self.send("grant",id=key,version="3")["grants"],[])
