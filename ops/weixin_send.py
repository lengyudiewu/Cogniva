"""Use the bundled Hermes sender with the exact authorized iLink peer."""
import asyncio, contextlib, json, os, sys

def has_session(env):
    # Same account/peer cache used by the bundled Hermes ContextTokenStore.
    from pathlib import Path
    name = env["WEIXIN_ACCOUNT_ID"] + ".context-tokens.json"
    if Path(name).name != name:
        return False
    path = Path(env["HERMES_HOME"]) / "weixin" / "accounts" / name
    try:
        token = json.loads(path.read_text("utf-8-sig"))[env["WEIXIN_ALLOWED_USERS"]]
        return isinstance(token, str) and bool(token)
    except (OSError, ValueError, KeyError, TypeError):
        return False

def accepted(result, test, env):
    if result.get("success") is not True or result.get("skipped"):
        return False
    if not test:
        return True
    return bool(result.get("message_id")) and result.get("context_token_used") is True and has_session(env)

def main():
    test = "--test" in sys.argv
    if test and not has_session(os.environ):
        print(json.dumps({"success":False,"inactive":True}))
        return
    sys.path.insert(0, "/opt/hermes")
    with contextlib.redirect_stdout(sys.stderr):
        from hermes_cli.plugins import discover_plugins
        from gateway.platform_registry import platform_registry
        from gateway.config import PlatformConfig
        discover_plugins()
        send=platform_registry.get("weixin").standalone_sender_fn
        env=os.environ
        result=asyncio.run(send(PlatformConfig(enabled=True,
            extra={"account_id":env["WEIXIN_ACCOUNT_ID"],"base_url":env["WEIXIN_BASE_URL"]},
            token=env["WEIXIN_TOKEN"]),chat_id=env["WEIXIN_ALLOWED_USERS"],
            message=sys.stdin.buffer.read().decode("utf8")))
    print(json.dumps({"success":accepted(result, test, env),
                      "inactive":"session not ready:" in str(result.get("error",""))}))

if __name__=="__main__":
    main()
