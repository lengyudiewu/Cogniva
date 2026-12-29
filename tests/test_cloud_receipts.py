"""Offline contracts for owner, direct assistant work and delegated work."""
import os, sqlite3, sys, tempfile, unittest, uuid
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch
sys.path[:0]=[str(Path(__file__).resolve().parents[1]/"ops")]
import cloud, desktop, team

management_call=cloud.management

def uid():return str(uuid.uuid4())

class Receipts(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.execute("CREATE TABLE external_members(kind TEXT PRIMARY KEY,agent TEXT,name TEXT)")
        cloud.delivery_schema(self.db)
        self.company,self.actor,self.agent,self.binding=[uid() for _ in range(4)]
        self.prefix="companies/"+self.company+"/"
        self.db.execute("INSERT INTO external_members VALUES('dot',?,'test')",(self.agent,))
        self.db.commit()
        self.origin="https://example.invalid"
        self.info=dict(enabled=True,agentLifecycleState="ready",agentStatus="idle",resourceUrl=self.origin+"/mcp/runner",
            binding=dict(id=self.binding,agentId=self.agent,companyId=self.company,status="ready",connected=True,
                         providerKind="openai_dot",wakeVerified=True,subscriptionVerified=True,subscriptionExpired=False,
                         readyAt="2026-01-01T00:00:00Z"))
        self.mapping=dict(hermes=self.actor,company=self.company)
        self.identity=dict(company=self.company,agent=self.actor,token="fixture")
        self.enterContext(patch.object(cloud,"ORIGIN",self.origin))
        self.enterContext(patch.object(cloud,"read",return_value=self.mapping))
        self.enterContext(patch.object(cloud,"management",return_value=(self.prefix,self.board)))
        self.enterContext(patch.object(desktop,"vault",return_value=self.identity))
        self.enterContext(patch.object(team,"vault",return_value=self.identity))
        self.enterContext(patch.object(desktop,"pc",side_effect=lambda c,p,d=None:self.board(p,d,actor=c["agent"])))
        self.enterContext(patch.object(team,"members",return_value=[dict(id=self.agent)]))
        self.rows={}
        self.calls=[]
        self.lose=False
        self.bad={}
        self.comments=[]
        self.runs=[]
        self.details={}
    def board(self,path,data=None,method=None,actor=None):
        self.calls.append((path,data,actor))
        if path.endswith("-binding"):return self.info
        if path.startswith(self.prefix+"issues?"):return list(self.rows.values())
        if path==self.prefix+"issues":
            for row in self.rows.values():
                if data.get("idempotencyKey") and row.get("idempotencyKey")==data["idempotencyKey"]:
                    return dict(row,deduplicated=True,deduplicationReason="idempotency_key")
                if not data.get("allowDuplicate") and row["title"]==data["title"]:
                    return dict(row,deduplicated=True,deduplicationReason="recent_open_title")
            key=uid()
            row=dict(data,id=key,identifier="T-"+str(len(self.rows)+1),companyId=self.company,
                     createdByAgentId=actor,createdByUserId=None if actor else "owner",createdAt="2025-12-31T23:00:00Z")
            self.rows[key]=row
            if self.lose:
                self.lose=False
                raise TimeoutError()
            return {**row,**self.bad}
        if path.startswith("heartbeat-runs/"):return self.details[path.split("/")[1]]
        if path.startswith("issues/"):
            _,key,*tail=path.split("/")
            if not tail:return self.rows[key]
            if tail==["comments"]:
                comment=dict(data,id=uid(),authorAgentId=actor,authorUserId=None if actor else "owner",issueId=key,
                             companyId=self.company,createdAt="2026-01-01T01:00:00Z")
                self.comments.append(comment)
                return {**comment,**self.bad}
            if tail==["comments?order=asc"]:return self.comments
            if tail==["runs?view=recent"]:return self.runs
        raise AssertionError(path)
    def send(self,prompt="Same",**args):
        return cloud.handle(self.db,"send",dict(provider="dot",prompt=prompt,**args))
    def test_absent_or_mismatched_assistant_identity_never_uses_owner_tasks(self):
        for mapping in ({},dict(hermes=uid()),dict(hermes=self.actor,company=uid())):
            with patch.object(cloud,"read",return_value=mapping):
                with self.assertRaises(cloud.Problem):cloud.for_assistant(self.db,"dots_list",{})
                with self.assertRaises(cloud.Problem):cloud.direct_tasks(self.db,"send",dict(provider="dot",prompt="x"),True)
            self.assertFalse(any("issues" in path for path,_,_ in self.calls))
        with patch.object(cloud,"read",return_value={}):
            self.assertTrue(self.send()["id"])
    def test_assistant_cannot_redirect_by_prompt_or_global_notify(self):
        import studio
        with patch.object(studio,"config",return_value=dict(notify="unrelated")):
            sent=cloud.for_assistant(self.db,"dots_send",dict(prompt="Private",target="other"))
        self.assertFalse(sent["notify"])
        self.assertFalse(self.db.execute("SELECT * FROM dot_delivery").fetchall())
    def test_independent_same_title_and_replay_after_timeout(self):
        rid=uid()
        self.lose=True
        with self.assertRaises((cloud.Problem,TimeoutError)):self.send("Same\nA",requestId=rid)
        first=next(iter(self.rows))
        self.assertEqual(self.send("Same\nA",requestId=rid)["id"],first)
        with self.assertRaises(cloud.Problem):self.send("Same\nB",requestId=rid)
        self.assertNotEqual(self.send("Same\nB",requestId=uid())["id"],first)
        self.assertEqual(len(self.rows),2)
    def test_board_can_distinguish_a_chat_before_its_receipt(self):
        import portal
        desktop.init(self.db)
        self.db.execute("UPDATE external_members SET kind='grok'")
        self.info["binding"].update(providerKind="grok_bot",routine=dict(
            bindingId=self.binding,configured=True,revision=1,verified=True,verifiedAt="2026-01-01T00:00:00Z"))
        rid=uid()
        def send_grok():
            return cloud.handle(self.db,"send",dict(provider="grok",bot=self.agent,binding=self.binding,
                                                   prompt="Same title",requestId=rid))
        self.lose=True
        with self.assertRaises(TimeoutError):
            send_grok()
        private,=self.rows.values()
        self.assertIsNone(self.db.execute("SELECT receipt FROM member_requests WHERE request=?",(rid,)).fetchone()[0])
        task_request=uid()
        _,retry,known=cloud.reserve(self.db,task_request,"delegate",self.company,self.actor,self.agent,"Same title")
        task=cloud.create_task(self.db,lambda p,d=None:self.board(p,d,actor=self.actor),
                               self.prefix,self.actor,self.agent,"Same title",task_request,retry,known,scope="delegate")
        for issue in (private,task):
            issue["status"]="done"
        self.assertEqual([r["id"] for r in portal.task_rows(self.db,map(portal.issue,(private,task)))],[task["id"]])
        self.assertEqual(send_grok()["id"],private["id"])
        self.assertEqual(len(self.rows),2)
    def test_wrong_creation_or_comment_never_acknowledged(self):
        item=self.send()
        for change in (dict(deduplicated=True),dict(parentId=uid()),dict(description="old"),dict(id=item["id"]),
                       dict(createdByAgentId=self.actor),dict(companyId="other")):
            self.bad=change
            with self.subTest(change=change),self.assertRaisesRegex(cloud.Problem,"api.member_unconfirmed"):self.send()
        for change in (dict(authorAgentId=self.agent),dict(issueId=uid()),dict(body="wrong"),dict(id="")):
            self.bad=change
            with self.subTest(change=change),self.assertRaisesRegex(cloud.Problem,"api.member_unconfirmed"):self.send(id=item["id"])
    def test_direct_and_delegated_work_cannot_cross(self):
        item=cloud.direct_tasks(self.db,"send",dict(provider="dot",prompt="private"),True)
        with self.assertRaises(ValueError):team.execute(self.db,"hermes","result",dict(issue=item["id"]))
        other=uid()
        self.rows[other]=dict(self.rows[item["id"]],id=other)
        with self.assertRaises(cloud.Problem):self.send(id=other)
    def test_paused_agent_cannot_accept(self):
        self.info["agentStatus"]="paused"
        with self.assertRaises(cloud.Problem):self.send()
        self.assertFalse(self.rows)
    def test_readonly_first_reconnect_has_no_update(self):
        root=Path(self.enterContext(tempfile.TemporaryDirectory()))
        (root/"domain").write_text(self.origin)
        os.utime(root/"domain",(1700000000,1700000000))
        with patch.multiple(cloud.public_site,ROOT=root,ENABLED=True,ORIGIN=self.origin):
            cloud.link_schema(self.db)
            for role in ("dot","grok"):
                self.db.execute("UPDATE external_members SET kind=?,runner_origin='old',runner_binding=?",(role,self.binding))
                if role=="grok":
                    self.info["binding"].update(providerKind="grok_bot",routine=dict(bindingId=self.binding,
                        configured=True,revision=1,verified=True,verifiedAt="2026-01-01T00:00:00Z"))
                self.db.commit()
                self.db.execute("pragma query_only=on")
                self.assertEqual(cloud.handle(self.db,"state",dict(provider=role))["phase"],"ready")
                self.db.execute("pragma query_only=off")
                self.assertEqual(self.db.execute("SELECT runner_origin FROM external_members").fetchone()[0],"old")
    def test_port_override_verification_survives_restart(self):
        root=Path(self.enterContext(tempfile.TemporaryDirectory()))
        domain=root/"domain"
        domain.write_text(self.origin,encoding="ascii")
        os.utime(domain,(1780000000,1780000000))
        def stamp(seconds):
            return datetime.fromtimestamp(seconds,timezone.utc).isoformat()
        def state(role):
            self.db.execute("PRAGMA query_only=ON")
            try:return cloud.handle(self.db,"state",dict(provider=role))["phase"]
            finally:self.db.execute("PRAGMA query_only=OFF")
        binding=self.info["binding"]
        with patch.multiple(cloud.public_site,ROOT=root,ENABLED=True,ORIGIN=self.origin), \
                patch.dict(os.environ,COGNIVA_HTTPS_PORT="8443"):
            cloud.link_schema(self.db)
            for role,op in (("dot","event-test"),("grok","verify")):
                with self.subTest(role=role):
                    params=dict(provider=role,bot=self.agent,binding=self.binding,revision=1)
                    self.db.execute("""UPDATE external_members
                                     SET kind=?,runner_origin=?,runner_binding=?,runner_test_started=NULL""",
                                    (role,self.origin,self.binding))
                    self.db.commit()
                    self.info["resourceUrl"]=self.origin+":8443/mcp/runner"
                    if role=="dot":
                        binding["readyAt"]=stamp(1789999999)
                        proof,field=binding,"readyAt"
                    else:
                        binding.update(providerKind="grok_bot",routine=dict(bindingId=self.binding,
                            configured=True,revision=1,verified=True,verifiedAt=stamp(1789999999)))
                        proof,field=binding["routine"],"verifiedAt"
                    writes=[]
                    def native(path,data=None,method=None):
                        if data is None:return self.board(path)
                        self.assertTrue(path.endswith("/"+op))
                        self.assertEqual(data["bindingId"],self.binding)
                        writes.append(path)
                        return {"status":"pending"}
                    with patch.object(cloud,"management",return_value=(self.prefix,native)), \
                            patch.object(cloud,"_started",1790000000), \
                            patch.object(cloud.time,"time",return_value=1790000001):
                        self.assertEqual(state(role),"reconnect")
                        self.assertEqual(cloud.handle(self.db,op,params)["phase"],"reconnect")
                        self.assertEqual(len(writes),1)
                    proof[field]=stamp(1790000002)
                    for started in (1790000000,1790000003):
                        with patch.object(cloud,"_started",started), \
                                patch.object(cloud.time,"time",return_value=1790000004):
                            self.assertEqual(state(role),"ready")
                    binding["id"]=uid()
                    if role=="grok":binding["routine"]["bindingId"]=binding["id"]
                    self.assertEqual(state(role),"reconnect")
                    binding["id"]=self.binding
                    if role=="grok":binding["routine"]["bindingId"]=self.binding
                    with patch.dict(os.environ,COGNIVA_HTTPS_PORT="9443"), \
                            patch.object(cloud,"_started",1790000005), \
                            patch.object(cloud.time,"time",return_value=1790000006):
                        self.info["resourceUrl"]=self.origin+":9443/mcp/runner"
                        self.assertEqual(state(role),"reconnect")
            self.assertEqual(domain.read_text(encoding="ascii"),self.origin)
    def test_latest_run_replaces_progress_not_late_old_round(self):
        key=self.send()["id"]
        self.send("Update",id=key)
        self.rows[key]["status"]="done"
        self.comments.append(dict(id=uid(),authorAgentId=self.agent,body="Checking",createdAt="2026-01-01T01:04:00Z"))
        for started,finished,summary in (("00:02","01:10","Late"),("01:03","01:06","Final")):
            run=dict(id=uid(),agentId=self.agent,companyId=self.company,status="succeeded",
                     startedAt=f"2026-01-01T{started}:00Z",finishedAt=f"2026-01-01T{finished}:00Z")
            self.runs.append(run)
            self.details[run["id"]]=dict(run,nativeIssueId=key,resultJson=dict(result=dict(summary=summary)))
        result=cloud.handle(self.db,"read",dict(provider="dot",id=key))
        self.assertEqual([m["text"] for m in result["messages"]],["Same","Update","Checking","Final"])

    def test_approval_is_owner_only_current_company_and_revision(self):
        key=uid()
        item=dict(id=key,companyId=self.company,updatedAt="v1",status="pending",type="hire_agent",
                  payload=dict(agentId=self.agent,name="test"))
        sent=[]
        def native(path,body=None):
            if path=="approvals/"+key:return dict(item)
            self.assertEqual(path,"approvals/"+key+"/approve")
            sent.append(path)
            item.update(status="approved")
            raise TimeoutError()
        data=dict(id=key,decision="approve",confirm="1",updatedAt="v1")
        with patch.object(cloud,"management",return_value=(self.prefix,native)):
            for other in (dict(confirm=""),dict(updatedAt="old"),dict(decision="cancel")):
                with self.assertRaises(cloud.Problem):cloud.handle(self.db,"approval",{**data,**other})
            item["companyId"]="other"
            with self.assertRaises(cloud.Problem):cloud.handle(self.db,"approval",data)
            item["companyId"]=self.company
            self.assertFalse(sent)
            with self.assertRaises(cloud.Problem):cloud.for_assistant(self.db,"dots_approval",data)
            self.assertEqual(cloud.handle(self.db,"approval",data)["status"],"approved")
            with self.assertRaises(cloud.Problem):cloud.handle(self.db,"approval",data)
            self.assertEqual(len(sent),1)

    def test_recovery_requires_current_snapshot_and_fresh_verification(self):
        self.db.execute("UPDATE external_members SET kind='grok'")
        routine=dict(configured=True,revision=2,bindingId=self.binding,verified=False,recoveryNeeded=True,
                     lastExchange=dict(kind="verify",status="unknown",id=uid()))
        self.info.update(recoveryNeeded=True,canConfigureConnection=True)
        self.info["binding"].update(providerKind="grok_bot",status="connected",wakeVerified=False,routine=routine)
        actions=[]
        def native(path,body=None):
            if path.endswith("/recover"):
                actions.append(body)
                self.info["recoveryNeeded"]=routine["recoveryNeeded"]=False
                routine["lastExchange"]["status"]="cancelled"
                return dict(recovered=True,requiresVerification=True,remoteTerminationConfirmed=False)
            return self.board(path,body)
        data=dict(provider="grok",bot=self.agent,binding=self.binding,revision="2",confirm="1")
        with patch.object(cloud,"management",return_value=(self.prefix,native)):
            snapshot=cloud.handle(self.db,"state",data)
            self.assertTrue(snapshot.get("recovery"))
            data["recovery"]=snapshot["recovery"]
            for change in (dict(binding=uid()),dict(revision="1"),dict(confirm="0"),dict(recovery="old")):
                with self.assertRaises(cloud.Problem):cloud.handle(self.db,"recover",{**data,**change})
            self.info["binding"]["assignment"]={"runId":uid()}
            with self.assertRaises(cloud.Problem):cloud.handle(self.db,"recover",data)
            self.info["binding"].pop("assignment")
            self.assertFalse(actions)
            self.assertEqual(cloud.handle(self.db,"recover",data)["phase"],"verify")
            self.assertEqual(actions,[dict(inspectedRemoteWork=True)])
            with self.assertRaises(cloud.Problem):cloud.handle(self.db,"recover",data)

    def test_delegate_recovers_keyed_timeout_and_result_requires_same_assignment(self):
        args=dict(member=self.agent,task="Check",requestId=uid())
        self.lose=True
        with self.assertRaises(TimeoutError):team.execute(self.db,"hermes","delegate",args)
        key=next(iter(self.rows))
        for mode in ({},{"mode":"check"}):
            cut=len(self.calls)
            with self.assertRaisesRegex(cloud.Problem,"api.member_unconfirmed"):
                team.execute(self.db,"hermes","delegate",{**args,**mode})
            self.assertFalse(any(body is not None for _,body,_ in self.calls[cut:]))
        self.assertEqual(team.execute(self.db,"hermes","delegate",dict(args,mode="execute"))["issue"],key)
        self.assertEqual(len(self.rows),1)
        native=[body for path,body,_ in self.calls if path==self.prefix+"issues"]
        self.assertEqual([body["idempotencyKey"] for body in native],["delegate-"+args["requestId"]]*2)
        cut=len(self.calls)
        self.assertEqual(team.execute(self.db,"hermes","delegate",dict(args,mode="check"))["issue"],key)
        self.assertEqual(self.calls[cut:],[(f"issues/{key}",None,self.actor)])
        self.assertEqual(team.execute(self.db,"hermes","result",dict(issue=key))["status"],"todo")
        self.rows[key]["assigneeAgentId"]=uid()
        with self.assertRaises(ValueError):team.execute(self.db,"hermes","result",dict(issue=key))

    def test_delegate_check_does_not_send_a_reserved_but_undispatched_request(self):
        args=dict(member=self.agent,task="pending",requestId=uid())
        with self.assertRaisesRegex(cloud.Problem,"api.member_unconfirmed"):
            team.execute(self.db,"hermes","delegate",dict(args,mode="check"))
        self.assertFalse(self.db.execute("SELECT 1 FROM member_requests").fetchone())
        cloud.reserve(self.db,args["requestId"],"delegate",self.company,self.actor,self.agent,args["task"])
        for mode in ({},{"mode":"check"}):
            with self.assertRaisesRegex(cloud.Problem,"api.member_unconfirmed"):
                team.execute(self.db,"hermes","delegate",{**args,**mode})
        self.assertFalse(self.calls)
        self.assertFalse(self.rows)
        self.assertTrue(team.execute(self.db,"hermes","delegate",dict(args,mode="execute"))["issue"])
        self.assertEqual(len(self.rows),1)

    def test_nonmanaged_dot_rejects_foreign_runner_and_stale_binding(self):
        with self.assertRaises(cloud.Problem):self.send(binding=uid())
        self.info["binding"]["companyId"]=uid()
        with self.assertRaises(cloud.Problem):self.send()
        self.assertFalse(self.rows)

    def test_legacy_notify_route_does_not_receive_private_result(self):
        import delivery, studio
        key=self.send()["id"]
        self.rows[key]["status"]="done"
        self.comments.append(dict(id=uid(),authorAgentId=self.agent,body="private"))
        self.db.execute("INSERT INTO dot_delivery VALUES(?,?,?,?)",(key,"","global",""))
        with patch.object(studio,"config",return_value={"notify":"global"}),patch.object(delivery,"flush"):
            cloud.deliver_ready(self.db)
        self.assertFalse(self.db.execute("SELECT * FROM forwards").fetchall())

    def test_owner_author_and_recorded_direct_scope(self):
        self.mapping["owner"]="owner"
        self.bad=dict(createdByUserId="someone")
        with self.assertRaises(cloud.Problem):self.send()
        self.bad={}
        key=self.send()["id"]
        self.bad=dict(authorUserId="other")
        with self.assertRaises(cloud.Problem):self.send(id=key)
        self.rows[key]["createdByUserId"]="other"
        with self.assertRaises(cloud.Problem):cloud.for_assistant(self.db,"dots_read",dict(id=key))

    def test_comment_replay_does_not_add_second_message(self):
        key=self.send()["id"]
        rid=uid()
        first=self.send("follow",id=key,requestId=rid)
        self.assertEqual(self.send("follow",id=key,requestId=rid),first)
        self.assertEqual(len(self.comments),1)
        self.assertEqual(self.comments[0]["clientRequestId"],rid)

    def test_latest_request_without_response_cannot_reuse_an_older_answer(self):
        key=self.send()["id"]
        self.comments.append(dict(id=uid(),authorAgentId=self.agent,body="First answer"))
        self.send("Next",id=key)
        self.rows[key]["status"]="done"
        entry=cloud.handle(self.db,"read",dict(provider="dot",id=key))
        self.assertEqual(entry["messages"][-1]["text"],"Next")

    def test_expired_management_session_is_distinct_from_permission_denial(self):
        from urllib.error import HTTPError
        import json
        root=Path(self.enterContext(tempfile.TemporaryDirectory()))
        f=root/"fixture"
        f.write_text(json.dumps(dict(company="co",origin=self.origin,cookie="fixture")))
        with patch.object(cloud,"SESSION",f),patch.object(cloud,"build_opener") as opener:
            _,call=management_call()
            for status,code in ((401,"api.paperclip_session_expired"),(403,"api.paperclip_forbidden")):
                opener.return_value.open.side_effect=HTTPError(self.origin,status,"fixture",{},None)
                with self.assertRaisesRegex(cloud.Problem,code):call("companies/co/issues")

    def test_team_vault_must_match_current_role_and_company(self):
        for fields in (dict(agent="other"),dict(company="other")):
            with patch.object(team,"vault",return_value={**self.identity,**fields}):
                with self.assertRaises((cloud.Problem,ValueError)):
                    team.execute(self.db,"hermes","delegate",dict(member=self.agent,task="Test"))
        self.assertFalse(self.rows)

    def test_newer_assignee_final_comment_not_overridden_by_older_summary(self):
        key=self.send()["id"]
        self.rows[key]["status"]="done"
        self.comments.append(dict(id=uid(),authorAgentId=self.agent,body="Final text",createdAt="2026-01-01T00:05:00Z"))
        run=dict(runId=uid(),agentId=self.agent,status="succeeded",startedAt="2025-12-31T23:15:00Z",
                 finishedAt="2026-01-01T00:00:00Z")
        self.runs.append(run)
        self.details[run["runId"]]=dict(run,nativeIssueId=key,companyId=self.company,resultJson=dict(result=dict(summary="Older")))
        entry=cloud.handle(self.db,"read",dict(provider="dot",id=key))
        self.assertEqual(entry["messages"][-1]["text"],"Final text")

    def test_unknown_assistant_comment_is_not_reposted(self):
        key=cloud.for_assistant(self.db,"dots_send",dict(prompt="Private"))["id"]
        args=dict(id=key,requestId=uid(),prompt="More")
        self.bad=dict(authorAgentId="other")
        with self.assertRaises(cloud.Problem):cloud.direct_tasks(self.db,"send",dict(args,provider="dot"),True)
        self.bad={}
        with self.assertRaises(cloud.Problem):cloud.direct_tasks(self.db,"send",dict(args,provider="dot"),True)
        self.assertEqual(len(self.comments),1)

    def test_approval_reject_reads_back_before_reporting_success(self):
        key=uid()
        item=dict(id=key,companyId=self.company,status="pending",updatedAt="v2")
        calls=[]
        def native(path,body=None):
            if path=="approvals/"+key:return dict(item)
            calls.append(path)
            return dict(item,status="rejected")
        with patch.object(cloud,"management",return_value=(self.prefix,native)):
            with self.assertRaisesRegex(cloud.Problem,"api.member_unconfirmed"):
                cloud.handle(self.db,"approval",dict(id=key,decision="reject",updatedAt="v2",confirm="1"))
        self.assertEqual(calls,["approvals/"+key+"/reject"])

    def test_malformed_mapping_is_a_recoverable_identity_error(self):
        with patch.object(cloud,"read",return_value=None):
            with self.assertRaisesRegex(cloud.Problem,"api.member_identity"):
                cloud.for_assistant(self.db,"dots_list",{})

    def test_preexisting_plan_or_personal_job_is_never_adopted(self):
        self.db.execute("CREATE TABLE occurrences(issue)")
        self.db.execute("CREATE TABLE jobs(issue,origin)")
        for table in ("occurrences","jobs"):
            old=uid()
            if table=="occurrences":self.db.execute("INSERT INTO occurrences VALUES(?)",(old,))
            else:self.db.execute("INSERT INTO jobs VALUES(?,'web')",(old,))
            self.bad=dict(id=old)
            with self.subTest(table=table),self.assertRaisesRegex(cloud.Problem,"api.member_unconfirmed"):
                team.execute(self.db,"hermes","delegate",dict(member=self.agent,task="Same"))

    def test_fresh_intent_rejects_completed_previous_work(self):
        self.bad=dict(status="done")
        with self.assertRaisesRegex(cloud.Problem,"api.member_unconfirmed"):self.send()

    def test_check_never_creates_a_missing_request_or_reposts_after_loss(self):
        key=uid()
        with self.assertRaisesRegex(cloud.Problem,"api.member_unconfirmed"):
            self.send(requestId=key,checkOnly="1")
        self.assertFalse(self.db.execute("SELECT * FROM member_requests").fetchall())
        self.assertFalse(self.rows)
        self.lose=True
        with self.assertRaises((cloud.Problem,TimeoutError)):self.send(requestId=key)
        self.calls.clear()
        with self.assertRaisesRegex(cloud.Problem,"api.member_unconfirmed"):
            self.send(requestId=key,checkOnly="1")
        self.assertFalse(any(d is not None for _,d,_ in self.calls))
        self.assertEqual(len(self.rows),1)

    def test_check_reads_confirmed_send_and_comment_on_query_only_connection(self):
        request,reply=uid(),uid()
        key=self.send(requestId=request)["id"]
        message=self.send("More",id=key,requestId=reply)
        self.calls.clear()
        self.db.execute("PRAGMA query_only=ON")
        self.assertEqual(self.send(requestId=request,checkOnly="1")["id"],key)
        self.assertEqual(self.send("More",id=key,requestId=reply,checkOnly="1")["comment"],message["comment"])
        self.assertFalse(any(d is not None for _,d,_ in self.calls))

    def test_assistant_check_cannot_add_a_comment_or_notification(self):
        key=cloud.for_assistant(self.db,"dots_send",dict(prompt="Test",requestId=uid()))["id"]
        self.calls.clear()
        with self.assertRaisesRegex(cloud.Problem,"api.member_unconfirmed"):
            cloud.for_assistant(self.db,"dots_send",dict(id=key,prompt="More",requestId=uid(),checkOnly="1"))
        self.assertFalse(self.comments)
        self.assertFalse(any(d is not None for _,d,_ in self.calls))

    def test_lost_owner_comment_reconciles_only_the_actual_request(self):
        key=self.send()["id"]
        request=uid()
        self.bad=dict(body="malformed")
        with self.assertRaises(cloud.Problem):self.send("More",id=key,requestId=request)
        self.calls.clear()
        self.bad={}
        self.assertEqual(self.send("More",id=key,requestId=request,checkOnly="1")["comment"],self.comments[0]["id"])
        self.assertEqual(len(self.comments),1)
        self.assertFalse(any(d is not None for _,d,_ in self.calls))

    def test_team_titles_do_not_collide_with_legacy_personal_marker(self):
        prompt="复核提交 · deadbeef"
        ids=[]
        for _ in range(2):
            result=team.execute(self.db,"hermes","delegate",dict(member=self.agent,task=prompt))
            ids.append(result["issue"])
            self.assertEqual(self.rows[ids[-1]]["description"],prompt)
            self.assertNotRegex(self.rows[ids[-1]]["title"],r" · [0-9a-f]{8}$")
        self.assertNotEqual(*ids)

    def test_finish_reconciles_by_company_issue_author_run_and_body(self):
        key,run=uid(),uid()
        item=dict(id=key,companyId=self.company,status="in_progress",checkoutRunId=run,assigneeAgentId=self.actor)
        comment=dict(companyId=self.company,issueId=key,authorAgentId=self.actor,createdByRunId=run,body="Final")
        rows=[]
        writes=[]
        def native(c,path,body=None,context=None):
            if path.endswith("/comments?order=asc"):return rows
            if body:
                writes.append(body)
                item.update(status="done",checkoutRunId=None)
            return dict(item)
        with patch.object(desktop,"pc",side_effect=native):
            def finish():return team.execute(self.db,"hermes","finish",dict(issue=key,run=run,answer="Final"))
            with self.assertRaises(ValueError):finish()
            for wrong in (dict(companyId=uid()),dict(issueId=uid()),dict(createdByRunId=uid()),dict(authorAgentId=uid()),
                          dict(body="progress"),dict(deletedAt="gone")):
                rows[:]=[dict(comment,**wrong)]
                with self.assertRaises(ValueError):finish()
            rows[:]=[comment]
            self.assertEqual(finish()["status"],"done")
        self.assertEqual(len(writes),1)

    def test_finish_lost_patch_reads_exact_native_comment_without_reposting(self):
        key,run=uid(),uid()
        source=dict(id=key,companyId=self.company,status="in_progress",checkoutRunId=run,assigneeAgentId=self.actor)
        done=dict(source,status="done",checkoutRunId=None)
        receipt=dict(companyId=self.company,issueId=key,authorAgentId=self.actor,createdByRunId=run,body="Final")
        with patch.object(desktop,"pc",side_effect=[source,TimeoutError(),done,[receipt]]) as calls:
            result=team.execute(self.db,"hermes","finish",dict(issue=key,run=run,answer="Final"))
        self.assertEqual(result["status"],"done")
        self.assertEqual(sum(len(c.args)>2 for c in calls.call_args_list),1)

    def test_model_supplied_id_is_not_a_trusted_correlation_key(self):
        fake=uid()
        result=cloud.for_assistant(self.db,"dots_send",dict(prompt="Check",requestId=fake))
        self.assertFalse(self.db.execute("SELECT 1 FROM member_requests WHERE request=?",(fake,)).fetchone())
        with self.assertRaises(cloud.Problem):
            cloud.for_assistant(self.db,"dots_send",dict(prompt="Check",requestId=fake,checkOnly="1"))
        self.assertEqual(list(self.rows),[result["id"]])
