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
        with patch.dict(os.environ, COGNIVA_HTTP_PORT="18080", COGNIVA_HTTPS_PORT="18443"), \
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
                self.assertEqual("unencrypted" in output.getvalue(),url.startswith("http://"))
                dc.assert_called_once_with("exec","-T","web","python","-IB","/app/ops/public_site.py","origin",capture=True)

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
    helpers=script[script.index("public_ip()"):script.index("main() {")]
    loop=script[script.index("    local code timing"):script.index('            label=\'登录')]+"""
            return
        fi
        exit 42
    done
"""
    def shell(self,body,tmp):
        code="""set -euo pipefail
python3(){ command python3 -X utf8 "$@"; }
die(){ echo "$*" >&2; exit 31; }
""" + self.helpers + body
        Path(tmp,"fixture.sh").write_text(code,encoding="utf8",newline="\n")
        return subprocess.run([shutil.which("bash"),"fixture.sh"],cwd=tmp,capture_output=True,encoding="utf8",timeout=12)

    def test_saved_ports_do_not_probe_or_prompt(self):
        with tempfile.TemporaryDirectory() as tmp:
            local=Path(tmp)/".local"
            local.mkdir()
            for record,expected in [({"port":"18231"},"80 443 18231"),
                                    ({"port":"19000","httpPort":18080,"httpsPort":18443},"18080 18443 19000")]:
                (local/"instance.json").write_text(json.dumps(record))
                result=self.shell("""
dir=. prior=previous
choose_port(){ exit 77; }
access_ports
echo "$COGNIVA_HTTP_PORT $COGNIVA_HTTPS_PORT $COGNIVA_PORT"
""",tmp)
                self.assertEqual(result.returncode,0,result.stderr)
                self.assertEqual(result.stdout.strip(),expected)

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
domain=1.1.1.1 SITE_TYPE=ip COGNIVA_HTTP_PORT=18080 COGNIVA_HTTPS_PORT=18443
COGNIVA_ORIGIN=https://1.1.1.1:18443 work=. log=log i=0
site_command(){
    if [[ $1 == origin ]]; then echo "$original"; else echo "$1" >>events; echo http://1.1.1.1:18080; fi
}
checkpoint(){ :; }
done_step(){ :; }
docker(){
    if [[ $case == 429 ]]; then
        echo '{"logger":"tls.obtain","identifier":"1.1.1.1","error":"HTTP 429 rateLimited"}'
    elif [[ $case == issuance ]]; then
        echo '{"logger":"tls.obtain","msg":"will retry","error":"[1.1.1.1] Obtain: ACME challenge failed"}'
    fi
}
curl(){
    echo "$*" >>calls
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
                if switched:
                    self.assertIn("http://1.1.1.1:18080/api/health",calls)
                    self.assertIn("http://1.1.1.1:18080/",calls)
                if case=="backend" or timing=="0.123000":
                    self.assertFalse((folder/".https-pending").exists())
