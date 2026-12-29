"""Deterministic accounting, owner profile boundaries and current-state rollups."""
from pathlib import Path
import calendar, json, sqlite3, sys, unittest, time, tempfile
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/"ops")]
import app, studio, desktop, meter, portal, viking, knowledge

class Workspace(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(":memory:")
        self.db.row_factory=sqlite3.Row
        self.addCleanup(self.db.close)

    def test_daily_fen_and_shared_plan(self):
        for month in ["2024-02","2026-02","2026-04","2026-07"]:
            n=calendar.monthrange(*map(int,month.split("-")))[1]
            dates=meter.days("Asia/Shanghai",n,month+"-"+str(n))
            rates=dict(exchange=7,plans=[dict(fee=128.31,members=["codex","dot"],label="Shared",start=dates[0],end="")])
            rows=[dict(day=dates[0],input=amt,output=0,usd=1,agent=role,included=role!="hermes")
                  for role,amt in [("codex",20),("dot",80),("hermes",40)]]
            result=meter.allocate(rows,dates,rates)
            self.assertEqual(meter.allocate(rows,dates,rates),result)
            self.assertIn('usd',rows[0])
            self.assertAlmostEqual(sum(r["share"] for r in result),128.31)
            self.assertAlmostEqual(sum(r["metered"] for r in result),7)
            self.assertAlmostEqual(result[0]["share"],128.31/n*.2,delta=.01)
            self.assertEqual(len(result),n+2)
            rows[0].update(billed=True,included=False)
            self.assertEqual(meter.allocate(rows,dates,rates)[0]['metered'],7)

    def test_global_task_preview_caps_chat_only_scan(self):
        with patch.object(portal,"work",return_value=[{"privateChat":True}]*100) as work:
            preview=portal.task_page(self.db,{},8,preview=True,q="common")
        self.assertTrue(preview["partial"])
        self.assertEqual(preview["items"],[])
        self.assertEqual(work.call_count,10)

    def test_task_views_fill_pages_after_excluding_private_conversations(self):
        import uuid
        import workspace_status
        studio.dbinit(self.db)
        desktop.init(self.db)
        portal.cloud.delivery_schema(self.db)
        self.db.executescript("""CREATE TABLE external_members(kind TEXT,agent TEXT,name TEXT);
            CREATE TABLE owner(zone TEXT);
            INSERT INTO owner VALUES('UTC');""")
        knowledge.bookmarks(self.db)
        native=[]
        for i in range(120):
            row=dict(id=str(uuid.UUID(int=i+1)),title="Matching",status="todo",assigneeUserId="owner")
            if i<100:
                row["kvLabels"]={portal.cloud.DIRECT_CHAT_LABEL:portal.cloud.DIRECT_CHAT_VALUE}
            native.append(row)
        self.db.execute("INSERT INTO member_chat_layout(company,agent,issue) VALUES(?,?,?)",
                        ("company","member",native[100]["id"]))
        expected=[row["id"] for row in native[101:]]

        def pc(c,path):
            from urllib.parse import parse_qs,urlsplit
            if "/approvals?" in path:return []
            query=parse_qs(urlsplit(path).query)
            start=int(query["offset"][0])
            size=int(query["limit"][0])
            return native[start:start+size]

        connection={"company":"company"}
        with patch.object(portal,"identities",return_value=({},connection)), \
             patch.object(desktop,"pc",side_effect=pc), \
             patch.object(knowledge,"search_sessions",return_value=dict(items=[])), \
             patch.object(viking,"Client",return_value=lambda *a,**kw:dict()):
            def ids(result):
                return [row["id"] for row in result["items"]]
            first=portal.handle(self.db,"tasks",dict(size=10,page=1))
            second=portal.handle(self.db,"tasks",dict(size=10,page=2))
            self.assertEqual(ids(first),expected[:10])
            self.assertEqual(ids(second),expected[10:])
            self.assertTrue(first["more"])
            self.assertFalse(second["more"])
            match=portal.find(self.db,connection,dict(q="Matching"),{})
            self.assertEqual([row["id"] for row in match["tasks"]],expected[:8])
            self.assertEqual(ids(workspace_status.task(self.db,{},"",q="Matching")),expected[:10])
            pending=portal.pending(self.db,connection,dict(size=10))
            self.assertEqual(ids(pending),expected[:10])

    def test_hermes_source_status_recovery_and_billing_mode(self):
        with tempfile.TemporaryDirectory() as d,patch("locker.LINK",Path(d)):
            home=Path(d)
            studio.dbinit(self.db)
            studio.save(self.db,dict(active=True,model=dict(id="M")))
            def report():
                return meter.report(self.db,"UTC",1,{},None)
            self.assertIn("Hermes",report()["missing"])
            for who in meter.SOURCES:
                path=home if who=="personal" else home/"profiles"/who
                path.mkdir(parents=True,exist_ok=True)
                with sqlite3.connect(path/"state.db") as native:
                    native.execute("""CREATE TABLE session_model_usage(session_id,model,billing_provider,task,
                        input_tokens,output_tokens,cache_read_tokens,cache_write_tokens,
                        actual_cost_usd,estimated_cost_usd,last_seen,api_call_count,billing_base_url,billing_mode)""")
                native.close()
            meter.mirror(home,"UTC")
            self.assertNotIn("Hermes",report()["missing"])
            self.assertEqual(report()["rows"],[])
            path=home/"profiles"/"team"/"state.db"
            native=sqlite3.connect(path)
            for i,(kind,cost) in enumerate([("subscription_included",.80),("",.20),("",0)]):
                native.execute("INSERT INTO session_model_usage VALUES(?,?,?, ?,10,2,0,0,0,?,?,1,'',?)",
                               (str(i),"M","API","",cost,time.time(),kind))
            native.commit()
            native.close()
            meter.mirror(home,"UTC")
            before=report()
            self.assertAlmostEqual(sum(r["metered"] for r in before["rows"]),1.4)
            self.assertEqual(sum(r["included"] for r in before["rows"]),1)
            meter.save(self.db,"prices",dict(exchange=7,plans=[dict(fee=31,members=["hermes"],
                label="Shared",start="2020-01-01",end="")]))
            path.rename(path.with_suffix(".hold"))
            meter.mirror(home,"UTC")
            gap=report()
            self.assertEqual(gap["sources"]["team"]["state"],"missing")
            self.assertEqual(gap["sources"]["team"]["lastSuccess"],before["sources"]["team"]["lastSuccess"])
            self.assertIn("Hermes",gap["missing"])
            self.assertTrue(any(r.get("unpriced") for r in gap["rows"]))
            self.assertAlmostEqual(sum(r["metered"] for r in gap["rows"]),1.4)
            path.with_suffix(".hold").rename(path)
            native=sqlite3.connect(path)
            native.execute("ALTER TABLE session_model_usage RENAME TO temporarily_unavailable")
            native.commit()
            meter.mirror(home,"UTC")
            self.assertEqual(report()["sources"]["team"]["state"],"error")
            self.assertEqual(sum(r["input"] for r in report()["rows"]),30)
            native.execute("ALTER TABLE temporarily_unavailable RENAME TO session_model_usage")
            native.execute("UPDATE session_model_usage SET input_tokens=17 WHERE session_id='1'")
            native.commit()
            native.close()
            meter.mirror(home,"UTC")
            meter.mirror(home,"UTC")
            self.assertNotIn("Hermes",report()["missing"])
            self.assertEqual(sum(r["input"] for r in report()["rows"]),37)
            with patch("meter.time.time",return_value=time.time()+300):
                self.assertEqual(report()["sources"]["team"]["state"],"stale")
            studio.save(self.db,dict(active=False))
            self.assertNotIn("Hermes",report()["missing"])

    def test_separate_same_role_agents_share_one_subscription(self):
        day="2026-12-27"
        raw=[dict(agentId=k,model="M",inputTokens=10,outputTokens=4,eventCount=1,
                  billingType="subscription_included",costCents=10) for k in ("a","b")]
        with patch.object(desktop,"pc",return_value=raw),patch.dict(meter.CACHE,{},clear=True):
            rows=meter.paperclip({"a":"grok","b":"grok"},{"company":"example"},day,"UTC")
        rates=dict(exchange=7,plans=[dict(fee=31,members=["grok"],label="Shared",start=day,end="")])
        result=meter.allocate(rows,[day],rates)
        self.assertEqual([(r["agent"],r["agentId"],r["share"]) for r in result],
                         [("grok","a",.5),("grok","b",.5)])
        self.assertEqual(sum(r["metered"] for r in result),0)

    def test_same_name_usage_and_partial_native_days(self):
        self.db.executescript("""CREATE TABLE owner(zone); INSERT INTO owner VALUES('UTC');
            CREATE TABLE external_members(agent,name);
            INSERT INTO external_members VALUES('a','Twins'),('b','Twins');""")
        days=meter.days("UTC",7)
        def receipts(roles,profile,day,zone):
            if day==days[-1]:raise TimeoutError()
            return [dict(agent="grok",agentId=agent,model="M",day=day,input=1,output=0,usd=0)
                    for agent in ("a","b")]
        with patch.object(portal,"identities",return_value=({"a":"grok","b":"grok"},dict(company="lab"))), \
             patch.object(meter,"paperclip",side_effect=receipts),patch.object(meter,"read",return_value={}):
            report=portal.handle(self.db,"usage",dict(days=7))
            self.assertEqual(report["names"],{"a":"Twins","b":"Twins"})
            self.assertEqual(report["missing"],["Paperclip"])
            self.assertEqual(report["paperclipMissingDays"],days[-1:])
            self.assertEqual({r["agentId"] for r in report["rows"]},{"a","b"})
            self.assertEqual(sum(r["input"] for r in report["rows"]),12)

    def test_sparse_activity_and_pending_cross_window(self):
        desktop.init(self.db)
        portal.cloud.delivery_schema(self.db)
        c=dict(company="fake")
        tasks=[portal.issue(dict(id=str(i),title="T",status="todo",
                createdByAgentId="a" if i in (*range(10),999,1000) else None,
                assigneeUserId="me" if i>=999 else None)) for i in range(1001)]
        def work(c,**d):return tasks[d["offset"]:d["offset"]+d["limit"]]
        with patch.object(portal,"work",side_effect=work),patch.object(desktop,"pc",return_value=[]):
            first=portal.pending(self.db,c,{})
            self.assertTrue(first["partial"])
            self.assertEqual(first["cursor"],1000)
            second=portal.pending(self.db,c,dict(cursor=first["cursor"]))
            self.assertEqual([r["id"] for r in first["items"]+second["items"]],["999","1000"])
            self.assertFalse(second["more"] or second["cursor"])
            first=portal.activity(self.db,c,dict(size=10))
            self.assertTrue(first["more"])
            second=portal.activity(self.db,c,dict(size=10,page=2))
            self.assertEqual(second["cursor"],1000)
            third=portal.activity(self.db,c,dict(size=10,cursor=second["cursor"]))
            self.assertEqual([r["id"] for r in second["items"]+third["items"]],["999","1000"])

    def test_failed_agent_state_is_not_idle_or_confirmed_work(self):
        studio.dbinit(self.db)
        studio.save(self.db,dict(active=True,model=dict(id="M")))
        self.db.executescript("CREATE TABLE external_members(agent,name); INSERT INTO external_members VALUES('b','Twin')")
        agents=dict(b=dict(lifecycleState="ready",status="running"))
        with patch.object(studio,"report",side_effect=TimeoutError()),patch.object(portal.cloud,"handle",side_effect=TimeoutError()):
            people=portal.roster(self.db,dict(h="hermes",b="grok"),agents,[],False)
            self.assertEqual([(p["status"],p["pending"]) for p in people],[("unknown",None),("unknown",None)])
            self.assertEqual(people[1]["name"],"Twin")
        with patch.object(portal.cloud,"handle",return_value=dict(agent="b",phase="ready",name="Verified")) as native:
            people=portal.roster(self.db,dict(b="grok"),agents,[],True)
            self.assertEqual(people[0]["name"],"Verified")
            native.assert_called_once_with(self.db,"state",dict(provider="grok",bot="b"),include_roster=False)

    def test_task_mismatched_native_company_and_detached_id(self):
        uid="3a4dccf1-f2f7-4a64-b1cf-43cd43065ef1"
        for item in (dict(companyId="wrong",id=uid),dict(companyId="fake",id="different")):
            with patch.object(desktop,"pc",return_value=item) as native:
                self.assertRaises(studio.Issue,portal.details,dict(company="fake"),dict(id=uid))
                self.assertEqual(native.call_count,1)

    def test_pending_sources_fail_independently_and_paginate(self):
        desktop.init(self.db)
        portal.cloud.delivery_schema(self.db)
        self.db.executescript("CREATE TABLE owner(zone); INSERT INTO owner VALUES('UTC'); CREATE TABLE external_members(agent,name)")
        studio.dbinit(self.db)
        tasks=[portal.issue(dict(id=str(i),title="Task",status="todo",assigneeUserId="me")) for i in range(21)]
        fail=set()
        def native(c,path):
            if "approvals" in path:
                if "approvals" in fail:raise TimeoutError()
                return [dict(id="A",status="pending",type="hire",createdAt="now")]
            return []
        def work(c,**d):
            if d.get("status","").startswith("backlog"):
                if "tasks" in fail:raise TimeoutError()
                return tasks[d["offset"]:d["offset"]+d["limit"]]
            return []
        def home():
            return portal.handle(self.db,"home",{})["metrics"]
        with patch.object(portal,"identities",return_value=({},dict(company="fake"))), \
             patch.object(portal,"work",side_effect=work),patch.object(desktop,"pc",side_effect=native):
            for n in (21,20,4,0):
                del tasks[n:]
                self.assertEqual(home()["pendingCount"],n+1)
                pages=[portal.handle(self.db,"pending",dict(size=10,page=i)) for i in range(1,n//10+2)]
                self.assertEqual([r["id"] for p in pages for r in p["items"]],["A"]+[r["id"] for r in tasks])
                self.assertFalse(pages[-1]["more"])
            fail.add("approvals")
            self.assertEqual(home()["pendingMissing"],["approvals"])
            fail.clear()
            fail.add("tasks")
            self.assertEqual(home()["pendingMissing"],["tasks"])
            self.assertEqual(home()["approvals"][0]["id"],"A")
            fail.clear()
            self.assertEqual(home()["pendingMissing"],[])

    def test_approval_recovers_links_without_exposing_native_secrets(self):
        self.db.executescript("CREATE TABLE owner(zone); INSERT INTO owner VALUES('UTC')")
        uid="3a4dccf1-f2f7-4a64-b1cf-43cd43065ef1"
        row=dict(id=uid,companyId="test",type="hire_agent",status="pending",updatedAt="now",
                 payload=dict(agentId=uid,name="Join",role="analyst",adapterConfig=dict(secret="private")))
        with patch.object(portal,"identities",return_value=({},dict(company="test"))), \
             patch.object(desktop,"pc",side_effect=[row,TimeoutError(),row,[],dict(row,id="other")]):
            data=portal.handle(self.db,"approval",dict(id=uid))
            self.assertTrue(data["itemsMissing"])
            self.assertEqual(data["updatedAt"],"now")
            self.assertIn("Join",data["summary"])
            self.assertIn(uid,data["summary"])
            self.assertNotIn("private",str(data))
            self.assertFalse(portal.handle(self.db,"approval",dict(id=uid))["itemsMissing"])
            self.assertRaises(studio.Issue,portal.handle,self.db,"approval",dict(id=uid))

    def test_newer_run_summary_and_later_followup(self):
        uid="3a4dccf1-f2f7-4a64-b1cf-43cd43065ef1"
        row=dict(id=uid,companyId="test",status="done",assigneeAgentId="a",createdAt="2026-01-01T00:00:00Z")
        progress=dict(authorAgentId="a",body="Working",createdAt="2026-01-01T00:02:00Z")
        question=dict(authorUserId="me",body="Again",createdAt="2026-01-01T00:01:00Z")
        result=dict(agent="a",body="Answer",at="2026-01-01T00:03:00Z")
        with patch.object(desktop,"pc",side_effect=[row,[progress,question]]), \
             patch.object(portal.cloud,"run_reply",return_value=result) as native:
            task=portal.details(dict(company="test"),dict(id=uid))
            self.assertEqual(native.call_args.args[-1],question["createdAt"])
            self.assertEqual([m["body"] for m in task["messages"]],["Answer","Working","Again"])

    def test_search_preserves_partial_results_and_owner_scope(self):
        studio.dbinit(self.db)
        self.db.execute("CREATE TABLE external_members(agent,name)")
        root="viking://user/owner/memories/experiences"
        hit=dict(uri=root+"/owner.md",role="owner")
        with patch.object(portal.desktop,"device",return_value=None),patch("cabinet.listing",return_value={"items":[]}), \
             patch.object(knowledge,"search_sessions",return_value=dict(items=[dict(role="archive",page=2)])) as archived, \
             patch.object(knowledge,"shelves",return_value=dict(memory=root)),patch.object(viking,"Client"), \
             patch.object(knowledge,"listing",side_effect=[dict(items=[],partial=True),dict(items=[hit])]) as listing:
            result=portal.find(self.db,None,dict(q="owner"),{})
            self.assertEqual(listing.call_args.args[2:3],("owner",))
            archived.assert_called_once_with(self.db,"owner")
            self.assertEqual(result["archives"],[dict(role="archive",page=2)])
            self.assertEqual(result["knowledge"],[hit])
            self.assertIn("OpenViking",result["missing"])

    def test_dashboard_excludes_private_chats_even_in_older_results(self):
        desktop.init(self.db)
        portal.cloud.delivery_schema(self.db)
        self.db.execute("INSERT INTO jobs(id, issue, origin) VALUES ('local','codex','web')")
        self.db.execute("INSERT INTO dot_delivery(issue,after_id,target,bot) VALUES('legacy','test','test','bot')")
        for origin,uid in [('direct','grok'),('direct','dot'),('delegate','real')]:
            self.db.execute("INSERT INTO member_requests(request,scope,issue,receipt,signature) VALUES(?,?,?,?,?)",
                            (uid,origin,uid,uid,'fake'))
        rows=[portal.issue(dict(id=uid,createdByAgentId='a',assigneeAgentId='b',
                    title='Same title',status='done',completedAt=portal.utc(time.time())))
              for uid in ['grok','codex','real','dot','legacy','unmarked']]
        with patch.object(portal,'pending_sources',return_value=([],[],[],False)), \
             patch.object(portal,'pages',return_value=(rows[:3],False)), \
             patch.object(portal,'work',return_value=rows),patch.object(portal,'labels',return_value={}), \
             patch.object(portal,'roster',return_value=[]),patch.object(desktop,'pc',return_value=[]), \
             patch.object(portal,'prefs',return_value={'seats':[]}):
            data=portal.overview(self.db,'UTC',{},dict(company='test'))['metrics']
        self.assertEqual({r['id'] for r in data['results']},{'real','unmarked'})
        self.assertEqual(sum(data['trend']),1)

    def test_older_task_after_a_full_page_of_archived_chats(self):
        desktop.init(self.db)
        portal.cloud.delivery_schema(self.db)
        self.db.executemany("INSERT INTO member_chat_layout(company,agent,issue,archived) VALUES('test','bot',?,1)",
                            [(str(i),) for i in range(100)])
        rows=[dict(id=str(i),at="",title="Same title") for i in range(101)]
        with patch.object(portal,'work',side_effect=lambda c,offset,limit,**kw:rows[offset:offset+limit]):
            self.assertEqual(portal.recent_tasks(self.db,{},[]),rows[100:])

    def test_old_result_does_not_inflate_joint_activity(self):
        dates=meter.days("UTC",7,"2026-12-27")
        old=portal.issue(dict(id="old",createdByAgentId="a",assigneeAgentId="b",status="done",
                              completedAt="2026-10-01T00:00:00Z",updatedAt="2026-12-26T00:00:00Z"))
        summary=portal.project([old],dates,"UTC")
        self.assertEqual(summary["results"],[old])
        self.assertEqual(summary["joint"],0)

    def test_conflicting_fee_periods(self):
        a=dict(fee=45,members=["codex","dot"],label="A",start="2026-11-01",end="2026-12-02")
        b=dict(fee=10,members=["dot"],label="B",start="2026-12-02",end="")
        change=lambda items:meter.change_prices(self.db,{"value":json.dumps(dict(exchange=7,plans=items))})
        self.assertRaises(studio.Issue,change,[a,b])
        self.assertFalse(meter.prices(self.db)["plans"])
        b["start"]="2026-12-03"
        self.assertEqual(len(change([a,b])["plans"]),2)

    def test_dst(self):
        for day,n in (("2026-03-08",23),("2026-11-01",25)):
            lo,hi=meter.bounds(day,"America/New_York")
            self.assertEqual(hi-lo,n*3600)
        self.assertEqual(meter.date_of(0,"America/New_York"),"1969-12-31")

    def test_zone_roundtrip_with_increment_and_legacy_day(self):
        ts=meter.bounds("2026-12-27","UTC")[0]
        self.db.execute("CREATE TABLE owner(zone)")
        self.db.execute("INSERT INTO owner VALUES('UTC')")
        with tempfile.TemporaryDirectory() as d,patch("locker.LINK",Path(d)),\
             patch.object(portal,"identities",return_value=({},None)),patch("time.time",return_value=ts+60):
            home=Path(d)
            db=sqlite3.connect(home/"state.db")
            db.execute("""CREATE TABLE session_model_usage(session_id,model,billing_provider,task,
                input_tokens,output_tokens,cache_read_tokens,cache_write_tokens,
                actual_cost_usd,estimated_cost_usd,last_seen,api_call_count,billing_base_url,billing_mode)""")
            db.execute("INSERT INTO session_model_usage VALUES('s','A','stub','',640,72,0,0,.07,0,?,1,'','')",(ts-60,))
            db.commit()
            meter.mirror(home,"Asia/Shanghai")
            db.execute("UPDATE session_model_usage SET last_seen=?,input_tokens=700,actual_cost_usd=.10,api_call_count=2",(ts,))
            db.commit()
            db.close()
            meter.mirror(home,"Asia/Shanghai")
            for zone in ("UTC","Asia/Shanghai","UTC","Asia/Shanghai"):
                self.db.execute("UPDATE owner SET zone=?",(zone,))
                for n in (1,7,30):
                    # Web may read the new owner zone before Hermes refreshes.
                    result=portal.handle(self.db,"usage",dict(days=str(n)))
                    meter.mirror(home,zone)
                    self.assertEqual(result,portal.handle(self.db,"usage",dict(days=str(n))))
                    rows=result["rows"]
                    today=zone=="UTC" and n==1
                    self.assertFalse(result["legacyDays"])
                    self.assertEqual(sum(r["input"] for r in rows),60 if today else 700)
                    self.assertEqual(sum(r["calls"] for r in rows),1 if today else 2)
                    self.assertAlmostEqual(sum(r["metered"] for r in rows),.21 if today else .70)
            # A v2 ledger with no event timestamps cannot be rebucketed.
            old={json.dumps(["2026-12-27","A","reported"]):[700,72,.10,2,0]}
            saved=meter.read("usage.json")
            saved["personal"].pop("samples")
            saved["personal"]["totals"]=old
            meter.write("usage.json",saved)
            for zone in ("UTC","Asia/Shanghai","UTC"):
                meter.mirror(home,zone)
                self.assertEqual(meter.read("usage.json")["personal"]["totals"],old)
                result=meter.report(self.db,zone,7,{},None)
                self.assertTrue(result["legacyDays"])
                self.assertEqual([(r["day"],r["input"]) for r in result["rows"]],[("2026-12-27",700)])
            db=sqlite3.connect(home/"state.db")
            db.execute("UPDATE session_model_usage SET last_seen=?,input_tokens=705,api_call_count=3",(ts+30,))
            db.commit()
            db.close()
            meter.mirror(home,"UTC")
            self.assertEqual(meter.read("usage.json")["personal"]["totals"],old)
            self.assertEqual([r["input"] for r in meter.report(self.db,"UTC",1,{},None)["rows"]],[705])

    def test_legacy_outside_window_is_not_moved(self):
        old={json.dumps(["2026-12-27","A","reported"]):[640,72,.07,1,0]}
        saved=dict(schema=2,zone="UTC",personal=dict(totals=old))
        with patch("meter.read",return_value=saved),patch("time.time",return_value=meter.bounds("2026-12-26","UTC")[0]):
            report=meter.report(self.db,"UTC",30,{},None)
            self.assertTrue(report["legacyDays"])
            self.assertEqual(report["rows"],[])
        with patch("meter.read",return_value=saved),patch("time.time",return_value=meter.bounds("2027-01-02","UTC")[0]):
            self.assertFalse(meter.report(self.db,"UTC",1,{},None)["legacyDays"])

    def test_plan_only_when_paperclip_missing(self):
        with patch("meter.read",return_value={}):
            meter.save(self.db,"prices",dict(exchange=7,plans=[dict(label="Test",start="2026-12-01",
                end="",fee=31,members=["codex"])]))
            with patch("time.time",return_value=meter.bounds("2026-12-27","UTC")[0]):
                result=meter.report(self.db,"UTC",7,{},None)
            self.assertEqual(result["missing"],["Paperclip"])
            self.assertEqual(sum(r["share"] for r in result["rows"]),7)
            self.assertEqual(sum(r["input"] for r in result["rows"]),0)

    def test_restart_snapshot_delta(self):
        with tempfile.TemporaryDirectory() as d,patch("locker.LINK",Path(d)):
            db=sqlite3.connect(Path(d)/"state.db")
            self.addCleanup(db.close)
            db.execute("""CREATE TABLE session_model_usage(session_id,model,billing_provider,task,
                         input_tokens,output_tokens,cache_read_tokens,cache_write_tokens,
                         actual_cost_usd REAL NOT NULL DEFAULT 0,estimated_cost_usd,last_seen,api_call_count,
                         billing_base_url,billing_mode)""")
            ts=time.time()
            db.execute("INSERT INTO session_model_usage VALUES('session','A','API','',120,9,34,4,0,0.1,?,1,'https://route.invalid','')",(ts-86400,))
            db.execute("INSERT INTO session_model_usage VALUES('other','B','API','',0,0,0,0,0,0,?,0,'','')",(ts-90,))
            db.commit()
            meter.mirror(Path(d),"Asia/Shanghai")
            meter.mirror(Path(d),"Asia/Shanghai")
            db.execute("""UPDATE session_model_usage SET input_tokens=200,output_tokens=10,
                            last_seen=?,api_call_count=2,estimated_cost_usd=0.3 WHERE session_id='session'""",(ts,))
            db.commit();db.close()
            meter.mirror(Path(d),"Asia/Shanghai")
            meter.mirror(Path(d),"Asia/Shanghai")
            rows=meter.report(self.db,"Asia/Shanghai",7,{},None)["rows"]
            self.assertEqual([(r["input"],r["output"]) for r in rows if r['input']],[(158,9),(80,1)])
            self.assertAlmostEqual(sum(r["metered"] for r in rows),2.1)
            self.assertEqual(sum(r['cached'] for r in rows),34)
            self.assertNotIn("route.invalid",(Path(d)/"usage.json").read_text())
            self.assertFalse(any(r["billed"] for r in rows))
            self.assertTrue(all(r["estimated"] for r in rows if r["metered"]))

    def test_same_session_two_routes_and_included_subscription(self):
        # Native rows are unique per endpoint AND billing mode. The image
        # records zero for an unavailable actual bill, including on estimates.
        with tempfile.TemporaryDirectory() as d,patch("locker.LINK",Path(d)):
            db=sqlite3.connect(Path(d)/"state.db")
            db.execute("""CREATE TABLE session_model_usage(session_id,model,billing_provider,task,
                         input_tokens,output_tokens,cache_read_tokens,cache_write_tokens,
                         actual_cost_usd,estimated_cost_usd,last_seen,api_call_count,billing_base_url,billing_mode)""")
            stamp=time.time()
            for address,mode,actual,estimated in [("route-a","",.2,.6),("route-b","",0,.4),
                                                   ("route-b","subscription_included",0,0)]:
                db.execute("""INSERT INTO session_model_usage VALUES
                   ('session','A','API','',10,6,7,3,?,?,?,1,?,?)""",(actual,estimated,stamp,address,mode))
            db.commit()
            db.close()
            for _ in range(2):meter.mirror(Path(d),"UTC")
            rows=meter.report(self.db,"UTC",1,{},None)["rows"]
            self.assertEqual(sum(r["input"] for r in rows),60)
            self.assertEqual(sum(r["output"] for r in rows),18)
            self.assertAlmostEqual(sum(r["metered"] for r in rows),4.2)
            self.assertEqual(sum(r["calls"] for r in rows),3)
            self.assertFalse(any(r["unpriced"] for r in rows))
            self.assertEqual(sum(r["cached"] for r in rows),21)
            self.assertNotIn("route-b",(Path(d)/"usage.json").read_text())

    def test_knowledge_cost_on_native_routes_only(self):
        # Local offline schedule fixture. No HTTP requests, no provider key.
        rates={"deepseek":{"example":[1,2,.1]}}
        usage=dict(prompt_tokens=1000,completion_tokens=20,prompt_cache_hit_tokens=800)
        with patch("meter.read",side_effect=lambda name,default: rates if name=="unit-rates.json" else default):
            for url in ("https://api.deepseek.com/v1","https://custom.invalid"):
                meter.record(self.db,"knowledge","example",usage,endpoint=url)
            meter.record(self.db,"knowledge","example",dict(usage,cost=.20),endpoint="https://api.deepseek.com")
            excluded=dict(usage,cost=0)
            meter.record(self.db,"knowledge","free",excluded,endpoint="https://api.deepseek.com")
            rows=meter.report(self.db,"UTC",1,{},None)["rows"]
            self.assertEqual(sum(r["input"] for r in rows),4000)
            self.assertEqual(sum(r["cached"] for r in rows),3200)
            self.assertAlmostEqual(sum(r["metered"] for r in rows),(.2+.00032)*7)
            self.assertEqual(sum(r["calls"] for r in rows if r["unpriced"]),1)
            self.assertEqual(sum(r["calls"] for r in rows if r["estimated"]),1)
            self.assertFalse(any(r["unpriced"] for r in rows if r["model"]=="free"))
            self.assertFalse(any('invalid' in str(tuple(r)) for r in self.db.execute('SELECT * FROM measured_calls')))

    def test_unpriced_events_are_not_free_models(self):
        day="2026-12-27"
        raw=[dict(agentId=k,model="unknown",billingType="unknown",inputTokens=0,cachedInputTokens=0,
                  outputTokens=0,costCentsExact="0",costCents=0,eventCount=n,estimatedEventCount=0,
                  unpricedEventCount=n) for k,n in (("dot",7),("grok",5))]
        with patch.object(desktop,"pc",return_value=raw),patch.dict(meter.CACHE,{},clear=True):
            rows=meter.paperclip({"dot":"dot","grok":"grok"},{"company":"example"},day,"UTC")
        self.assertEqual([(r["agent"],r["calls"]) for r in rows],[("dot",7),("grok",5)])
        self.assertTrue(all(r["unpriced"] and not r["priced"] and r["usageUnknown"] and not r["model"] for r in rows))
        rates=dict(exchange=7,plans=[dict(fee=31,members=["dot","grok"],label="Team",start=day,end="")])
        result=meter.allocate(rows,[day],rates)
        self.assertTrue(all(r["unpriced"] for r in result[:2]))
        self.assertEqual([(r["agent"],r["share"]) for r in result if r["share"]],[("plan",1)])
        self.assertEqual(result,meter.allocate(rows,[day],rates))

    def test_paperclip_mixed_zero_estimate_and_overage(self):
        day="2026-12-27"
        base=dict(agentId="dot",model="M",billingType="metered_api",inputTokens=8,cachedInputTokens=2,
                  outputTokens=0,costCentsExact="0",eventCount=1,estimatedEventCount=0,unpricedEventCount=0)
        raw=[base,dict(base,eventCount=2,unpricedEventCount=1),dict(base,model=" UNKNOWN ",unpricedEventCount=1),
             dict(base,billingType="subscription_overage",costCentsExact="7"),
             dict(base,billingType="unknown",costCentsExact="3.5",estimatedEventCount=1),
             dict(base,billingType="subscription_included")]
        with patch.object(desktop,"pc",return_value=raw),patch.dict(meter.CACHE,{},clear=True):
            rows=meter.paperclip({"dot":"dot"},{"company":"example"},day,"UTC")
        self.assertTrue(rows[0]["priced"] and not rows[0]["unpriced"])
        self.assertTrue(rows[1]["priced"] and rows[1]["unpriced"])
        self.assertFalse(rows[2]["model"])
        self.assertFalse(rows[2]["usageUnknown"])
        self.assertEqual(rows[2]["input"],10)
        rates=dict(exchange=7,plans=[dict(fee=31,members=["dot"],label="Team",start=day,end="")])
        result=meter.allocate(rows,[day],rates)
        self.assertAlmostEqual(sum(r["metered"] for r in result),.735)
        self.assertTrue(result[4]["estimated"])
        self.assertTrue(result[5]["included"])
        self.assertAlmostEqual(sum(r["share"] for r in result),1)

    def test_paperclip_gateway_copy_is_not_a_second_model_call(self):
        # Hermes already accounts for a delegated run in the team profile.
        duplicate=dict(agentId="assistant",provider="hermes_gateway",biller="hermes_gateway",
                       model="unknown",billingType="unknown",inputTokens=60,outputTokens=10,eventCount=1)
        other=dict(duplicate,agentId="elsewhere")
        direct=dict(duplicate,provider="direct",biller="direct",billingType="metered_api",costCents=7)
        with patch.object(desktop,"pc",return_value=[duplicate,other,direct]),patch.dict(meter.CACHE,{},clear=True):
            rows=meter.paperclip({"assistant":"hermes"},{"company":"example"},"2026-05-13","UTC")
            self.assertEqual(sum(r["input"] for r in rows),120)
            self.assertAlmostEqual(sum(r["usd"] for r in rows),.07)
            self.assertEqual(sum(r["calls"] for r in rows),2)
            self.assertEqual(sum(r["billed"] for r in rows),1)

    def test_usage_replay_does_not_charge_twice(self):
        for _ in range(3):
            meter.record(self.db,"codex","A",dict(inputTokens=40,cachedInputTokens=5,outputTokens=6),"receipt1")
        with patch("meter.read",return_value={}):
            rows=meter.report(self.db,"UTC",1,{},None)
        self.assertEqual(rows["rows"][0]["input"],40)
        self.assertEqual(rows["rows"][0]["calls"],1)
        self.assertEqual(rows["missing"],["Paperclip"])

    def test_cross_week_task_and_subissues(self):
        t="2026-12-01T13:40:00Z"
        fresh="2026-12-26T23:05:00Z"
        items=[portal.issue(dict(id="1",title="Work",status="in_progress",assigneeAgentId="a",assigneeUserId="me",createdAt=t)),
               portal.issue(dict(id="2",parentId="1",status="done",assigneeAgentId="b",createdByAgentId="a",completedAt=fresh)),
               portal.issue(dict(id="3",parentId="2",status="done",assigneeAgentId="b",createdByAgentId="c",completedAt=fresh))]
        result=portal.project(items+items,meter.days("Asia/Shanghai",7,"2026-12-27"),"Asia/Shanghai")
        self.assertEqual((result["running"],result["open"],result["joint"]),(1,1,1))
        self.assertEqual(result["trend"],[0,0,0,0,0,0,2])
        self.assertEqual(result["attention"][0]["at"],t)

    def test_swap_does_not_undo_layout(self):
        d=portal.prefs(self.db)
        d["cards"].reverse()
        d["counts"]={"team":5}
        portal.update(self.db,{"value":json.dumps(d)})
        x=portal.update(self.db,{"value":json.dumps(dict(seats=["b","a"],paused=True)),"scope":"seats"})
        self.assertEqual(x["cards"],d["cards"])
        self.assertEqual(x["counts"],d["counts"])
        self.assertTrue(x["paused"])
        self.assertRaises(studio.Issue,portal.update,self.db,{"value":json.dumps(dict(seats=["a","a"])),"scope":"seats"})

    def test_seats_cannot_change_between_layout_read_and_save(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/"layout.db"
            from contextlib import closing
            with closing(sqlite3.connect(path)) as a, closing(sqlite3.connect(path,timeout=0)) as b:
                meter.schema(a)
                a.commit()
                seats=dict(scope="seats",value=json.dumps(dict(seats=["desk"])))
                cards=list(reversed(portal.CARDS))
                read=portal.prefs
                def interleave(db):
                    current=read(db)
                    with self.assertRaises(sqlite3.OperationalError) as error, b:
                        portal.update(b,seats)
                    self.assertEqual(error.exception.sqlite_errorcode,sqlite3.SQLITE_BUSY)
                    return current
                with a,patch.object(portal,"prefs",interleave):
                    portal.update(a,dict(value=json.dumps(dict(cards=cards))))
                with b:portal.update(b,seats)
                self.assertEqual(read(a)["cards"],cards)
                self.assertEqual(read(a)["seats"],["desk"])

    def test_profile_cursor_keeps_same_identity_and_does_not_prefetch_bodies(self):
        reads=[]
        class Client:
            def __init__(self,role):self.role=role
            def ls(self,root,offset,limit,**kw):
                if self.role=="personal":raise TimeoutError()
                shift={"dot":0,"grok":1}.get(self.role)
                if shift is None:return {"result":[]}
                assert root.startswith("viking://user/"+self.role+"/")
                entries=[dict(uri=root+"/m"+str(i)+".md",modTime="2026-12-01T00:00:%02dZ"%(50-2*i-shift))
                         for i in range(18)]
                return {"result":entries[offset:offset+limit]}
            def read(self,uri):
                assert uri.startswith("viking://user/"+self.role+"/")
                reads.append(uri)
                return "Observation"
        with patch.object(viking,"Client",Client):
            page=portal.memories({})
            self.assertEqual((len(reads),page["missing"]),(16,["personal"]))
            self.assertEqual([r["role"] for r in page["items"]],["dot","grok"]*8)
            self.assertTrue(page["more"])
            page=portal.memories(dict(cursors=page["cursors"]))
            self.assertEqual(len(reads),32)
            page=portal.memories(dict(cursors=page["cursors"]))
            self.assertEqual((len(reads),len(set(reads)),page["more"]),(36,36,False))
            self.assertRaises(studio.Issue,portal.memories,dict(role=".."))
            self.assertRaises(studio.Issue,portal.memories,dict(cursors='{"grok":-1}'))

    def test_owner_correction_cannot_be_impersonated(self):
        payload=dict(topic="Updates",text="Day",evidence="Lab",view="correction")
        self.assertRaises(studio.Issue,portal.observe,"dot",payload)
        self.assertRaises(studio.Issue,portal.observe,"grok",dict(payload,view="observation",evidence="password: example"))
        with patch.object(viking,"Client") as client:
            client.return_value.side_effect=lambda path,data,**kw:dict(uri=data["uri"])
            result=portal.observe("owner",payload)
            self.assertIn("viking://user/owner/memories/preferences/",result["uri"])
            self.assertNotIn("Updates",result["uri"])

if __name__=="__main__":unittest.main()
