"""Use the bundled Hermes sender with the exact authorized iLink peer."""
import asyncio, contextlib, json, os, sys

def context_stamp(env):
    # The supervisor watches metadata only. The unprivileged sender checks the peer.
    from pathlib import Path
    if not env.get('WEIXIN_ACCOUNT_ID') or not env.get('HERMES_HOME'):return ''
    name = env["WEIXIN_ACCOUNT_ID"] + ".context-tokens.json"
    if Path(name).name != name:
        return False
    path = Path(env["HERMES_HOME"]) / "weixin" / "accounts" / name
    try:
        if path.resolve()!=path or path.stat().st_size>4000000:return ''
        return str(path.stat().st_mtime_ns)
    except OSError:
        return ''

def has_session(env,plugin):
    if not context_stamp(env):return False
    account=env["WEIXIN_ACCOUNT_ID"]
    store=plugin.ContextTokenStore(env["HERMES_HOME"])
    store.restore(account)
    return bool(store.get(account,env["WEIXIN_ALLOWED_USERS"]))

def accepted(result, test, env, plugin):
    if result.get("success") is not True or result.get("skipped"):
        return False
    if not test:
        return True
    return bool(result.get("message_id")) and result.get("context_token_used") is True and has_session(env,plugin)

def receipt(result, chunks, digest):
    """Only an explicit session refusal is retryable, never an uncertain delivery."""
    raw=result.raw_response or {}
    if result.success:
        return {"success":bool(result.message_id)}
    if raw.get("delivery_uncertain") or "session not ready:" not in str(result.error):
        return {"success":False}
    reply={"success":False,"inactive":True}
    if raw.get("partial_overflow"):
        # The queue already owns the original text. Only store delivery IDs and
        # a digest of the split, so a plugin update cannot silently shift it.
        sent=raw.get("delivered_message_ids") or []
        tail=raw.get("undelivered_client_ids") or []
        if not sent or not tail or len(sent)+len(tail)!=len(chunks) or list(raw.get("undelivered_chunks",()))!=chunks[len(sent):]:
            return {"success":False}
        reply["resume"]={"digest":digest,"sent":sent,"tail":tail}
    return reply

async def notification(entry, config, peer, data):
    """Use the pinned Hermes text path. Its generic one-shot wrapper drops partial receipts."""
    import hashlib,uuid
    adapter=entry.adapter_factory(config)
    plugin=sys.modules[type(adapter).__module__]
    account=config.extra["account_id"]
    adapter._token_store.restore(account)
    context=adapter._token_store.get(account,peer)
    if not context:
        return {"success":False,"inactive":True}
    # A finished report is plain text, never an instruction to upload a file.
    chunks=adapter._split_text(data["body"])
    digest=hashlib.sha256(json.dumps(chunks,ensure_ascii=False).encode()).hexdigest()
    resume=data.get("resume")
    async with plugin._new_session() as session:
        adapter._session=adapter._send_session=session
        if resume:
            head,tail=resume["sent"],resume["tail"]
            if resume["digest"]!=digest or not head or not tail or len(head)+len(tail)!=len(chunks):
                return {"success":False}
            raw={"delivered_message_ids":head,"undelivered_client_ids":tail,
                 "undelivered_chunks":chunks[len(head):]}
            previous=plugin.SendResult(success=False,raw_response=raw)
            result=await adapter._resume_partial_send(peer,previous,reply_to=None,metadata=None)
        else:
            pending=[(chunk,"hermes-weixin-"+uuid.uuid4().hex) for chunk in chunks]
            result=await adapter._send_text_chunks(peer,context,pending,[])
    return receipt(result,chunks,digest)

def main():
    test = "--test" in sys.argv
    if not context_stamp(os.environ):
        print(json.dumps({"success":False,"inactive":True}))
        return
    sys.path.insert(0, "/opt/hermes")
    with contextlib.redirect_stdout(sys.stderr):
        from hermes_cli.plugins import discover_plugins
        from gateway.platform_registry import platform_registry
        from gateway.config import PlatformConfig
        discover_plugins()
        entry=platform_registry.get("weixin")
        plugin=sys.modules[entry.adapter_factory.__module__]
        env=os.environ
        peer=env["WEIXIN_ALLOWED_USERS"]
        config=PlatformConfig(enabled=True,
            extra={"account_id":env["WEIXIN_ACCOUNT_ID"],"base_url":env["WEIXIN_BASE_URL"]},
            token=env["WEIXIN_TOKEN"])
        body=sys.stdin.buffer.read().decode("utf8")
        if "--notice" in sys.argv:
            reply=asyncio.run(notification(entry,config,peer,json.loads(body)))
        elif not has_session(env,plugin):
            reply={"success":False,"inactive":True}
        else:
            result=asyncio.run(entry.standalone_sender_fn(config,chat_id=peer,message=body))
            reply={"success":accepted(result,test,env,plugin),
                   "inactive":"session not ready:" in str(result.get("error",""))}
    print(json.dumps(reply))

if __name__=="__main__":
    main()
