"""Offline Paperclip owner-flow regressions. Only synthetic data and in-memory SQLite."""
import copy,json
from pathlib import Path
import sqlite3
import sys
import unittest
from unittest.mock import patch
from uuid import uuid4

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"ops"))
import cloud

def uid():return str(uuid4())
origin="https://pair.invalid"

class PairTools(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.execute("CREATE TABLE external_members(kind TEXT PRIMARY KEY,agent TEXT,name TEXT)")
        cloud.delivery_schema(self.db)
        self.company=uid()
        self.prefix="companies/"+self.company+"/"
        self.profiles={k:uid() for k in ("grok","dot","hermes")}
        self.enterContext(patch.multiple(cloud,ORIGIN=origin,_pending={},
            read=lambda name,default:{"profiles":self.profiles},management=lambda:(self.prefix,self.call)))
        self.enterContext(patch.object(cloud.public_site,"active",return_value=""))
        self.setup_role("dot")

    def setup_role(self,role):
        self.role=role
        self.agent=uid()
        self.invited=self.agent
        self.bid=uid()
        self.current=self.bid
        self.mutations=[]
        self.reads=0
        self.fault=None
        self.db.execute("INSERT INTO external_members VALUES(?,?,?)",(role,self.agent,"Fixture"))
        self.db.commit()
        self.profile=self.profiles[role]
        self.link=dict(companyId=self.company,profileId=self.profile,targetType="agent",targetId=self.agent,id=uid())
        self.links=[dict(self.link,targetType="gateway",id=uid(),targetId=uid()),self.link]
        self.row=dict(companyId=self.company,id=self.profile,status="active",defaultAction="deny",bindings=self.links)
        self.rows=[self.row,dict(self.row,id=self.profiles["hermes"],bindings=[])]
        self.info_path=self.prefix+"agents/"+self.agent+"/"+role+"-binding"

    def binding(self,bid):
        return dict(id=bid,status="pairing",connected=False,companyId=self.company,agentId=self.agent,
                    providerKind="grok_bot" if self.role=="grok" else "openai_dot") if bid else None

    def call(self,path,data=None,method=None):
        if data is not None or method=="DELETE":self.mutations.append((path,data,method))
        if path=="instance/settings/experimental":
            return dict(enableGrokBot=True,enableNativeRunner=True,enableOpenAiDot=True)
        if path==self.prefix+self.role+"-invitations":
            return dict(agent=dict(id=self.invited,name="Fixture"),binding=self.binding(self.bid))
        if path==self.info_path:
            if method=="DELETE":
                self.current=self.bid=None
                return {}
            if data is None:
                self.reads+=1
                bid=self.bid if self.reads==1 else self.current
                return dict(enabled=True,canConfigureConnection=True,resourceUrl=origin+"/mcp/runner",
                            binding=self.binding(bid))
            if self.fault=="replace":raise cloud.Problem("api.connection_changed")
            self.assertEqual(data,dict(replaceBindingId=self.current) if self.current else {})
            self.current=self.bid=uid()
            return dict(bindingId=self.bid,pairingCode="synthetic",expiresAt="2099-01-01T00:00:00Z")
        if path==self.prefix+"tools/profiles":
            if self.fault=="get":raise cloud.Problem("api.paperclip_auth")
            return dict(profiles=self.rows)
        base=self.prefix+"tools/profiles/"+self.profile
        if path in (base+"/bind",base+"/unbind"):
            self.assertEqual(data,dict(targetType="agent",targetId=self.agent))
            if path.endswith("/unbind"):self.links.remove(self.link)
            elif self.link in self.links or self.fault=="bind":raise cloud.Problem("api.connection_changed")
            else:self.links.append(self.link)
            return {}
        raise AssertionError(path)

    def invite(self):
        self.reads=0
        return cloud.handle(self.db,"invite",dict(provider=self.role))

    def denied(self):
        with self.assertRaises(cloud.Problem):self.invite()
        self.assertEqual(self.mutations,[])
        self.assertFalse(cloud._pending)

    def test_both_providers_renew_without_bind_or_cache(self):
        for role in ("dot","grok"):
            if role=="grok":self.setup_role(role)
            self.links.append(dict(self.link,targetId=uid(),id=uid()))
            before=copy.deepcopy(self.rows)
            for _ in range(2):
                old=self.current
                response=self.invite()
                self.assertNotEqual(response["binding"],old)
                self.assertEqual(response["agent"],self.agent)
                self.assertEqual(self.mutations.pop(),(self.info_path,dict(replaceBindingId=old),None))
                self.assertEqual(self.mutations,[])
                self.assertEqual(self.rows,before)
            self.assertEqual(cloud.handle(self.db,"guide",dict(provider=role))["binding"],self.current)
            self.assertNotIn("synthetic",str(self.db.execute("SELECT * FROM external_members").fetchall()))

    def test_revoked_gateway_only_or_missing_config_does_not_regrant(self):
        self.links.remove(self.link)
        self.denied()
        self.links.append(self.link)
        self.profiles.pop(self.role)
        self.denied()

    def test_foreign_inactive_malformed_and_duplicate_fail_closed(self):
        for field,value in (("companyId",uid()),("id",uid()),("status","disabled"),("defaultAction","allow"),
                            ("bindings",{}),("bindings",[])):
            with self.subTest(field=field),patch.dict(self.row,{field:value}):self.denied()
        for field,value in (("companyId",uid()),("profileId",uid()),("targetType","gateway"),("targetId",uid())):
            with self.subTest(field=field),patch.dict(self.link,{field:value}):self.denied()
        self.links.append(dict(self.link,id=uid()))
        self.denied()
        self.links.pop()
        self.rows[1]["bindings"]=[dict(self.link,id=uid(),profileId=self.rows[1]["id"])]
        self.denied()
        self.rows=[self.row,self.row]
        self.denied()

    def test_change_between_binding_reads_stops_before_replacement(self):
        for bid in (uid(),None):
            self.current=bid
            self.denied()

    def test_wrong_binding_subject_must_not_be_replaced(self):
        original=self.binding(self.bid)
        for change in (dict(agentId=uid()),dict(companyId=uid()),dict(providerKind="grok_bot"),dict(id=None)):
            with patch.object(self,"binding",return_value=dict(original,**change)):self.denied()

    def test_dot_invitation_cannot_switch_members(self):
        self.invited=uid()
        self.denied()
        self.assertEqual(cloud.member(self.db,self.role,None)[0],self.agent)

    def test_unknown_original_or_stale_request_cannot_replace_or_change_route(self):
        self.setup_role("grok")
        other=uid()
        self.db.execute("INSERT INTO grok_route VALUES(1,?)",(other,))
        self.db.commit()
        for opts in (dict(binding=uid()),dict(add="1",name="Another")):
            with self.assertRaises(cloud.Problem):
                cloud.handle(self.db,"invite",dict(provider="grok",route="shared",**opts))
            self.assertEqual(cloud.shared_bot(self.db),other)
            self.assertFalse(self.mutations)
        self.db.execute("DELETE FROM external_members WHERE kind='grok'")
        self.denied()
        self.assertIsNone(cloud.member(self.db,"grok",None))

    def test_auth_and_replace_conflict_do_not_fall_back_to_bind(self):
        self.fault="get"
        self.denied()
        self.fault="replace"
        with self.assertRaises(cloud.Problem):self.invite()
        self.assertEqual(self.mutations,[(self.info_path,dict(replaceBindingId=self.current),None)])
        self.assertFalse(cloud._pending)

    def test_first_code_failure_reuses_bound_profile_and_preserves_shared_bot(self):
        self.setup_role("grok")
        self.bid=self.current=None
        self.links.remove(self.link)
        other=uid()
        self.db.execute("INSERT INTO external_members VALUES(?,?,?)",("grok:"+other,other,"Other"))
        self.db.execute("INSERT INTO grok_route VALUES(1,?)",(other,))
        self.db.commit()
        request=dict(provider="grok",bot=self.agent,route="shared")
        self.fault="replace"
        with self.assertRaises(cloud.Problem):cloud.handle(self.db,"invite",request)
        self.assertEqual(cloud.shared_bot(self.db),other)
        self.assertIn(self.link,self.links)
        self.assertFalse(cloud._pending)
        self.fault=None
        self.assertEqual(cloud.handle(self.db,"invite",request)["phase"],"pairing")
        self.assertEqual(cloud.shared_bot(self.db),self.agent)
        self.assertEqual([p.split("/")[-1] for p,_,_ in self.mutations],["bind","grok-binding","grok-binding"])
        self.assertEqual(cloud.member(self.db,"grok",other)[1],"Other")

    def test_rotating_existing_pairing_keeps_the_shared_bot(self):
        self.setup_role("grok")
        self.db.execute("INSERT INTO grok_route VALUES(1,?)",(self.agent,))
        self.db.execute("INSERT INTO external_members VALUES(?,?,?)",("grok:other",uid(),"Other"))
        self.db.commit()
        for extra in (dict(route="named"),{}):
            pair=cloud.handle(self.db,"invite",dict(provider="grok",bot=self.agent,binding=self.bid,**extra))
            self.assertEqual(pair["phase"],"pairing")
            self.assertEqual(cloud.shared_bot(self.db),self.agent)

    def test_stale_shared_route_does_not_replace_new_choice(self):
        self.setup_role("grok")
        self.bid=self.current=None
        other=uid()
        self.db.execute("INSERT INTO grok_route VALUES(1,?)",(other,))
        with self.assertRaises(cloud.Problem):
            cloud.handle(self.db,"invite",dict(provider="grok",bot=self.agent,route="shared",previousShared=""))
        self.assertEqual(cloud.shared_bot(self.db),other)
        self.assertFalse(self.mutations)

    def test_enrollment_pins_binding_without_waiting_for_a_status_reader(self):
        with patch.multiple(cloud.public_site,ENABLED=True,origin=lambda:origin):
            cloud.link_schema(self.db)
            pair=self.invite()
            self.assertEqual(self.db.execute("SELECT runner_origin,runner_binding FROM external_members").fetchone(),
                             (origin,pair["binding"]))

    def test_first_read_empty_then_drift_does_not_switch_shared_bot(self):
        self.setup_role("grok")
        other=uid()
        self.db.execute("INSERT INTO grok_route VALUES(1,?)",(other,))
        self.db.commit()
        self.bid=None
        self.current=uid()
        with self.assertRaises(cloud.Problem):
            cloud.handle(self.db,"invite",dict(provider="grok",bot=self.agent,route="shared"))
        self.assertEqual(cloud.shared_bot(self.db),other)
        self.assertFalse(self.mutations)

    def test_first_with_incomplete_existing_config_is_not_unconfigured(self):
        self.bid=self.current=None
        self.profiles.pop(self.role)
        self.denied()

    def test_stale_after_disconnect_cannot_reinvite_or_restore_access(self):
        for role in ("dot","grok"):
            if role=="grok":self.setup_role(role)
            old=self.bid
            request=dict(provider=role,bot=self.agent,binding=old)
            cloud.handle(self.db,"disconnect",request)
            self.mutations.clear()
            with self.assertRaisesRegex(cloud.Problem,"api.connection_changed"):
                cloud.handle(self.db,"invite",request)
            self.assertEqual(self.mutations,[])
            self.assertNotIn(self.link,self.links)
            self.assertIsNone(self.bid)
            new=self.invite()["binding"]
            self.assertNotEqual(new,old)
            if role=="dot":
                self.assertNotIn(self.link,self.links)
                self.assertFalse(any(path.endswith("/bind") for path,_,_ in self.mutations))
            else:self.assertIn(self.link,self.links)
            request["binding"]=new
            self.assertNotEqual(cloud.handle(self.db,"invite",request)["binding"],new)

    def test_revoke_resumes_after_delete_and_does_not_clear_replacement_route(self):
        self.setup_role("grok")
        self.db.execute("INSERT INTO grok_route VALUES(1,?)",(self.agent,))
        self.db.commit()
        def interrupted(path,data=None,method=None):
            reply=self.call(path,data,method)
            if method=="DELETE":raise TimeoutError()
            return reply
        form=dict(provider="grok",bot=self.agent,binding=self.bid)
        with patch.object(cloud,"management",return_value=(self.prefix,interrupted)):
            with self.assertRaises(TimeoutError):cloud.handle(self.db,"disconnect",form)
        state=cloud.handle(self.db,"state",form)
        self.assertTrue(state.get("cleanup"))
        self.assertIsNone(cloud.shared_bot(self.db))
        with self.assertRaises(cloud.Problem):self.invite()
        other=uid()
        self.db.execute("INSERT OR REPLACE INTO grok_route VALUES(1,?)",(other,))
        self.assertTrue(cloud.handle(self.db,"disconnect",form)["ok"])
        self.assertEqual(cloud.shared_bot(self.db),other)
        self.assertNotIn(self.link,self.links)
        self.assertEqual(sum(method=="DELETE" for _,_,method in self.mutations),1)

    def test_revoke_does_not_unbind_replacement_grant(self):
        def interrupted(path,data=None,method=None):
            if path.endswith("/unbind"):raise TimeoutError()
            return self.call(path,data,method)
        form=dict(provider="dot",bot=self.agent,binding=self.bid)
        with patch.object(cloud,"management",return_value=(self.prefix,interrupted)):
            with self.assertRaises(TimeoutError):cloud.handle(self.db,"disconnect",form)
        self.link["id"]=uid()
        state=cloud.handle(self.db,"state",form)
        self.assertTrue(state.get("cleanup"))
        with self.assertRaises(cloud.Problem):cloud.handle(self.db,"disconnect",form)
        self.assertIn(self.link,self.links)

    def test_explicit_stale_id_checked_before_invitation_or_settings_write(self):
        for local in (True,False):
            if not local:self.db.execute("DELETE FROM external_members")
            def read(path,data=None,method=None):
                if data is not None or method is not None:raise AssertionError(path)
                if path=="instance/settings/experimental":return {}
                self.assertEqual(path,self.info_path)
                return self.call(path)
            with patch.object(cloud,"management",return_value=(self.prefix,read)):
                with self.assertRaisesRegex(cloud.Problem,"api.connection_changed"):
                    cloud.handle(self.db,"invite",dict(provider=self.role,binding=uid()))
            self.assertFalse(self.mutations)

    def test_legacy_and_resumed_dot_do_not_bind(self):
        self.bid=self.current=None
        self.links.remove(self.link)
        for local in (True,False):
            if not local:
                self.db.execute("DELETE FROM external_members")
                self.db.execute("DELETE FROM dot_first")
            self.bid=self.current=None
            self.mutations.clear()
            invite=self.invite()
            self.assertEqual(invite["phase"],"pairing")
            self.assertEqual([path for path,_,_ in self.mutations],[self.info_path])
            self.assertEqual(cloud.dot_receipt(self.db)[3],"unbound")
            cloud._pending.clear()
            old=self.bid
            self.assertNotEqual(self.invite()["binding"],old)
            self.assertEqual([path for path,_,_ in self.mutations],[self.info_path]*2)
            self.assertNotIn(self.link,self.links)

    def test_invitation_created_but_reply_lost_does_not_bind(self):
        self.db.execute("DELETE FROM external_members")
        self.bid=self.current=None
        self.links.remove(self.link)
        created=False
        def native(path,data=None,method=None):
            nonlocal created
            if path==self.prefix+"dot-invitations" and not created:
                if data is None:return None
                created=True
                raise TimeoutError
            return self.call(path,data,method)
        with patch.object(cloud,"management",return_value=(self.prefix,native)):
            with self.assertRaises(TimeoutError):self.invite()
            self.assertEqual(self.invite()["phase"],"pairing")
            self.assertEqual([path for path,_,_ in self.mutations],[self.info_path])
            self.assertEqual(cloud.dot_receipt(self.db)[3],"unbound")
            cloud._pending.clear()
            old=self.bid
            self.assertNotEqual(self.invite()["binding"],old)
            self.assertEqual([path for path,_,_ in self.mutations],[self.info_path]*2)

    def test_first_disconnect_reconnect_and_unexpected_bind_conflict(self):
        self.setup_role("grok")
        self.db.execute("DELETE FROM external_members")
        self.bid=self.current=None
        self.links.remove(self.link)
        self.fault="bind"
        with self.assertRaises(cloud.Problem):self.invite()
        self.assertEqual(len(self.mutations),1)
        self.assertTrue(self.mutations.pop()[0].endswith("/bind"))
        self.fault=None
        pair=self.invite()
        self.assertEqual(pair["phase"],"pairing")
        cloud.handle(self.db,"disconnect",dict(provider=self.role,bot=self.agent,binding=pair["binding"]))
        self.assertNotIn(self.link,self.links)
        self.assertTrue(self.invite()["binding"])
        self.assertEqual([p.split("/")[-1] for p,_,_ in self.mutations],
                         ["bind","grok-binding","grok-binding","unbind","bind","grok-binding"])

    def test_empty_first_dot_rotation_stale_and_one_shot(self):
        self.db.execute("DELETE FROM external_members")
        self.bid=self.current=None
        self.links.remove(self.link)
        orig=self.call
        created=False
        active=False
        status="idle"
        installs=[]
        connection=uid()
        proof=json.dumps(dict(connection=connection,company=self.company,installs=[]))
        def native(path,data=None,method=None):
            nonlocal created
            if path==self.prefix+"dot-invitations":
                if data is not None:created=True
                if not created:return None
            if path=="tool-connections/"+connection+"/installs":
                if method=="PUT":
                    self.assertFalse(installs)
                    self.assertEqual(data,dict(installs=[dict(targetType="agent",targetId=self.agent)]))
                    installs.append(dict(data["installs"][0],id=uid(),companyId=self.company,connectionId=connection))
                return dict(connectionId=connection,installs=installs)
            r=orig(path,data,method)
            if path==self.info_path and active and data is None:
                r.update(agentLifecycleState="ready",agentStatus=status)
                r["binding"].update(status="ready",connected=True,subscriptionVerified=True,subscriptionExpired=False,wakeVerified=True)
            return r
        self.enterContext(patch.object(cloud,"management",return_value=(self.prefix,native)))
        empty=self.enterContext(patch.object(cloud,"dot_empty",return_value=proof))
        empty.side_effect=TimeoutError
        with self.assertRaises(TimeoutError):self.invite()
        self.assertEqual(cloud.dot_receipt(self.db)[2:4],(None,"initial"))
        empty.side_effect=None
        def approval(path,data=None,method=None):
            if path.startswith("approvals/"):return dict(id=path.split("/")[-1],companyId=self.company,status="pending",payload=dict(agentId=self.agent))
            result=native(path,data,method)
            if path==self.prefix+"dot-invitations" and result:result["approvalId"]=uid()
            return result
        with patch.object(cloud,"management",return_value=(self.prefix,approval)):
            self.assertEqual(self.invite()["phase"],"approval")
        self.fault="replace"
        with self.assertRaises(cloud.Problem):self.invite()
        self.assertEqual(cloud.dot_receipt(self.db)[3],"initial")
        self.fault=None
        old=self.invite()
        cloud._pending.clear()
        new=self.invite()
        self.assertFalse(installs)
        self.assertFalse(any(path.endswith("/bind") for path,_,_ in self.mutations))
        def install(pair):
            cloud.handle(self.db,"install-dot",dict(provider="dot",bot=self.agent,binding=pair["binding"]))
        with self.assertRaises(cloud.Problem):install(new)
        active=True
        with self.assertRaises(cloud.Problem):install(old)
        self.assertTrue(cloud.handle(self.db,"state",dict(provider="dot"))["offerDotTools"])
        status="paused"
        with self.assertRaises(cloud.Problem):install(new)
        self.assertFalse(installs)
        status="idle"
        install(new)
        self.assertEqual(len(installs),1)
        self.assertEqual(cloud.handle(self.db,"state",dict(provider="dot"))["dotTools"],"installed")
        installs.clear()  # removed in native UI
        self.assertNotEqual(cloud.handle(self.db,"state",dict(provider="dot")).get("dotTools"),"installed")
        with self.assertRaises(cloud.Problem):install(new)
        self.assertNotIn("offerDotTools",self.invite())
        self.assertFalse(installs)

    def test_reconcile_interrupted_uninstall_by_original_id_only(self):
        self.db.execute("CREATE TABLE dot_first(agent,binding,proof,state,installation)")
        self.bid=self.current=None
        b,cid,i=uid(),uid(),uid()
        proof=json.dumps(dict(company=self.company,connection=cid,installs=[]))
        self.db.execute("INSERT INTO dot_first VALUES(?,?,?,'revoking',?)",(self.agent,b,proof,i))
        row=dict(companyId=self.company,connectionId=cid,targetType="agent",targetId=self.agent,id=i)
        installs=[row]
        def native(path,data=None,method=None):
            if path=="tool-connections/"+cid+"/installs":
                if method=="PUT":
                    self.assertEqual(installs,[row])
                    self.assertEqual(data,{"installs":[]})
                    installs.clear()
                return dict(connectionId=cid,installs=installs)
            return self.call(path,data,method)
        self.enterContext(patch.object(cloud,"management",return_value=(self.prefix,native)))
        def retry():return cloud.handle(self.db,"disconnect",dict(provider="dot",bot=self.agent,binding=b))
        with self.assertRaises(cloud.Problem):self.invite()
        for foreign in ([dict(row,id=uid())],[dict(row,targetId=uid())],[row,dict(row,id=uid())]):
            installs[:]=foreign
            with self.assertRaises(cloud.Problem):retry()
            self.assertEqual(installs,foreign)
        installs[:]=[row]
        self.assertTrue(retry()["ok"])
        self.assertFalse(installs)
        self.assertEqual(cloud.dot_receipt(self.db)[3],"revoked")
        self.assertFalse(self.mutations)


if __name__=="__main__":unittest.main()
