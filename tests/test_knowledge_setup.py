"""Offline installation through provision(), using virtual time and synthetic ACL snapshots."""
import json
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
from urllib.error import HTTPError

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"ops"))
import knowledge_setup as setup

ROOT=[dict(principal="user:*",level="manage")]
OWNER=[dict(principal="user:owner",level="manage")]
DIRS=[setup.LIBRARY,setup.INBOX,setup.COMPILED]+[setup.INBOX+"/"+u for u in setup.AGENTS]

def parent(uri):
    return OWNER if uri.startswith(setup.INBOX+"/") else ROOT

def expected(uri):
    if parent(uri)==ROOT:return OWNER
    return OWNER+[dict(principal="user:"+uri.split("/")[-1],level="write")]

def snapshot(uri,pending=False):
    direct=[] if pending else expected(uri)[::-1]
    return dict(uri=uri,acl_mode="inherit" if pending else "restricted",
                direct_entries=direct,inherited_entries=parent(uri),
                effective_entries=parent(uri) if pending else direct)

class Installation(unittest.TestCase):
    def setUp(self):
        self.now=0.0
        self.created={}
        self.lag={}
        self.events=[]
        self.is_dir=True
        self.reply=lambda uri: snapshot(uri,self.now-self.created[uri]<self.lag.get(uri,0))
        self.marker=self.enterContext(patch("locker.read",return_value=None))
        self.done=Mock()
        self.enterContext(patch.multiple(setup,ready=lambda:None,request=self.admin,
            Path=lambda _:SimpleNamespace(read_text=lambda:json.dumps(dict(server=dict(root_api_key="fixture")))),
            Client=self.client,write=self.done,vault=Mock(side_effect=AssertionError("unexpected vault")),
            time=SimpleNamespace(monotonic=lambda:self.now,sleep=self.sleep)))

    def sleep(self,seconds):
        self.assertGreater(seconds,0)
        self.now+=seconds
        self.assertLess(self.now,125)

    def admin(self,key,user,path,data,**kw):
        self.assertIsNone(data)
        return {"result":{"admin/accounts":[dict(account_id=setup.ACCOUNT)],
            "admin/accounts/cogniva/configuration":dict(settings=dict(acl=dict(enabled=True))),
            "admin/accounts/cogniva/users":[dict(user_id=u) for u in setup.READERS]}[path]}

    def client(self,user="owner"):
        def call(path,data=None,*,uri=None,**kwargs):
            if path=="fs/stat" and uri=="viking://user/"+user:return {}
            self.assertEqual(user,"owner")
            if path=="fs/stat":
                if uri not in self.created:raise HTTPError("",404,"missing",None,None)
                return dict(isDir=self.is_dir,uri=uri)
            if path=="fs/mkdir":
                uri=data["uri"]
                self.assertNotIn(uri,self.created)
                self.assertEqual(data["acl"],dict(acl_mode="restricted",entries=expected(uri)))
                self.events.append(("mkdir",uri))
                self.created[uri]=self.now
                return {}
            self.assertEqual(path,"acl")
            self.assertIsNone(data)
            self.events.append(("acl",uri))
            return self.reply(uri)
        return call

    def test_delayed_root_and_child_then_immediate_existing_restart(self):
        self.lag={setup.LIBRARY:6.4,setup.INBOX:1.3,DIRS[3]:11.2}
        setup.provision()
        self.assertEqual(list(self.created),DIRS)
        self.assertGreaterEqual(self.created[setup.INBOX],6.4)
        self.assertGreaterEqual(self.created[DIRS[4]]-self.created[DIRS[3]],11.2)
        self.assertLess(self.now,22)
        self.done.assert_called_once_with("knowledge-ready.json",dict(version=1))
        self.events.clear()
        start=self.now
        setup.provision()
        self.assertEqual(self.now,start)
        self.assertEqual(self.events,[("acl",uri) for uri in DIRS])

    def test_existing_first_only_resume_without_writes_to_it(self):
        self.created[setup.LIBRARY]=-20
        setup.provision()
        self.assertEqual(self.now,0)
        self.assertEqual([u for k,u in self.events if k=="mkdir"],DIRS[1:])
        self.done.assert_called_once()

    def test_existing_file_cannot_become_a_directory(self):
        self.created[setup.LIBRARY]=0
        self.is_dir=False
        with self.assertRaises(RuntimeError):setup.provision()
        self.assertFalse(self.events)
        self.done.assert_not_called()

    def test_deadline_includes_read_latency(self):
        def slow(uri):
            if self.now<59:return snapshot(uri,True)
            self.now+=2
            return snapshot(uri)
        self.reply=slow
        with self.assertRaisesRegex(RuntimeError,"timeout"):setup.provision()
        self.assertEqual(list(self.created),[setup.LIBRARY])
        self.done.assert_not_called()

    def test_existing_inherited_stops_immediately(self):
        self.created[setup.LIBRARY]=0
        self.reply=lambda uri:snapshot(uri,True)
        with self.assertRaises(RuntimeError):setup.provision()
        self.assertEqual(self.events,[("acl",setup.LIBRARY)])
        self.assertEqual(self.now,0)
        self.done.assert_not_called()

    def test_unexpected_permissions_never_progress(self):
        for changes in (dict(effective_entries=OWNER+ROOT),dict(direct_entries=OWNER+ROOT),
                        dict(acl_mode="none"),dict(effective_entries=[]),
                        dict(acl_mode="inherit",direct_entries=[],inherited_entries=OWNER),
                        dict(uri=setup.COMPILED),dict(effective_entries=OWNER*2)):
            with self.subTest(changes=changes):
                self.created.clear()
                self.reply=lambda uri:dict(snapshot(uri),**changes)
                with self.assertRaises(RuntimeError):setup.provision()
                self.assertEqual(list(self.created),[setup.LIBRARY])
                self.assertEqual(self.now,0)
                self.done.assert_not_called()

    def test_wrong_member_or_grant_and_wrong_parent_are_not_pending(self):
        uri=DIRS[3]
        for wrong in (OWNER*2,OWNER+[dict(principal="user:codex",level="write")],
                      OWNER+[dict(principal="user:hermes",level="manage")]):
            self.created.clear()
            self.reply=lambda u:dict(snapshot(u),direct_entries=wrong,effective_entries=wrong) if u==uri else snapshot(u)
            with self.assertRaises(RuntimeError):setup.provision()
            self.assertEqual(list(self.created),DIRS[:4])
            self.assertEqual(self.now,0)
        self.created.clear()
        self.reply=lambda u:dict(snapshot(u,True),inherited_entries=ROOT,effective_entries=ROOT) if u==uri else snapshot(u)
        with self.assertRaises(RuntimeError):setup.provision()
        self.assertEqual(self.now,0)
        self.done.assert_not_called()

    def test_pending_is_bounded_and_late_visibility_can_resume(self):
        self.lag[setup.LIBRARY]=75
        with self.assertRaisesRegex(RuntimeError,"library"):setup.provision()
        self.assertAlmostEqual(self.now,60)
        self.assertLess(len(self.events),80)
        self.assertEqual(list(self.created),[setup.LIBRARY])
        self.done.assert_not_called()
        self.now=76
        setup.provision()
        self.assertEqual(self.now,76)
        self.done.assert_called_once()

    def test_failed_recheck_invalidates_old_ready_marker_before_probing(self):
        self.marker.return_value=dict(version=1)
        self.reply=Mock(side_effect=HTTPError("",403,"denied",None,None))
        with self.assertRaises(HTTPError):setup.provision()
        self.done.assert_called_once_with("knowledge-ready.json",False)

    def test_read_error_propagates_without_retry_or_readiness(self):
        self.reply=Mock(side_effect=HTTPError("",403,"denied",None,None))
        with self.assertRaises(HTTPError):setup.provision()
        self.reply.assert_called_once_with(setup.LIBRARY)
        self.assertEqual(self.now,0)
        self.done.assert_not_called()

if __name__=="__main__":unittest.main()
