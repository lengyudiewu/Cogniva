"""Hermes no_agent target. Only the running job can claim its registered occurrence."""
import json
from pathlib import Path
import sys
from urllib.request import Request,build_opener,ProxyHandler,HTTPRedirectHandler

class LocalOnly(HTTPRedirectHandler):
    def redirect_request(self,*args):return None

def main():
    script=Path(__file__).resolve()
    home=script.parents[1]
    request=Request("http://web:8080/api/desktop/hermes",
        json.dumps({"action":"cron_fire","ref":script.stem.removeprefix("cogniva-")}).encode(),
        {"Content-Type":"application/json","X-Assistant":(home/".desktop-access").read_text()})
    with build_opener(ProxyHandler({}),LocalOnly()).open(request,timeout=22) as response:
        if not json.load(response).get("accepted"):raise ValueError()

if __name__=="__main__":
    try:main()
    except Exception:
        print("Cogniva could not confirm this occurrence. Check its history.",file=sys.stderr)
        raise SystemExit(1)
