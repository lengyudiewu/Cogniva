"""Synthetic MCP calls. Exercise the real role, path and result checks without network or secrets."""
from contextlib import nullcontext
import hashlib
import io
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
from urllib.error import HTTPError, URLError

sys.path[:0]=[str(Path(__file__).resolve().parents[1]/"ops"),str(Path(__file__).resolve().parents[1])]
import knowledge, team, viking

DOC=viking.LIBRARY+"/example.md"
SKILL=knowledge.SKILLS+"/example/SKILL.md"
PRIVATE="viking://user/other/secret.md"
MARK="synthetic-content-only"
UNAVAILABLE=dict(ok=False,code="knowledge_unavailable",retryable=False,
                 message="No shared content was returned. Do not retry or infer whether the item exists. Do not cite it.")
FAILED=dict(ok=False,code="knowledge_read_failed",retryable=False,
            message="The read could not be completed. No content was obtained. Do not retry or cite this source.")

def failure(url,status,code,raw=None):
    body=json.dumps(dict(status="error",error=dict(code=code,message=MARK,details=dict(uri=DOC,retryable=True)))).encode()
    return HTTPError(url,status,MARK,{},io.BytesIO(body if raw is None else raw))

class KnowledgeRead(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(team,"team_key",return_value="fixture"))
        self.vault=self.enterContext(patch.object(viking,"vault",return_value="fixture"))
        self.open=self.enterContext(patch.object(viking,"build_opener")).return_value.open

    def call(self,uri=DOC,name="knowledge_read",role="dot",args=None):
        request=dict(jsonrpc="2.0",id=8,method="tools/call",
                     params=dict(name=name,arguments=dict(uri=uri) if args is None else args))
        raw=json.dumps(request).encode()
        env=dict(PATH_INFO="/internal/team/"+role,REQUEST_METHOD="POST",CONTENT_LENGTH=str(len(raw)),
                 HTTP_AUTHORIZATION="Bearer fixture")
        env["wsgi.input"]=io.BytesIO(raw)
        headers=[]
        body=b"".join(team.upstream(env,lambda status,h:headers.append((status,h)),nullcontext))
        self.assertEqual(headers,[("200 OK",[("Content-Type","application/json"),("Cache-Control","no-store")])])
        reply=json.loads(body)
        self.assertEqual(reply,dict(jsonrpc="2.0",id=8,result=reply["result"]))
        return reply["result"]

    def expect(self,expected,**kw):
        result=self.call(**kw)
        self.assertEqual(result,dict(content=[dict(type="text",text=json.dumps(expected,ensure_ascii=False))]))
        if expected.get("ok") is False:
            for hidden in (MARK,DOC,SKILL,PRIVATE,"sha256","403","404","existing task"):
                self.assertNotIn(hidden,str(result))

    def test_unshared_withdrawn_missing_and_skill_have_one_result(self):
        for role in team.ROLES:
            for uri in (DOC,SKILL):
                for status,code in [(403,"PERMISSION_DENIED"),(404,"NOT_FOUND")]:
                    with self.subTest(role=role,uri=uri,status=status):
                        self.open.reset_mock()
                        self.vault.reset_mock()
                        def deny(request,timeout):
                            raise failure(request.full_url,status,code)
                        self.open.side_effect=deny
                        self.expect(UNAVAILABLE,role=role,uri=uri)
                        self.open.assert_called_once()
                        self.vault.assert_called_once_with("ov-"+role)
                        req=self.open.call_args.args[0]
                        self.assertEqual(req.get_method(),"GET")
                        self.assertEqual(req.get_header("X-openviking-agent"),role)

    def test_local_path_denial_does_not_probe_other_roots(self):
        for uri in (PRIVATE,viking.INBOX+"/unknown/report.md",viking.LIBRARY+"/../escape.md"):
            self.expect(UNAVAILABLE,uri=uri)
        self.open.assert_not_called()

    def test_vault_and_auth_failures_do_not_imply_absence(self):
        for status,code in [(403,"PERMISSION_DENIED"),(404,"NOT_FOUND"),(401,"UNAUTHENTICATED")]:
            self.vault.side_effect=failure("http://vault.invalid/fixture",status,code)
            self.expect(FAILED)
        self.open.assert_not_called()

    def test_untrusted_http_and_network_failures_do_not_retry_or_disclose(self):
        url=viking.SERVICE+"/api/v1/content/read?uri=example"
        for exc in (failure(url,401,"UNAUTHENTICATED"),failure(url,403,"UNAUTHENTICATED"),
                    failure(url,404,"PERMISSION_DENIED"),failure(url,404,None,b"missing"),
                    failure(url,403,None,b'{"status":"ok","error":{"code":"PERMISSION_DENIED"}}'),
                    failure(url,403,None,b"x"*8500),failure(url,429,"RESOURCE_EXHAUSTED"),
                    failure(url,500,"PERMISSION_DENIED"),failure(url,503,"UNAVAILABLE"),
                    failure(url,504,"DEADLINE_EXCEEDED"),URLError(MARK),TimeoutError(MARK)):
            with self.subTest(fault=type(exc).__name__):
                self.open.reset_mock()
                self.open.side_effect=exc
                self.expect(FAILED)
                self.open.assert_called_once()

    def test_bad_success_envelopes_do_not_return_body(self):
        for raw in (b"invalid",b'{"status":"ok","result":null}',
                    json.dumps(dict(status="error",result=MARK)).encode()):
            self.open.return_value=io.BytesIO(raw)
            self.expect(FAILED)

    def test_success_and_withdrawal_never_reuse_earlier_text(self):
        for uri,kind,content in [(DOC,"document",MARK),(SKILL,"skill",dict(content=MARK))]:
            self.open.side_effect=None
            self.open.return_value=io.BytesIO(json.dumps(dict(status="ok",result=content)).encode())
            self.expect(dict(uri=uri,content=MARK,author="owner",kind=kind,
                             sha256=hashlib.sha256(MARK.encode()).hexdigest()),uri=uri)
            def withdrawn(request,timeout):
                raise failure(request.full_url,403,"PERMISSION_DENIED")
            self.open.side_effect=withdrawn
            self.expect(UNAVAILABLE,uri=uri)

    def test_other_tools_keep_mcp_errors_and_delegate_cycle(self):
        for tool,status,raw,text in [
            ("knowledge_find",403,b"","Member action not confirmed. Check the existing task before retrying."),
            ("knowledge_share",503,b"","Member action not confirmed. Check the existing task before retrying."),
            ("delegate",409,b'{"code":"delegation_cycle"}',
             "Paperclip refused a delegation cycle. Reply on the current task instead. Do not reassign it.")]:
            with patch.object(team,"execute",side_effect=failure("http://fixture.invalid",status,None,raw)):
                self.assertEqual(self.call(name=tool,role="hermes"),dict(isError=True,content=[dict(type="text",text=text)]))
        with patch.object(team,"execute",side_effect=TimeoutError(MARK)):
            self.assertEqual(self.call(name="members"),dict(isError=True,content=[dict(type="text",text="Member action not confirmed")]))

if __name__=="__main__":
    unittest.main()
