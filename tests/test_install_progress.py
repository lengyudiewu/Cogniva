"""Offline installation through the real component pool, event file and login formatter."""
import io
import json
import os
from pathlib import Path
import secrets
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import install
from ops import install_view


class Progress(unittest.TestCase):
    def setUp(self):
        self.root=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path=self.root/"progress"
        self.enterContext(patch.dict(os.environ,COGNIVA_PROGRESS=str(self.path),COGNIVA_LANG="zh",
                                     SITE_DOMAIN="",COGNIVA_ELAPSED="",COGNIVA_REASON=""))
        self.enterContext(patch.multiple(install,ROOT=self.root,project="preview",origin="https://example.test",
                                       instance=self.root/"instance",create=True))
        self.enterContext(patch.object(install,"log"))

    def read(self):
        return json.loads(self.path.read_text("utf8"))

    def test_parallel_transition(self):
        images=[line.split("image: ",1)[1] for line in (Path(install.__file__).parent/"compose.yaml")
                .read_text("utf8").splitlines() if line.strip().startswith("image: ")]
        (self.root/".local"/"preview").mkdir(parents=True)
        preparing=threading.Event()
        deployed=threading.Event()
        events=[]
        original=install.progress
        def emit(*args,**kwargs):
            original(*args,**kwargs)
            event=self.read()
            events.append(event)
            if event["step"]==6:
                deployed.set()
        def dc(*args,**kwargs):
            if "config" in args:
                return "\n".join(images)
            if "stdin" in kwargs:
                preparing.set()
                self.assertTrue(deployed.wait(5))
                self.assertIn("数据库",self.read()["note"])
        def model(update,workers,status):
            self.assertTrue(preparing.wait(5))
            status("retrying")
            update(2<<20,8<<20,1<<20)
            update(8<<20,8<<20,1<<20)
        state=dict(web=True,database=True,paperclip=True,openviking=True,openbao=True)
        with patch.multiple(install,progress=emit,dc=dc,model=model,private_dir=lambda d:None,
                            remember_instance=lambda:None,credentials=lambda:("",None),check=lambda:state,
                            image_asset=lambda *args:"cached"):
            install.install()
        steps=[event["step"] for event in events]
        self.assertEqual(sorted(steps),steps)
        self.assertEqual(set(steps),{5,6,7,8})
        self.assertFalse(self.path.with_suffix(".next").exists())
        deployment=[event["rows"] for event in events if event["step"]==6]
        self.assertTrue(all(len(rows)==7 for rows in deployment))
        self.assertTrue(all(row["state"]=="done" for row in deployment[-1]))
        setup=[[row["state"] for row in e["rows"]] for e in events if e["step"]==7]
        self.assertEqual(setup,[["starting","waiting"],["done","starting"],["done","done"]])
        downloads=[event["rows"] for event in events if event["step"]==5 and event["rows"]]
        self.assertTrue(all(len(rows)==8 for rows in downloads))
        self.assertTrue(any(rows[-1]["state"]=="retrying" for rows in downloads))
        row=next(rows[-1] for rows in downloads if rows[-1].get("pct")==25)
        self.assertEqual((row["speed"],row["eta"]),(1<<20,6))
        self.assertLessEqual(row["updated"],install.time.monotonic())
        self.assertTrue(all(r["state"]=="ready" for r in self.read()["rows"]))
        for event in events:
            for width in (36,80):
                self.assertLessEqual(len(install_view.render(event,20,"zh",width)),24)

    def test_deployment_failure_survives_late_download(self):
        released=threading.Event()
        def fail(*args,**kwargs):
            event=self.read()
            self.assertEqual(event["step"],5)
            self.assertIn("数据库","".join(install_view.render(event,1)))
            released.set()
            raise RuntimeError("prepare failed")
        def model(*args):
            self.assertTrue(released.wait(3))
            return "cached"
        with patch.multiple(install,dc=fail,credentials=lambda:("",None),private_dir=lambda d:None,
                            image_asset=lambda *args:"cached",model=model),self.assertRaisesRegex(RuntimeError,"prepare failed"):
            install.prepare_services(["python:fixture"],True)
        event=self.read()
        self.assertEqual(event["step"],6)
        self.assertIn({"name":"数据库","state":"failed"},event["rows"])

    def test_existing_volume_loss_stops_before_compose(self):
        marker=self.root/".local"/"preview"/"installed"
        marker.parent.mkdir(parents=True)
        marker.write_text("3")
        (self.root/".release").touch()
        for missing in ("site","tls"):
            volumes="accounts bao seal recovery archive paper link hermes feed ingest site tls"
            present="\n".join("preview_"+v for v in volumes.split() if v!=missing)
            with patch.multiple(install,create=True,saved=dict(origin=install.origin,httpPort=80,httpsPort=443)), \
                 patch.object(install,"run",return_value=present),patch.object(install,"dc",side_effect=AssertionError), \
                 self.assertRaisesRegex(RuntimeError,missing):
                install.install()

    def test_edge_volume_ownership_and_local_upgrade(self):
        marker=self.root/".local"/"preview"/"installed"
        marker.parent.mkdir(parents=True)
        marker.write_text("3")
        (self.root/".release").touch()
        names="accounts bao seal recovery archive paper link hermes feed ingest site tls"
        present="\n".join("preview_"+v for v in names.split())
        for owner,previous,stop in [("other",True,True),("preview",True,False),("other",False,False)]:
            with self.subTest(owner=owner,previous=previous):
                labels=json.dumps({"com.docker.compose.project":owner,"com.docker.compose.volume":"site"})
                with patch.multiple(install,create=True,saved=dict(origin=install.origin if previous else "",httpPort=80)), \
                     patch.object(install,"run",side_effect=[present,labels+'\n'+labels.replace("site","tls")]), \
                     patch.object(install,"dc",side_effect=RuntimeError("reached compose")), \
                     self.assertRaisesRegex(RuntimeError,"site" if stop else "reached compose"):
                    install.install()

    def test_preview12_missing_public_volume_without_saved_ports(self):
        marker=self.root/".local"/"preview"/"installed"
        marker.parent.mkdir(parents=True)
        marker.write_text("3")
        (self.root/".release").write_text("v0.3.0-preview.12 example.test")
        for missing in ("site","tls"):
            names="accounts bao seal recovery archive paper link hermes feed ingest site tls"
            present="\n".join("preview_"+v for v in names.split() if v!=missing)
            with patch.multiple(install,create=True,saved=dict(project="preview",port="18231",origin=install.origin)), \
                 patch.dict(os.environ,COGNIVA_EXISTING_EDGE="0"),patch.object(install,"run",return_value=present), \
                 patch.object(install,"dc",side_effect=AssertionError),self.assertRaisesRegex(RuntimeError,missing):
                install.install()

    def test_preview2_requires_tls_but_did_not_have_site(self):
        marker=self.root/".local"/"preview"/"installed"
        marker.parent.mkdir(parents=True)
        marker.write_text("2")
        release=self.root/".release"
        release.write_text("candidate example.test")
        (self.root/".local/upgrade-source.json").write_text(json.dumps(dict(
            version="v0.3.0-preview.2",after=install.hashlib.sha256(release.read_bytes()).hexdigest())))
        present="\n".join("preview_"+v for v in "accounts bao seal recovery archive paper link hermes".split())
        with patch.multiple(install,create=True,saved=dict(origin=install.origin)), \
             patch.object(install,"run",side_effect=[present,present+"\npreview_tls","{}"]), \
             patch.object(install,"dc",side_effect=RuntimeError("reached compose")):
            with self.assertRaisesRegex(RuntimeError,"tls"):install.install()
            with self.assertRaisesRegex(RuntimeError,"reached compose"):install.install()

    def test_timeout_keeps_board_pending_and_missing_services(self):
        with patch.object(install,"check",return_value={"paperclip":True}),self.assertRaises(RuntimeError):
            install.ready(0,initialize_board=True)
        rows=self.read()["rows"]
        self.assertEqual(len(rows),5)
        self.assertEqual(rows[-1],dict(name="Paperclip",state="awaiting_init"))
        for lang,expected in (("zh","待初始化"),("en","Awaiting setup")):
            self.assertIn(expected," ".join(install_view.render(self.read(),60,lang,width=40)))
        self.assertTrue(all(r["state"]=="failed" for r in rows[:-1]))

    def test_board_failure_not_all_green(self):
        self.root.joinpath("instance").touch()
        state=dict(web=True,database=True,paperclip=True,openviking=True,openbao=True)
        with patch.multiple(install,check=lambda:state,prepare_services=lambda *a:None), \
             patch.object(install,"dc",side_effect=["python:fixture",RuntimeError("board")]),self.assertRaisesRegex(RuntimeError,"board"):
            install.install()
        self.assertIn({"name":"Paperclip","state":"failed"},self.read()["rows"])

    def test_checksum_reports_real_bytes(self):
        data=self.root/"fixture"
        data.write_bytes(b"x"*(2<<20))
        seen=[]
        def collect(state,detail,**metrics):
            seen.append((state,detail,metrics["pct"]))
        expected=install.download.digest(data)
        self.assertEqual(install.download.digest(data,install.verification(collect)),expected)
        self.assertEqual([s[2] for s in seen],[0,50,100])
        self.assertEqual(seen[1],("verifying","1.0 / 2.0 MiB",50))

    def test_native_layers(self):
        rows=[]
        with patch.object(install.subprocess,"Popen") as popen, patch.object(sys,"stdout",io.StringIO()):
            child=popen.return_value.__enter__.return_value
            child.stdout=["aaaaaaaa: Already exists","bbbbbbbb: Downloading 1MB/4MB",
                          "bbbbbbbb: Retrying in 1 second","bbbbbbbb: Extracting","bbbbbbbb: Pull complete"]
            child.wait.return_value=0
            downloads=install.Downloads(["test"])
            def collect(image,update,status,workers):
                def record(*args,**kwargs):
                    status(*args,**kwargs)
                    rows.append(self.read()["rows"][0])
                install.pull_image(image,record)
            with patch.object(install,"image_asset",collect):
                downloads.acquire("test",2)
        self.assertEqual(rows[0]["layers"],[1,1])
        self.assertEqual(rows[1]["layers"],[1,2])
        self.assertEqual(rows[1]["detail"],"1MB/4MB")
        self.assertEqual(rows[2]["state"],"retrying")
        self.assertEqual(rows[3]["state"],"extracting")
        self.assertEqual(rows[4]["layers"],[2,2])
        self.assertEqual(rows[4]["detail"],"")
        self.assertTrue(all("pct" not in row and "updated" in row for row in rows))

    def test_failure_and_recovery(self):
        with patch.object(install,"check",return_value={"web":False}),self.assertRaises(RuntimeError):
            install.ready(0)
        self.assertEqual(self.read()["rows"][0]["state"],"failed")
        with patch.object(install,"check",return_value=dict(web=True,database=True,paperclip=True,
                                                         openbao=True,openviking=True)):
            install.ready(0)
        self.assertTrue(all(r["state"]=="ready" for r in self.read()["rows"]))

    def test_expired_or_unreadable_retry_time_is_not_displayed(self):
        for lang in ("zh","en"):
            for time in ("2001-01-01 00:00:00 UTC","not a date",""):
                output=install_view.finish(None,"http://example.test","admin","","limit",lang,time)
                self.assertIn("HTTP",output[0])
                if time:self.assertNotIn(time,output[0])

    def test_completion_and_manual_login(self):
        (self.root/".release").touch()
        folder=self.root/".local"/"preview"
        folder.mkdir(parents=True)
        secret=secrets.token_urlsafe(20)
        (folder/"首次登录.txt").write_text(secret,"utf8")
        for lang in ("zh","en"):
            for tty,initial,duration in [(True,True,"353"),(False,True,"353"),(True,False,"")]:
                output=io.StringIO()
                with patch.object(install,"current_address",return_value="http://example.test:8090"), \
                     patch.object(sys,"stdout",output),patch.object(output,"isatty",return_value=tty), \
                     patch.object(install,"dc",return_value="initial" if initial else "configured") as dc, \
                     patch.dict(os.environ,COGNIVA_LANG=lang,COGNIVA_REASON="limit",COGNIVA_RETRY_UTC="2099-01-01 02:00:00 UTC",COGNIVA_ELAPSED=duration):
                    install.login_info()
                text=output.getvalue()
                self.assertEqual(secret in text,tty and initial)
                self.assertEqual(dc.called,tty)
                self.assertEqual("05:53" in text,bool(duration))
                self.assertIn("2099-01-01 02:00:00 UTC",text)
                self.assertEqual(text.count("上限" if lang=="zh" else "rate limit"),1)
                self.assertEqual("访问地址" in text,lang=="zh")
                self.assertEqual("Access URL" in text,lang=="en")
                self.assertFalse(self.path.exists())
