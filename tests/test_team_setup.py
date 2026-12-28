"""Synthetic installation and upgrade cases. Never open real recovery or account files."""
import json, sqlite3, sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"ops"))
import board, cloud, team_setup

class Setup(unittest.TestCase):
    def setUp(self):
        self.state=dict(company="co",agent="cx",team={"hermes":"h","hermes-key":"k","gateway-dot":"g","token-dot":"t",
                       "connection-dot":"connection"})
        self.enterContext(patch.object(team_setup,"ROLES",("dot",)))
        self.enterContext(patch.object(team_setup,"vault"))
        self.details={}
        self.enterContext(patch.object(team_setup,"write",side_effect=lambda name,item:self.details.update(item)))
        self.posts=[]
    def test_connected_runner_does_not_authorize_tools_on_upgrade(self):
        db=sqlite3.connect(":memory:")
        db.execute("CREATE TABLE external_members(kind,agent)")
        db.execute("INSERT INTO external_members VALUES('dot','legacy')")
        self.addCleanup(db.close)
        def api(path,body=None):
            if path.endswith("/catalog/refresh"):
                return dict(catalog=[dict(id=i,entryKind="tool",name=t["name"]) for i,t in enumerate(team_setup.catalog("dot"))])
            if path.endswith("-binding"):return dict(binding=dict(connected=True))
            if path.endswith("/finish"):
                self.posts.append(body)
                return dict(profile=dict(defaultAction="deny",id="pid"))
            raise AssertionError(path)
        with patch.object(sqlite3,"connect",return_value=db):
            team_setup.setup(api,self.state,lambda:None)
        self.assertEqual(self.posts[0]["access"]["agentIds"],[])
        self.assertEqual(self.details["company"],"co")
    def test_missing_upgrade_marker_does_not_restore_removed_tool(self):
        self.state["team"]["profile-dot"]="pid"
        tools=[dict(name=t["name"],id=t["name"],entryKind="tool") for t in team_setup.catalog("dot")]
        entries=[dict(connectionId="connection",applicationId="app",selectorType="catalog_entry",
                     catalogEntryId=t["name"],effect="include") for t in tools if t["name"]!="notebook_save"]
        def api(path,body=None):
            if path.endswith("/catalog/refresh"):return dict(catalog=tools)
            if path.endswith("/profiles"):return dict(profiles=[dict(id="pid",defaultAction="deny",entries=entries,
                metadata=dict(connectionId="connection"))])
            self.posts.append(path)
        team_setup.setup(api,self.state,lambda:None)
        self.assertFalse(self.posts)
        self.assertNotEqual(self.state["team"].get("notebook-v1-dot"),"extended")
    def test_missing_token_receipt_blocks_second_creation(self):
        self.state["team"].pop("hermes-key")
        def api(path,data=None):
            self.posts.append(path)
            raise TimeoutError()
        for _ in range(2):
            with self.assertRaises((TimeoutError,RuntimeError)):team_setup.setup(api,self.state,lambda:None)
        self.assertEqual(self.posts,["agents/h/keys"])
    def test_existing_installation_cannot_fall_back_to_signup(self):
        root=Path(self.enterContext(tempfile.TemporaryDirectory()))
        known=root/"board.json"
        known.write_text(json.dumps(dict(ready=True,email="test@example.invalid",password="not-real",company="co",owner=True)))
        def api(path,data):
            self.posts.append(path)
            raise HTTPError("https://example.invalid",401,"fixture",{},None)
        with patch.object(board,"Path",return_value=known),patch.object(board.os,"umask"),patch.object(board,"call",side_effect=api):
            with self.assertRaises((SystemExit,HTTPError)):board.setup()
        self.assertEqual(self.posts,["auth/sign-in/email"])
    def test_refresh_uses_existing_account_only(self):
        root=Path(self.enterContext(tempfile.TemporaryDirectory()))
        known=root/"board.json"
        known.write_text(json.dumps(dict(ready=True,email="test@example.invalid",password="not-real",company="co",owner=True)))
        def api(path,data):
            self.posts.append(path)
            return dict(user=dict(id="fixture"))
        with patch.object(board,"Path",return_value=known),patch.object(board.os,"umask"),patch.object(board,"call",side_effect=api), \
             patch.object(cloud,"operator_session") as refresh:
            board.setup(refresh=True)
        self.assertEqual(self.posts,["auth/sign-in/email"])
        refresh.assert_called_once_with(board.jar,"co")

    def test_interrupted_first_login_resumes_before_signup_but_never_repeats_unknown_signup(self):
        root=Path(self.enterContext(tempfile.TemporaryDirectory()))
        record=root/"board.json"
        responses=[503,401,401,200]
        def api(path,data):
            self.posts.append(path)
            if path=="auth/sign-in/email":
                status=responses.pop(0)
                if status==200:return dict(user=dict(id="owner"))
                raise HTTPError("https://example.invalid",status,"fixture",{},None)
            if path=="auth/sign-up/email":raise TimeoutError()
            if path=="bootstrap/claim":raise RuntimeError("reached claim")
            raise AssertionError(path)
        with patch.object(board,"Path",return_value=record),patch.object(board.os,"umask"),patch.object(board,"call",side_effect=api):
            with self.assertRaises(HTTPError):board.setup()
            with self.assertRaises(TimeoutError):board.setup()
            with self.assertRaises(HTTPError):board.setup()
            with self.assertRaisesRegex(RuntimeError,"reached claim"):board.setup()
        self.assertEqual(self.posts.count("auth/sign-up/email"),1)
        self.assertEqual(self.posts[-1],"bootstrap/claim")
