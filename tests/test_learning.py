"""Offline gateway tests. Only the OV transport and fixture identities are substituted."""
import hashlib
import json
import re
import sqlite3
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.error import HTTPError

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/"ops")]
import archive, engine, knowledge, studio, team, viking


def error(code):
    return HTTPError("",code,"fixture",None,None)


class Store:
    def __init__(self):
        self.docs={}
        self.sessions={}
        self.grants={}
        self.tags={}
        self.acl_writes=[]
        self.duplicate_code=409
        self.after_batch=None
        self.commits=0
        self.generation=0

    def client(self,user="owner"):
        store=self
        class Native:
            def read(self,uri):
                if not store.can_read(user,uri):raise error(403)
                return store.docs[uri]

            def __call__(self,path,body=None,**kw):
                if path=="acl":
                    assert user=="owner" and kw["method"]=="PUT"
                    store.acl_writes.append(body["uri"])
                    store.grants[body["uri"]]=body["entries"]
                    return dict(acl_mode="restricted",effective_entries=body["entries"])
                if path=="content/read":
                    return self.read(kw["uri"])
                if path=="fs/attrs":
                    self.read(kw["uri"])
                    return dict(attrs=dict(tags=store.tags.get(kw["uri"],[])))
                if path=="content/write":
                    uri=re.sub(r"\s+","_",body["uri"])  # pinned OV storage path
                    assert uri.startswith(viking.INBOX+"/"+user+"/") and body["mode"]=="create"
                    assert "by="+user in body["tags"]
                    if uri in store.docs:raise error(store.duplicate_code)
                    store.tags[uri]=body["tags"]
                    if body["processing_mode"]!="vectors_only":store.generation+=1
                    store.docs[uri]=body["content"]
                    return dict(uri=uri)
                if path=="search/find":
                    return dict(memories=[dict(uri=u) for u in store.docs])  # include stale and foreign hits
                if path.startswith("skills/"):
                    return dict(content=self.read(kw["target_uri"]+"/"+path.split("/")[1]+"/SKILL.md"))
                if path=="sessions":
                    key=user,body["session_id"]
                    assert key not in store.sessions
                    assert not any(body["auto_commit_policy"].values())
                    assert body["memory_policy"]["peer"]==dict(enabled=False)
                    store.sessions[key]=dict(commit_count=0,messages=[],message_count=0)
                    return {}
                root,sid,*rest=path.split("/")
                assert root=="sessions"
                if (user,sid) not in store.sessions:raise error(404)
                row=store.sessions[user,sid]
                if not rest or rest==["context"]:return row
                if rest==["messages","batch"]:
                    for m in body["messages"]:
                        parts=m.get("parts") or [dict(type="text",text=m["content"])]
                        row["messages"].append(dict(role=m["role"],parts=parts))
                    row["message_count"]=len(row["messages"])
                    if store.after_batch:store.after_batch()
                    return {}
                assert rest==["commit"]
                store.commits+=1
                row["commit_count"]+=1
                return dict(status="accepted",task_id="native-"+sid)
        return Native()

    def can_read(self,user,uri):
        return uri in self.docs and (uri.startswith("viking://user/"+user+"/") or
            self.grants.get(uri)==viking.SHARED["entries"])


class Learning(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        studio.dbinit(self.db)
        import desktop
        desktop.init(self.db)
        self.store=Store()
        self.enterContext(patch.object(knowledge,"Client",side_effect=self.store.client))
        route=dict(id="swatches",ref="fixture",url="https://fiction.invalid")
        self.cfg=dict(model=route,knowledge=route,learning=list(viking.AGENTS))
        self.save()
        self.task=dict(reference="sample-12",task="Check two swatches")
        self.result=dict(self.task,result="Only paper receipts have printed codes.")

    def save(self):
        studio.save(self.db,self.cfg)
        self.db.commit()

    def call(self,role,name,**args):
        return team.execute(self.db,role,name,args)

    def test_trigger_pause_and_resume_after_batch(self):
        prior="viking://user/codex/memories/experiences/print.md"
        self.store.docs[prior]="Check printed code."
        for _ in range(2):
            rec=self.call("codex","experience_apply",uri=prior,**self.task)
        key="codex",rec["session"]
        self.assertEqual(self.store.sessions[key]["message_count"],2)
        def revoke():
            self.cfg["learning"].remove("codex")
            self.save()
        self.store.after_batch=revoke
        self.assertEqual(self.call("codex","task_outcome",**self.result),dict(enabled=False))
        self.assertEqual(self.store.commits,0)
        self.assertEqual(self.call("codex","learning_read",uri=prior),dict(enabled=False))
        self.cfg["learning"].append("codex")
        self.save()
        self.assertEqual(self.store.commits,0)
        with self.assertRaises(studio.Issue):
            self.call("codex","task_outcome",**dict(self.result,result="changed"))
        self.assertEqual(self.call("codex","task_outcome",**self.result)["session"],key[1])
        self.assertEqual(self.store.sessions[key]["message_count"],3)
        self.assertEqual(self.call("codex","task_outcome",**self.result)["status"],"already_submitted")
        self.assertEqual(self.store.commits,1)

    def test_model_grant_revocation_and_change(self):
        self.cfg["knowledge"]=dict(id="swatches",cabinet="fixture")
        self.save()
        with patch("cabinet.model_binding",side_effect=studio.Issue("revoked")) as grant:
            self.assertEqual(self.call("dot","task_outcome",**self.result),dict(enabled=False))
            grant.assert_called_once_with(self.db,"fixture","knowledge")
        self.assertFalse(self.store.sessions)
        self.cfg["knowledge"]=self.cfg["model"]
        self.save()
        def switch():
            self.cfg["model"]=self.cfg["knowledge"]=dict(id="else",ref="new",url="https://fiction.invalid")
            self.save()
        self.store.after_batch=switch
        self.assertEqual(self.call("dot","task_outcome",**self.result),dict(enabled=False))
        self.assertEqual(self.store.commits,0)

    def test_automatic_ids_and_same_reference(self):
        sid="f0000000-1000-1000-1000-10000000000a"
        self.db.execute("INSERT INTO desktop(slot,fingerprint) VALUES(1,'fixture')")
        self.db.execute("""INSERT INTO jobs(id,device,origin,kind,thread,issue,number,run,state)
                         VALUES('job','fixture','team','send',?,'issue','F-9','run','done')""",(sid,))
        with patch.object(archive,"path",return_value=Mock(is_file=lambda:True)):
            for role,ref in (("codex",sid),("codex","issue"),("codex","F-9"),("codex","job"),("codex","run"),
                             ("hermes","cogniva-"+"a"*24),("grok","viking://user/grok/sessions/a")):
                self.assertEqual(self.call(role,"task_outcome",**dict(self.result,reference=ref))["status"],"automatic_source")
        self.assertFalse(self.store.sessions)
        self.db.execute("UPDATE desktop SET feed='live'")
        self.db.execute("UPDATE jobs SET state='working',thread=''")
        with patch.object(archive,"active_generation",return_value="live"):
            self.assertEqual(self.call("codex","task_outcome",**dict(self.result,reference="F-9"))["status"],"automatic_source")
        for role in viking.AGENTS:
            self.assertEqual(self.call(role,"task_outcome",**self.result)["status"],"accepted")
            self.assertEqual(self.call(role,"task_outcome",**dict(self.result,result="Retry"))["status"],"already_submitted")
        self.assertEqual(self.store.commits,4)
        self.assertEqual(len({sid for _,sid in self.store.sessions}),4)

    def bind_job(self,index=1,device="desktop-a",number="F-9",origin="team",issue=None):
        self.db.execute("INSERT OR REPLACE INTO desktop(slot,fingerprint,feed) VALUES(1,?,'')",(device,))
        issue=issue or f"10000000-2000-1000-1000-{index:012x}"
        values=dict(id=f"job-{index}",issue=issue,number=number,run=f"run-{index}",thread=f"thread-{index}")
        self.db.execute("""INSERT INTO jobs(id,device,origin,kind,thread,issue,number,run,state)
            VALUES(:id,:device,:origin,'send',:thread,:issue,:number,:run,'working')""",
            dict(values,device=device,origin=origin))
        self.db.commit()
        return values

    def outcome(self,ref):
        return self.call("codex","task_outcome",**dict(self.result,reference=ref))

    def test_one_codex_issue_across_all_five_aliases(self):
        job=self.bind_job()
        old="viking://user/codex/memories/experiences/ink.md"
        self.store.docs[old]="Print with ink."
        read=self.call("codex","experience_apply",**dict(self.task,reference=job["number"],uri=old))
        self.assertEqual(self.outcome(job["issue"])["status"],"accepted")
        for alias in job.values():
            self.assertEqual(self.outcome(alias),dict(status="already_submitted",session=read["session"]))
        self.assertEqual(self.store.commits,1)
        self.assertEqual(len(self.store.sessions),1)

    def test_reused_number_and_device_switch(self):
        first=self.bind_job()
        initial=self.outcome(first["number"])
        other=self.bind_job(2,device="desktop-b")
        for ref in (first["issue"],first["run"],first["id"]):
            with self.assertRaises(studio.Issue):self.outcome(ref)
        next_task=self.outcome(other["number"])
        self.assertNotEqual(initial["session"],next_task["session"])
        self.assertEqual(self.outcome(other["issue"])["status"],"already_submitted")
        self.assertEqual(self.store.commits,2)

    def test_ambiguous_number_or_other_origin_cannot_merge(self):
        first=self.bind_job()
        second=self.bind_job(2)
        with self.assertRaises(studio.Issue):self.outcome("F-9")
        for job in (first,second):
            self.assertEqual(self.outcome(job["issue"])["status"],"accepted")
        self.bind_job(3,number="web",origin="web")
        self.bind_job(4,number="web")
        with self.assertRaises(studio.Issue):self.outcome("web")
        self.assertEqual(self.store.commits,2)

    def test_existing_alias_commit_or_unfinished_read_is_reused(self):
        legacy=self.outcome("F-9")
        first=self.bind_job()
        self.assertEqual(self.outcome(first["run"]),dict(status="already_submitted",session=legacy["session"]))
        uri="viking://user/codex/memories/experiences/ink.md"
        self.store.docs[uri]="Print with ink."
        old=self.call("codex","experience_apply",**dict(self.task,reference="F-10",uri=uri))
        second=self.bind_job(2,number="F-10")
        self.assertEqual(self.outcome(second["id"])["session"],old["session"])
        self.assertEqual(self.store.commits,2)
        self.assertEqual(len(self.store.sessions),2)

    def test_multiple_or_cross_device_legacy_traces_stop(self):
        self.outcome("F-9")
        self.outcome("run-1")
        first=self.bind_job()
        with self.assertRaises(studio.Issue):self.outcome(first["issue"])
        second=self.bind_job(2,device="desktop-b")
        with self.assertRaises(studio.Issue):self.outcome(second["issue"])
        self.assertEqual(self.store.commits,2)

    def test_unconfirmed_lookup_and_repair_before_commit(self):
        job=self.bind_job()
        original=self.store.client("codex")
        def unavailable(path,*args,**kw):
            if path.endswith(knowledge.task_session("codex",job["number"])):raise error(503)
            return original(path,*args,**kw)
        with patch.object(knowledge,"Client",return_value=unavailable):
            with self.assertRaises(HTTPError):self.outcome(job["issue"])
        self.assertFalse(self.store.sessions)
        self.store.after_batch=lambda:self.db.execute("UPDATE desktop SET fingerprint='changed'")
        with self.assertRaises(studio.Issue):self.outcome(job["thread"])
        self.assertEqual(self.store.commits,0)

    def test_legacy_submission_during_new_read_or_batch_preserves_both(self):
        for index,after_read in enumerate((True,False),1):
            job=self.bind_job(index,number=f"F-{index}")
            alias=knowledge.task_session("codex",job["number"])
            def legacy():
                self.store.sessions["codex",alias]=dict(commit_count=1,message_count=0,messages=[])
                self.store.commits+=1
            if after_read:
                uri="viking://user/codex/memories/experiences/ink.md"
                self.store.docs[uri]="Print with ink."
                self.call("codex","experience_apply",**dict(self.task,reference=job["issue"],uri=uri))
                legacy()
            else:
                self.store.after_batch=legacy
            for ref in (job["issue"],job["number"]):
                with self.assertRaises(studio.Issue):self.outcome(ref)
            self.assertEqual(self.store.commits,index)
            self.assertEqual(len(self.store.sessions),2*index)
            self.assertEqual(self.store.sessions["codex",alias]["commit_count"],1)
            pending=[s for s in self.store.sessions.values() if not s["commit_count"]]
            self.assertEqual([s["message_count"] for s in pending],[2]*index)

    def test_lost_commit_response_and_unknown_session_state(self):
        job=self.bind_job()
        original=self.store.client("codex")
        def lost(path,*args,**kw):
            response=original(path,*args,**kw)
            if path.endswith("/commit"):raise TimeoutError()
            return response
        with patch.object(knowledge,"Client",return_value=lost):
            with self.assertRaises(TimeoutError):self.outcome(job["number"])
        self.assertEqual(self.outcome(job["id"])["status"],"already_submitted")
        with patch.object(knowledge,"Client",return_value=lambda path:dict(message_count=0)):
            with self.assertRaises(studio.Issue):self.outcome(job["issue"])
        self.assertEqual(self.store.commits,1)

    def test_entity_contact_and_other_private_paths(self):
        root="viking://user/dot/"
        entity=root+"memories/entities/person/mei.md"
        peer=root+"peers/fixture.blue/memories/preferences/ink.md"
        other=[root+"peers/fixture.blue/resources/a.md",root+"peers/a/sessions/log.md",
               "viking://user/personal/peers/fixture.blue/memories/preferences/ink.md",
               root+"peers/../memories/leak.md",root+"skills/guide/raw.md"]
        self.store.docs={u:"private" for u in [entity,peer,*other]}
        found=self.call("dot","learning_find",query="ink")
        self.assertEqual([r["uri"] for r in found["items"]],[entity,peer])
        self.assertEqual({r["kind"] for r in found["items"]},{"entity"})
        for uri in (entity,peer):
            self.assertEqual(self.call("dot","learning_read",uri=uri)["content"],"private")
            with self.assertRaises(studio.Issue):self.call("grok","learning_read",uri=uri)
        for uri in other:
            with self.assertRaises(studio.Issue):self.call("dot","learning_read",uri=uri)

    def test_space_title_collision_replay_and_withdrawal(self):
        args=dict(kind="skill",title="Print 5cbf0335",text="Index printed receipts. Private marker omitted.",
                  evidence="Trial A 5cbf0335")
        def publish(**changes):
            return self.call("hermes","knowledge_share",**dict(args,**changes))
        uri=viking.INBOX+"/hermes/Print_5cbf0335.md"
        self.assertEqual(publish(),dict(uri=uri,shared=True))
        self.assertIn("title=Print 5cbf0335",self.store.tags[uri])
        original=self.call("dot","knowledge_read",uri=uri)
        for code in (400,403,409):
            self.store.duplicate_code=code
            self.assertEqual(publish(),dict(uri=uri,status="already_exists"))
            for collision in (dict(title="Print_5cbf0335"),dict(text="Replace guide"),
                              dict(title="Print_5cbf0335",text="Different")):
                with self.assertRaises((HTTPError,studio.Issue)):publish(**collision)
        self.assertEqual(self.store.acl_writes,[uri])
        self.assertEqual(self.call("dot","knowledge_read",uri=uri),original)
        knowledge.mark_shared(self.store.client(),uri,False)
        for title in ("Print 5cbf0335","Print_5cbf0335"):
            with self.assertRaises(HTTPError):publish(title=title)
        self.assertEqual(self.store.acl_writes,[uri,uri])
        self.assertEqual(self.store.docs,{uri:original["content"]})
        self.assertEqual(self.store.grants[uri],viking.PRIVATE["entries"])

    def test_mixed_unicode_whitespace_and_underscore_collision(self):
        original=dict(kind="experience",title="纸样  \u3000A\u00a0\u00a0靛蓝",text="Trial A")
        uri=viking.INBOX+"/dot/纸样_A_靛蓝.md"
        self.assertEqual(self.call("dot","knowledge_share",**original),dict(uri=uri,shared=True))
        self.assertIn("title="+original["title"],self.store.tags[uri])
        for title in ("纸样_A_靛蓝","纸样 A 靛蓝"):
            with self.assertRaises(studio.Issue):
                self.call("dot","knowledge_share",**dict(original,title=title))
        self.assertEqual(self.store.acl_writes,[uri])

    def test_normalized_path_must_stay_in_sender_folder(self):
        args=dict(kind="experience",title="UriProbe 9369d6",text="Trial A")
        uri=viking.INBOX+"/dot/UriProbe_9369d6.md"
        client=self.store.client("dot")
        def redirected(*a,**kw):
            client(*a,**kw)
            return dict(uri=uri.replace("/dot/","/codex/"))
        with patch.object(knowledge,"Client",return_value=redirected):
            with self.assertRaises(studio.Issue):self.call("dot","knowledge_share",**args)
        self.assertEqual(self.store.docs,{uri:"Trial A"})
        for title in ("../Print","A/B","A%2FB","A\\B",".a b","a#b","a?b","a\tb"):
            with self.assertRaises(studio.Issue):self.call("dot","knowledge_share",**dict(args,title=title))
        self.assertFalse(self.store.acl_writes)
        self.assertEqual(self.store.docs,{uri:"Trial A"})

    def test_independent_evidence_recovery_and_revoke(self):
        initial=dict(kind="skill",title="Swatch",text="Guide fixture-123",evidence="Printed ticket A")
        source=self.call("hermes","knowledge_share",**initial)["uri"]
        row=self.call("dot","knowledge_read",uri=source)
        self.assertEqual(row["author"],"hermes")
        digest=row["sha256"]
        apply=dict(self.task,uri=source,sha256=digest)
        receipt=self.call("dot","experience_apply",**apply)
        self.assertNotIn("content",receipt)
        self.assertNotIn("fixture-123",json.dumps(self.store.sessions["dot",receipt["session"]]))
        reply=dict(source=source,sha256=digest,kind="counterexample",title="Electronic",
                   text="No printed color",evidence="Electronic ticket B")
        counter=self.call("dot","knowledge_share",**reply)["uri"]
        self.assertEqual(self.call("dot","knowledge_share",**reply)["status"],"already_exists")
        self.assertEqual(self.call("dot","task_outcome",**self.result)["status"],"accepted")
        self.assertEqual(self.store.commits,1)
        self.assertEqual(self.store.generation,0)
        self.assertEqual(self.store.docs[source],row["content"])
        self.assertEqual(len(self.store.docs),2)
        # Restore contents only. No ACL, login or memory is inherited.
        restored=Store()
        restored.docs=json.loads(json.dumps(self.store.docs))
        with patch.object(knowledge,"Client",side_effect=restored.client):
            for actor in viking.AGENTS:
                for uri in (source,counter):
                    with self.assertRaises(HTTPError):self.call(actor,"knowledge_read",uri=uri)
            knowledge.mark_shared(restored.client(),counter,True)
            item=self.call("grok","knowledge_read",uri=counter)
            self.assertEqual(item["author"],"dot")
            for q in ("Electronic ticket B",source,"hermes",digest):self.assertIn(q,item["content"])
            self.assertNotIn("fixture-123",item["content"])
            with self.assertRaises(HTTPError):self.call("grok","knowledge_read",uri=source)
        self.call("codex","experience_apply",**apply)
        knowledge.mark_shared(self.store.client(),source,False)
        for actor in viking.AGENTS:
            with self.assertRaises(HTTPError):self.call(actor,"knowledge_read",uri=source)
        with self.assertRaises(HTTPError):self.call("codex","task_outcome",**self.result)
        with self.assertRaises(HTTPError):self.call("hermes","knowledge_share",**initial)
        with self.assertRaises(HTTPError):self.call("dot","knowledge_share",**dict(reply,title="Later"))
        self.assertEqual(self.store.commits,1)
        self.assertEqual(self.store.grants[source],viking.PRIVATE["entries"])

    def test_shared_skill_ties_one_bounded_search_and_four_authorized_hits(self):
        root=knowledge.SKILLS
        doc=viking.LIBRARY+"/ink.md"
        valid=[dict(skill_md_uri=f"{root}/s{i}/SKILL.md",name=f"s{i}",score=0.5) for i in range(28)]
        others=[dict(skill_md_uri=u,name="denied") for u in
                ("viking://user/dot/skills/a/SKILL.md",root+"/../x/SKILL.md",root+"/x/raw.md")]
        others.append(dict(skill_md_uri=root+"/denied/SKILL.md",access="denied",name="denied"))
        calls=[]
        def find(path,body,**kw):
            calls.append(path)
            if path=="search/find":return dict(resources=[dict(uri=doc,level=2)])
            if path=="search/grep":return dict(files=[])
            self.assertEqual(path,"skills/find")
            if body["limit"]<=10:raise error(500)  # equal-score native page failed to advance
            self.assertEqual(body,dict(target_uri=root,query="SpaceQuery",limit=32))
            return dict(skills=others+valid)
        with patch.object(knowledge,"Client",return_value=find) as client:
            rows=self.call("hermes","knowledge_find",query=" SpaceQuery ")
            client.assert_called_once_with("hermes")
        self.assertEqual(calls,["search/find","search/grep","skills/find"])
        self.assertEqual([r["uri"] for r in rows],[doc]+[r["skill_md_uri"] for r in valid[:4]])
        self.assertTrue(all(r["kind"]=="skill" and r["score"]==0.5 for r in rows[1:]))
        for code in (403,500):
            failed=Mock(side_effect=[dict(resources=[]),error(code)])
            with patch.object(knowledge,"Client",return_value=failed),self.assertRaises(HTTPError) as failure:
                self.call("hermes","knowledge_find",query="SpaceQuery")
            self.assertEqual(failure.exception.code,code)
            self.assertEqual([c.args[0] for c in failed.call_args_list],["search/find","skills/find"])
        for size in (10,20,50,100):
            web=Mock(return_value=dict(skills=[]))
            knowledge.listing(self.db,web,"owner",dict(shelf="skills",query="SpaceQuery",size=str(size)))
            web.assert_called_once_with("skills/find",dict(target_uri=root,query="SpaceQuery",limit=min(100,size+1)))

    def test_shared_registered_skill_version_and_denied_arguments(self):
        skill=knowledge.SKILLS+"/print/SKILL.md"
        self.store.docs[skill]="Read the printed ticket"
        self.store.grants[skill]=viking.SHARED["entries"]
        digest=self.call("grok","knowledge_read",uri=skill)["sha256"]
        self.assertEqual(digest,hashlib.sha256(self.store.docs[skill].encode()).hexdigest())
        self.call("grok","experience_apply",uri=skill,sha256=digest,**self.task)
        self.store.docs[skill]="New version"
        with self.assertRaises(studio.Issue):self.call("grok","task_outcome",**self.result)
        self.assertEqual(self.store.commits,0)
        base=dict(kind="counterexample",title="B",text="B has no code")
        for args in ({},dict(source=skill,sha256=digest,evidence="B"),
                     dict(source=skill,evidence="B"),dict(evidence="B",sha256=digest),
                     dict(kind="skill",evidence="viking://user/dot/memories/a.md"),
                     dict(kind="experience",text="password=fixture")):
            with self.assertRaises(studio.Issue):self.call("dot","knowledge_share",**dict(base,**args))
        with self.assertRaises(ValueError):self.call("dot","knowledge_share",author="codex",**base)
        self.assertEqual(list(self.store.docs),[skill])

    def test_catalog_refresh_does_not_regrant_tools(self):
        import team_setup
        current={"hermes":"h","hermes-key":"k"}
        for actor in viking.AGENTS:
            for prefix in ("connection","profile","learning-v1","notebook-v1","gateway","token"):
                current[prefix+"-"+actor]=prefix+"-"+actor
        state=dict(team=current,company="lab")
        seen=[]
        def call(path,args):
            seen.append(path)
            self.assertTrue(path.endswith("/catalog/refresh"))
            return {"catalog":[dict(entryKind="tool",name=k) for k in ("experience_apply","knowledge_share")]}
        with patch.object(team_setup,"write"),patch.object(team_setup,"vault") as vault:
            for _ in range(2):team_setup.setup(call,state,lambda:None)
            vault.assert_not_called()
        self.assertEqual(len(seen),4)
        self.assertEqual(len(set(seen)),4)

    def test_turn_off_while_waiting_for_identity_lock(self):
        from contextlib import contextmanager
        @contextmanager
        def pause():
            self.cfg["learning"]=[]
            self.save()
            yield
        with patch.dict(knowledge._TASK_LOCKS,dot=pause()):
            self.assertEqual(self.call("dot","task_outcome",**self.result),dict(enabled=False))
        self.assertFalse(self.store.sessions)

    def test_profiles_and_recall_switch(self):
        class Folder:
            def __init__(self,path=""):self.path=path
            def __truediv__(self,path):return Folder(self.path+"/"+path)
            def mkdir(self,**kw):pass
            def is_symlink(self):return False
            def exists(self):return self.path in files
            def read_text(self):return files[self.path]
            @property
            def parent(self):return Folder(self.path.rpartition("/")[0])
        files={}
        def write(name,text,folder):files[folder.path+"/"+name]=text
        def secret(key):
            return dict(token="fixture",path="/fixture") if key=="gateway-hermes" else "fixture-"+key
        # Only runtime secrets are mounted in the actual Hermes container.
        with patch("locker.read",side_effect={"internal.json":"personal","runs.json":"runs"}.__getitem__), \
             patch.multiple(engine,home=Folder(),owned=lambda f:f,store=write,read=lambda k:True):
            for recall in (["personal","workbench"],[]):
                opts=dict(_config_version=61,model={},agent={},timezone="UTC",display={},mcp_servers={},
                          auxiliary={"background_review":{"model":"chosen"}})
                engine.configure_profiles(opts,dict(model=dict(id="fiction"),recall=recall,
                                                    channels={"weixin":"fixture"}),{},secret)
                for profile,folder in ((opts,""),(json.loads(files["/profiles/workbench/config.yaml"]),"/profiles/workbench")):
                    self.assertTrue(profile["skills"]["ledger"])
                    self.assertTrue(profile["curator"]["enabled"])
                    self.assertFalse(profile["curator"]["consolidate"])
                    self.assertTrue(profile["auxiliary"]["background_review"]["enabled"])
                    if recall:
                        self.assertEqual(profile["memory"]["nudge_interval"],0)
                        self.assertEqual(profile["memory"]["openviking"]["recall_scope"],"peer")
                        self.assertEqual(profile["mcp_servers"]["openviking"]["tools"]["include"],["find","read"])
                    elif folder:
                        self.assertNotIn("memory",profile)
                        self.assertIn("OPENVIKING_API_KEY=fixture-ov-workbench",files[folder+"/.env"])
                        self.assertEqual(profile["mcp_servers"]["openviking"]["tools"]["include"],["find","read"])
                    else:
                        self.assertEqual(profile["memory"]["provider"],"cogniva_learning")
                        self.assertNotIn("OPENVIKING_API_KEY",files[folder+"/.env"])
                        self.assertIn("COGNIVA_CHANNEL_LEARNING_KEY",files[folder+"/.env"])
                self.assertEqual(opts["auxiliary"]["background_review"]["model"],"chosen")
                delegated=json.loads(files["/profiles/team/config.yaml"])
                self.assertFalse(delegated["auxiliary"]["background_review"]["enabled"])
                self.assertNotIn("openviking",delegated["mcp_servers"])
                self.assertNotIn("OPENVIKING_API_KEY",files["/profiles/team/.env"])
                self.assertNotIn("COGNIVA_CHANNEL_LEARNING_KEY",files["/profiles/team/.env"])
                self.assertNotIn("COGNIVA_CHANNEL_LEARNING_KEY",files["/profiles/workbench/.env"])


if __name__=="__main__":unittest.main()
