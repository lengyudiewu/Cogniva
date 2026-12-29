"""Exercise saved scope -> runner job -> generated owner profiles -> revision receipt."""
import itertools
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import Mock,patch

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/"ops")]
import engine,studio


class AssistantOptions(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.executescript("CREATE TABLE owner(zone,step);INSERT INTO owner VALUES('UTC','home');")
        studio.dbinit(self.db)
        self.cfg=dict(rev="old",active=True,profile=dict(name="Test",call="",style=""),
                      model=dict(id="main",url="https://model.invalid",ref="main"),
                      routes=dict(background_review=dict(id="reviewer",url="https://review.invalid",ref="extra")),
                      learning=["codex"],autoLearning="existing",recall=[])
        studio.save(self.db,self.cfg)
        self.home=Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.home/".cogniva-installed").touch()
        self.files={"internal.json":"fixture"}
        self.child=Mock()
        self.enterContext(patch.multiple(studio,write=self.files.__setitem__,read=self.files.get,gateway=Mock(return_value={"ok":True})))
        self.enterContext(patch.multiple(engine,home=self.home,owned=lambda p:p,workbench_key=lambda:"sample",
            team_key=lambda k:"sample",read=self.files.get,write=self.files.__setitem__,child=self.child,
            desktop_tools=lambda:{},hermes_helper=Mock(return_value={}),catalog={"fixture":{}},option_cache={},
            revision=None,proc=None,runtime_env={},model_env={},
            vault=lambda key,role:dict(token="sample",path="/fixture") if key=="gateway-hermes" else "dummy"))
        self.enterContext(patch.object(engine.os,"fchown",create=True))

    def save(self,compression="personal",review="workbench",step="home",**extra):
        old=studio.config(self.db).get("assistantOptions",dict(compression="both",review="both"))
        data=dict(compression=compression,review=review,previous=old["compression"]+","+old["review"])
        return studio.handle(self.db,{"step":step},"assistant-options",{**data,**extra})

    def apply(self):
        job=self.files["job.json"]
        engine.revision=job["rev"]
        engine.apply(job)
        def profile(folder):
            return json.loads((self.home/folder/"config.yaml").read_text(encoding="utf8"))
        return profile("."),profile("profiles/workbench"),profile("profiles/team")

    def test_independent_owner_personalization(self):
        def update(**fields):
            studio.handle(self.db,{"step":"home"},"profile",
                          dict(name="Leaf",call="River",style="Personal-only",**fields))
            self.apply()
            def soul(folder):
                return (self.home/folder/"SOUL.md").read_text("utf8")
            personal,work,team=map(soul,(".","profiles/workbench","profiles/team"))
            for text in (personal,work):
                self.assertIn("River",text)
            for marker in ("Leaf","Personal-only"):
                self.assertIn(marker,personal)
                self.assertNotIn(marker,work)
            for marker in ("Orbit","Work-only"):
                self.assertNotIn(marker,personal)
            for marker in ("Leaf","Orbit","River","Personal-only","Work-only"):
                self.assertNotIn(marker,team)
            self.assertIn("managing Cogniva",work)
            self.assertIn("workspace_status",work)
            return work
        self.assertIn("concise and professional",update())
        work=update(workName="Orbit",workStyle="Work-only")
        self.assertIn("Orbit",work)
        self.assertIn("Work-only",work)
        self.assertEqual(update(),work)  # Older clients omit workspace preferences.
        self.assertIn("concise and professional",update(workStyle=" "))
        with self.assertRaises(studio.Issue):
            update(workStyle="x"*1601)

    def test_native_scopes_and_restore(self):
        studio.activate(self.db,self.cfg)
        baseline=self.apply()
        for profile in baseline[:2]:
            self.assertTrue(profile["compression"]["enabled"])
            self.assertTrue(profile["auxiliary"]["background_review"]["enabled"])
        for compression,review in itertools.product(("off","personal","workbench","both"),repeat=2):
            with self.subTest(compression=compression,review=review):
                result=self.save(compression,review)
                stored=studio.config(self.db)
                self.assertEqual(stored["autoLearning"],"existing")
                self.assertEqual(stored["routes"],self.cfg["routes"])
                self.assertNotIn("autoLearning",self.files["job.json"])
                self.assertFalse(studio.report(stored)["online"])
                personal,workbench,team=self.apply()
                for name,profile in (("personal",personal),("workbench",workbench)):
                    self.assertIs(profile["compression"]["enabled"],compression in ("both",name))
                    task=profile["auxiliary"]["background_review"]
                    self.assertIs(task["enabled"],review in ("both",name))
                    self.assertEqual(task["model"],"reviewer")
                    self.assertNotIn("dummy",json.dumps(profile))
                self.assertEqual(team,baseline[2])
                self.assertFalse(team["auxiliary"]["background_review"]["enabled"])
                status=studio.report(stored)
                self.assertTrue(status["online"])
                self.assertEqual(status["rev"],result["rev"])
                self.assertEqual(status["assistantOptions"],result["assistantOptions"])
                self.assertNotIn("dummy",json.dumps(status))
        self.assertEqual((personal,workbench,team),baseline)

    def test_restart_rebuilds_owner_files_without_broadening_tools(self):
        studio.activate(self.db,self.cfg)
        baseline=self.apply()
        settings=self.save("workbench","off")
        first=self.apply()
        for old,new in zip(baseline,first):
            for key in ("mcp_servers","platforms","platform_toolsets","tools","skills","curator","memory"):
                self.assertEqual(old.get(key),new.get(key))
        self.files.clear()
        self.files["internal.json"]="fixture"
        studio.handle(self.db,{"step":"home"},"restart",{})
        self.assertNotEqual(self.files["job.json"]["rev"],settings["rev"])
        self.assertEqual(self.apply(),first)
        self.assertEqual(self.files["status.json"]["assistantOptions"],settings["assistantOptions"])
        self.save("both","both")
        self.assertEqual(self.apply(),baseline)

    def test_stale_busy_inactive_and_unknown_inputs(self):
        for args in (dict(step="profile"),dict(compression="team"),dict(review="true"),
                     dict(tools="all"),dict(previous="off,off")):
            with self.assertRaises(studio.Issue):self.save(**args)
        with patch.object(studio,"busy",{"reply"}),self.assertRaisesRegex(studio.Issue,"api.wait_reply"):
            self.save()
        self.assertEqual(studio.config(self.db),self.cfg)
        for changes in (dict(active=False),dict(model=None),dict(profile=None)):
            studio.save(self.db,{**self.cfg,**changes})
            with self.assertRaises(studio.Issue):self.save()
        self.assertNotIn("job.json",self.files)

    def test_no_restart_on_identical_save_or_retry(self):
        self.assertEqual(self.save("both","both")["rev"],"old")
        self.assertNotIn("job.json",self.files)
        result=self.save()
        self.assertEqual(self.save(previous="both,both"),result)
        with self.assertRaisesRegex(studio.Issue,"api.options_changed"):
            self.save("both","off",previous="both,both")
        self.assertEqual(self.files["job.json"]["rev"],result["rev"])

    def test_readback_mismatch_never_reports_ready(self):
        self.save()
        with patch.object(engine,"read_owner_options",return_value=dict(compression="both",review="both")):
            with self.assertRaisesRegex(ValueError,"assistant settings mismatch"):
                self.apply()
        self.child.assert_not_called()
        self.assertNotIn("assistantOptions",self.files["status.json"])
        self.apply()
        with patch.object(studio,"gateway",side_effect=[{"ok":True},OSError()]):
            self.assertFalse(studio.report(studio.config(self.db))["online"])
