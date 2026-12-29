"""An incomplete installation may switch to a domain without changing credentials."""
import json
import io
import os
import shutil
import subprocess
from contextlib import redirect_stdout
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import install


class BootstrapOrigin(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.state = self.root / ".local" / "instance.json"
        self.state.parent.mkdir()
        self.saved = dict(project="cogniva", port="18231", origin="https://192.0.2.1")
        self.enterContext(patch.multiple(install, create=True, ROOT=self.root,
            project="cogniva", port="18231", origin="https://desk.example",
            instance=self.state, saved=self.saved))

    def test_first_install(self):
        install.remember_instance()
        self.assertEqual(json.loads(self.state.read_text()), dict(self.saved, origin=install.origin))

    def test_resume_and_repeat(self):
        self.state.write_text(json.dumps(self.saved))
        (self.root / ".https-pending").write_text("desk.example import\n")
        install.remember_instance()
        install.remember_instance()
        self.assertEqual(json.loads(self.state.read_text()), dict(self.saved, origin=install.origin))

    def test_existing_live_site(self):
        self.state.write_text(json.dumps(self.saved))
        install.remember_instance()
        self.assertEqual(json.loads(self.state.read_text()), self.saved)

    def test_ports_and_live_login_address(self):
        (self.root/".release").touch()
        with patch.dict(os.environ, COGNIVA_LANG="en", COGNIVA_HTTP_PORT="18080", COGNIVA_HTTPS_PORT="18443"), \
                patch.multiple(install,port="19123",origin="https://1.1.1.1:18443"):
            install.remember_instance()
            self.assertEqual(json.loads(self.state.read_text()),dict(project="cogniva",port="19123",
                             origin="https://1.1.1.1:18443",httpPort=18080,httpsPort=18443))
            for url in ("http://1.1.1.1:18080","http://desk.example:18080","https://desk.example:18443"):
                output=io.StringIO()
                with patch.object(install,"dc",return_value=url+"\n") as dc, redirect_stdout(output):
                    install.login_info()
                self.assertIn(url,output.getvalue())
                self.assertNotIn(install.origin,output.getvalue())
                self.assertNotIn("during setup",output.getvalue())
                self.assertEqual("unencrypted" in output.getvalue(),url.startswith("http://"))
                dc.assert_called_once_with("exec","-T","web","python","-IB","/app/ops/public_site.py","origin",capture=True)

    def test_commit_only_verified_port_and_recall_retry_time(self):
        (self.root/".release").touch()
        (self.root/".access-ports").write_text("8080 8443 19000\n")
        self.state.write_text(json.dumps(self.saved))
        current="http://192.0.2.1:8080"
        retry="2099-01-01 02:00:00 UTC"
        with patch.dict(os.environ,COGNIVA_LANG="en",COGNIVA_HTTP_PORT="8080",COGNIVA_HTTPS_PORT="8443",
                        COGNIVA_CONFIRMED_URL=current,COGNIVA_REASON="limit",COGNIVA_RETRY_UTC=retry), \
             patch.multiple(install,port="19000",origin="https://192.0.2.1:8443"), \
             patch.object(install,"current_address",side_effect=["http://192.0.2.1",current]),redirect_stdout(io.StringIO()):
            with self.assertRaises(RuntimeError):install.login_info()
            self.assertEqual(json.loads(self.state.read_text()),self.saved)
            install.login_info()
        record=json.loads(self.state.read_text())
        self.assertEqual((record["port"],record["httpPort"],record["httpsPort"]),("19000",8080,8443))
        for value in (current,"http://other.example:8080","https://192.0.2.1:8443"):
            output=io.StringIO()
            with patch.object(install,"saved",record),patch.object(install,"current_address",return_value=value),redirect_stdout(output):
                install.login_info()
            self.assertEqual(retry in output.getvalue(),value==current)

    def test_reconnect_before_instance_saved(self):
        (self.root/".release").touch()
        with patch.object(install,"origin",""), patch.object(install,"dc",return_value="http://1.1.1.1:8080"):
            self.assertEqual(install.current_address(),"http://1.1.1.1:8080")

    def test_local_login_stays_local(self):
        with patch.multiple(install,create=True,origin="",address="http://127.0.0.1:18231/"), patch.object(install,"dc") as dc:
            self.assertEqual(install.current_address(),install.address)
            dc.assert_not_called()


@unittest.skipUnless(shutil.which("bash") and shutil.which("python3"),"Bash and Python 3 required")
class Access(unittest.TestCase):
    script=(Path(install.__file__).parent/"install.sh").read_text("utf8")
    helpers=script[script.index("msg()"):script.index("main() {")]
    loop=script[script.index("    local code timing"):script.index('        printf \'%s %s\\n\' "$attempt"')].replace(">/dev/tty",">login")+"""
        if [[ $case == trust || $case == ambiguous || $case == chain ]] && ((i==1)); then SECONDS=95; continue; fi
        exit 42
    done
"""
    def shell(self,body,tmp):
        code="""set -euo pipefail
python3(){ command python3 -X utf8 "$@"; }
lang=en watcher= failed=1
""" + self.helpers + body
        Path(tmp,"fixture.sh").write_text(code,encoding="utf8",newline="\n")
        return subprocess.run([shutil.which("bash"),"fixture.sh"],cwd=tmp,capture_output=True,encoding="utf8",timeout=12)

    @unittest.skipUnless(os.name == "posix", "Needs a pseudo-terminal")
    def test_piped_bootstrap_sizes_from_the_terminal(self):
        import pty
        # A piped sudo session has a terminal for output but not for script input.
        master, slave = pty.openpty()
        try:
            for tput, expected in (("[[ -t 0 ]] && echo 42", "41"), ("return 1", "79")):
                code = self.helpers + """
lang=en log= TERM=xterm
tput() { %s; }
begin 1 check Check hint Hint
echo "$boot_width" >&3
""" % tput
                result = subprocess.run(["bash", "-c", "exec 3>&1 1>&2; source /dev/stdin"],
                                        input=code, stdout=subprocess.PIPE, stderr=slave,
                                        text=True, timeout=5)
                self.assertEqual(result.returncode, 0)
                self.assertEqual(result.stdout.strip(), expected)
        finally:
            os.close(slave)
            os.close(master)

    def test_free_saved_ports_do_not_prompt(self):
        with tempfile.TemporaryDirectory() as tmp:
            local=Path(tmp)/".local"
            local.mkdir()
            for record,expected in [({"port":"18231"},"80 443 18231"),
                                    ({"port":"19000","httpPort":18080,"httpsPort":18443},"18080 18443 19000")]:
                (local/"instance.json").write_text(json.dumps(record))
                result=self.shell("""
dir=. prior=previous
port_free(){ return 0; }
choose_port(){ exit 77; }
access_ports
echo "$COGNIVA_HTTP_PORT $COGNIVA_HTTPS_PORT $COGNIVA_PORT"
""",tmp)
                self.assertEqual(result.returncode,0,result.stderr)
                self.assertEqual(result.stdout.strip(),expected)

    def test_repair_external_conflict_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp,".access-ports").write_bytes(b"80 443 18231\n")
            body="""
prior=previous dir=.
port_free(){ [[ $1 == 9443 ]]; }
docker(){
 case "$*" in
  *" ps "*|ps*) echo abc ;;
  *" 80/tcp"*) echo 0.0.0.0:80 ;;
  *"443/tcp"*) echo 0.0.0.0:8443 ;;
  *"8080/tcp"*) echo 127.0.0.1:18231 ;;
  *) return 2 ;;
 esac
}
access_ports <<'ANS'
9443
ANS
echo "$COGNIVA_HTTP_PORT $COGNIVA_HTTPS_PORT $COGNIVA_PORT"
"""
            with patch.object(self,"helpers",self.helpers.replace(">/dev/tty",">&2").replace("</dev/tty","")):
                result=self.shell(body,tmp)
            self.assertEqual(result.returncode,0,result.stderr)
            self.assertEqual(result.stdout.strip(),"80 9443 18231")
            self.assertEqual(result.stderr.count("Choose another"),1)

    def test_conflicts_only(self):
        # Feed the tty from stdin in this fixture. No system command or host port is touched.
        with tempfile.TemporaryDirectory() as tmp:
            for busy,expected in [("", "80 443 18231"),("80 443 18231","18080 18443 19001")]:
                body="""
prior= dir=.
port_free(){ [[ " $busy " != *" $1 "* ]]; }
access_ports <<'ANS'
18231
443
18080
18080
18443
19001
ANS
echo "$COGNIVA_HTTP_PORT $COGNIVA_HTTPS_PORT $COGNIVA_PORT"
"""
                with patch.object(self,"helpers",self.helpers.replace(">/dev/tty",">&2").replace("</dev/tty","")):
                    result=self.shell("busy='"+busy+"'\n"+body,tmp)
                self.assertEqual(result.returncode,0,result.stderr)
                self.assertEqual(result.stdout.strip(),expected)
                self.assertEqual("Choose another" in result.stderr,bool(busy))

    def test_probe_modes(self):
        for case,marker,original,rc,timing,failed,switched in [
            ("unrelated","first-ip","https://1.1.1.1:18443",35,"0",True,False),
            ("denied","first-ip","https://1.1.1.1:18443",35,"0",False,True),
            ("network","first-ip","https://1.1.1.1:18443",35,"0",True,False),
            ("chain","first-ip","https://1.1.1.1:18443",60,"0",True,False),
            ("trust","first-ip","https://1.1.1.1:18443",60,"0",True,False),
            ("ambiguous","first-ip","https://1.1.1.1:18443",35,"0",True,False),
            ("stale","first-ip","https://1.1.1.1:18443",35,"0",True,False),
            ("running","first-ip","https://1.1.1.1:18443",35,"0",True,False),
            ("429","first-ip","https://1.1.1.1:18443",28,"0.000000",False,True),
            ("issuance","first-ip","https://1.1.1.1:18443",28,"0.000000",False,True),
            ("issuance","first-ip","https://1.1.1.1:18443",35,"0",False,True),
            ("429","first-ip","https://1.1.1.1:18443",28,"0.123000",True,False),
            ("timeout","first-ip","https://1.1.1.1:18443",28,"0",True,False),
            ("429","ip","https://1.1.1.1:18443",28,"0",True,False),
            ("429","","https://1.1.1.1:18443",35,"0",True,False),
            ("backend","first-ip","https://1.1.1.1:18443",0,"0.03",True,False),
            ("ok","","http://desk.example:18080",0,"0",False,False),
            ("ok","","https://desk.example:18443",0,"0.03",False,False)]:
            with self.subTest(case=case,marker=marker,original=original,timing=timing), tempfile.TemporaryDirectory() as tmp:
                folder=Path(tmp)
                if marker:(folder/".https-pending").write_text(marker+"\n")
                args=f"case={case} original={original} rc_fixture={rc} elapsed={timing}\n"
                body=r"""
pending=ip issuance_start=100 retry_utc=
if [[ $case == running ]]; then pending=; fi
domain=1.1.1.1 SITE_TYPE=ip COGNIVA_HTTP_PORT=18080 COGNIVA_HTTPS_PORT=18443
COGNIVA_ORIGIN=https://1.1.1.1:18443 work=. log=log i=0
site_command(){
    if [[ $1 == origin ]]; then echo "$original"; else echo "$1" >>events; echo http://1.1.1.1:18080; fi
}
python3(){
    if [[ $* == *login-info ]]; then
        echo "$COGNIVA_LANG|$COGNIVA_REASON|$COGNIVA_ELAPSED"
        printf '%s' "$COGNIVA_RETRY_UTC" >retry_utc
        return
    fi
    command python3 -X utf8 "$@"
}
docker(){
    if [[ $case == denied ]]; then
        echo '{"ts":102,"logger":"tls.obtain","identifier":"1.1.1.1","error":"HTTP 400 urn:ietf:params:acme:error:rejectedIdentifier"}'
    elif [[ $case == unrelated ]]; then
        echo '{"ts":102,"logger":"tls.obtain","identifier":"1.1.1.1","error":"request 429 timed out"}'
    elif [[ $case == network ]]; then
        echo '{"ts":102,"logger":"tls.obtain","identifier":"1.1.1.1","error":"GET https://acme-v02.example/directory: i/o timeout"}'
    elif [[ $case == stale ]]; then
        echo '{"ts":90,"logger":"tls.obtain","identifier":"1.1.1.1","error":"HTTP 429 rateLimited"}'
    elif [[ $case == 429 || $case == running ]]; then
        echo '{"ts":102,"logger":"tls.obtain","identifier":"1.1.1.1","error":"HTTP 429 rateLimited retry after 2099-01-01 02:00:00 UTC"}'
    elif [[ $case == issuance || $case == chain ]]; then
        echo '{"ts":102,"logger":"tls.obtain","msg":"will retry","error":"[1.1.1.1] Obtain: ACME challenge failed"}'
    fi
}
curl(){
    echo "$*" >>calls
    if [[ $case == chain && $i == 2 ]]; then rc_fixture=35; fi
    if [[ $current_url == https:* && $rc_fixture != 0 ]]; then echo "000 $elapsed"; return "$rc_fixture"; fi
    if [[ $case == backend ]]; then echo '503 0.1'; return; fi
    echo '"ok" Cogniva' >probe
    echo "200 $elapsed"
}
probe_loop(){
""" +self.loop+"\n}\nprobe_loop\n"
                result=self.shell(args+body,tmp)
                self.assertEqual(result.returncode!=0,failed,result.stderr)
                self.assertEqual((folder/"events").exists(),switched,result.stderr)
                calls=(folder/"calls").read_text()
                host=original.split("//")[1]
                self.assertIn("--connect-to "+host+":127.0.0.1:"+host.split(":")[1],calls)
                self.assertNotIn("429",result.stdout+result.stderr)
                progress=json.loads((folder/"progress").read_text("utf8"))
                self.assertEqual(progress["step"],9)
                self.assertNotRegex(progress["note"],r"[\u4e00-\u9fff]|429|curl")
                if not failed:
                    reason="limit" if switched and case=="429" else "initial" if switched else "http" if original.startswith("http:") else ""
                    self.assertRegex((folder/"login").read_text().strip(),rf"^en\|{reason}\|\d+$")
                    self.assertEqual((folder/"retry_utc").read_text(),"2099-01-01 02:00:00 UTC" if reason=="limit" else "")
                    if reason=="limit":self.assertIn("ACME 429",(folder/"log").read_text("utf8"))
                else:
                    self.assertFalse((folder/"login").exists())
                if switched:
                    self.assertIn("http://1.1.1.1:18080/api/health",calls)
                    self.assertIn("http://1.1.1.1:18080/",calls)
                if case in ("backend","chain","trust") or timing=="0.123000":
                    self.assertFalse((folder/".https-pending").exists())

    def test_bootstrap_elapsed_and_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(self,"helpers",self.helpers.replace("read -r -t 0.2","read -r -t 0.05").replace("last=$SECONDS","last=-1")):
                result=self.shell("""
log=log boot_tty=1 boot_width=79 boot_step=4
slow(){ echo waiting; sleep 0.4; return 37; }
quiet slow
""",tmp)
            self.assertEqual(result.returncode,37,result.stderr)
            self.assertIn("Installing",result.stdout)
            self.assertNotIn("waiting",result.stdout)
            self.assertEqual(Path(tmp,"log").read_text().strip(),"waiting")

    def test_native_bootstrap_progress(self):
        with tempfile.TemporaryDirectory() as tmp:
            result=self.shell(r"""
work=. log=log boot_tty=1 boot_width=99 boot_step=2 boot_label=Runtime
apt-get(){ echo 'pmstatus:pkg:42.1:example' >&3; sleep 0.7; }
apt_run install
boot_step=3 boot_label=Address
curl(){ sleep 0.8; echo 1.1.1.1; }
public_ip(){ cat; }
boot_run lookup_address fixture
[[ $(cat ip) == 1.1.1.1 ]]
boot_step=4 boot_label=Cogniva archive=fixture
curl(){
    printf 'HTTP/2 302\r\nContent-Length: 7\r\nLocation: private\r\nHTTP/2 200\r\ncontent-length: 8\r\n\r\n'
    printf abcd >fixture
    sleep 0.8
    return 23
}
boot_source=archive quiet archive_download
""",tmp)
            self.assertEqual(result.returncode,23,result.stderr)
            self.assertIn("Install 42%",result.stdout)
            self.assertIn("50%",result.stdout)
            self.assertGreaterEqual(result.stdout.count("●"),2)
            self.assertNotIn("private",result.stdout+Path(tmp,"log").read_text())
            self.assertNotIn("1.1.1.1",result.stdout)

    def test_language_and_literal_notes(self):
        for override,locale,language,want in [("","","C","zh"),("","","en_US.UTF-8","en"),
                ("","en_GB.UTF-8","zh_CN","en"),("zh","","en_US","zh"),("en","C","zh_CN","en")]:
            with self.subTest(lang=override,locale=locale,language=language),tempfile.TemporaryDirectory() as tmp:
                note='测试 "note" | \\ \nend'
                body=f"COGNIVA_LANG={override} LC_ALL={locale} LANG={language}\n"
                body+=self.script[self.script.index('case "'):self.script.index("version=")]
                body+="work=. log=\n"+next(line for line in self.script.splitlines() if "begin 1 " in line)
                body+="\ncheckpoint '"+note+"'\n"
                result=self.shell(body,tmp)
                self.assertEqual(result.returncode,0,result.stderr)
                self.assertIn("1. "+("检查系统环境" if want=="zh" else "Check system"),result.stdout)
                self.assertIn("[··", result.stdout)
                self.assertEqual(json.loads((Path(tmp)/"progress").read_text("utf8")),dict(step=9,note=note))
