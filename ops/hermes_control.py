"""One request channel to the unprivileged worker in the Hermes container."""
import json
import secrets
import threading
import time

CONTROL=threading.Lock()

def control(op,**fields):
    import locker, studio
    with CONTROL:
        nonce=secrets.token_hex(14)
        locker.write("clock-in.json",dict(args=dict(op=op,**fields),nonce=nonce,until=time.time()+17))
        end=time.monotonic()+18
        while time.monotonic()<end:
            time.sleep(.11)
            reply=locker.read("clock-out.json",{}) or {}
            if reply.get("nonce")!=nonce:continue
            locker.write("clock-out.json",None)
            if reply.get("error"):raise studio.Issue(reply["error"])
            return reply["data"]
        raise studio.Issue("api.plan_slow")

def restore_turns(sid,persona,turns):
    from studio import Issue
    try:
        control("restore_chat",sid=sid,persona=persona,turns=turns)
    except (Issue,OSError) as exc:
        if exc.args==("api.chat_history_unsupported",):raise
        raise Issue("api.chat_restore") from None

async def import_chat(req):
    from hermes_cli.gateway_runtime import discover_gateway_endpoint
    from hermes_cli.gateway_client import connect_gateway
    import os
    from pathlib import Path

    home=Path(os.environ["HERMES_HOME"])
    folder={"personal":home,"workbench":home/"profiles"/"workbench"}[req["persona"]]
    endpoint=discover_gateway_endpoint(folder).endpoint
    if endpoint is None:return False
    sid=req["sid"]
    messages=[]
    for question,answer,ts in req["turns"]:
        messages.append(dict(role="user",content=question,timestamp=ts))
        messages.append(dict(role="assistant",content=answer,timestamp=ts,finish_reason="stop"))
    session=dict(id=sid,source="api_server",started_at=messages[0]["timestamp"],messages=messages)
    # Replaying the same import returns its receipt, even if the first reply was lost.
    async with connect_gateway(endpoint=endpoint) as client:
        result=await client.rpc("session.mutate",operation="import",session_id=sid,
            request_id="import-"+sid,expected_revision=0,payload={"sessions":[session]})
    return result.get("imported_ids")==[sid]

def respond(req):
    if req["op"]!="restore_chat":
        import plan_native
        return plan_native.respond(req)
    import asyncio
    from hermes_cli.gateway_client import GatewayRPCError
    try:
        if asyncio.run(import_chat(req)):return {"data":True}
    except GatewayRPCError as exc:
        if str(exc)=="invalid_params":return {"error":"api.chat_history_unsupported"}
    except Exception:
        pass
    return {"error":"api.chat_restore"}

if __name__=="__main__":
    import contextlib,sys
    sys.path.insert(0,"/opt/hermes")
    for line in sys.stdin:
        with contextlib.redirect_stdout(sys.stderr):
            answer=respond(json.loads(line))
        print(json.dumps(answer),flush=True)
