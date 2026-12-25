"""Use the bundled Hermes sender with the exact authorized iLink peer."""
import asyncio, contextlib, json, os, sys

def main():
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
    print(json.dumps({"success":result.get("success") is True,
                      "inactive":"session not ready:" in str(result.get("error",""))}))

if __name__=="__main__":
    main()
