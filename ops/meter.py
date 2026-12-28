"""Read native usage receipts. No prompts, private endpoints or provider keys in this projection."""
import calendar, datetime as dt, hashlib, json, math, sqlite3, threading, time
from http.client import HTTPException
from urllib.parse import urlencode
from concurrent.futures import ThreadPoolExecutor
from zoneinfo import ZoneInfo

from locker import read, write

ROLES=("hermes","workbench","codex","dot","grok","knowledge")
SOURCES={"personal":"hermes","workbench":"workbench","team":"hermes"}
LOCK=threading.Lock()
CACHE={}
# The embedded board runs with a small DB pool. Limit concurrent reporting
# across tabs. Stop after a full pair of failures, retaining good days.
BOARD=ThreadPoolExecutor(max_workers=2,thread_name_prefix="paperclip-read")

def natural(x):
    return min(10**12,max(0,int(x))) if type(x) in (int,float) and math.isfinite(x) else 0

def cash(x):
    return min(10000000,max(0.,float(x))) if type(x) in (int,float) and math.isfinite(x) else 0.

def key(values):
    return hashlib.sha256(json.dumps(values,sort_keys=True).encode()).hexdigest()

def date_of(ts,zone):
    return dt.datetime.fromtimestamp(ts,ZoneInfo(zone)).date().isoformat()

def mirror(home,zone):
    # Hermes persists monotone session counters. Take their deltas between samples,
    # including calls from channel conversations, cron, tools and title generation.
    saved=read("usage.json",{}) or {}
    # A changed bucket definition is rebuilt once from native cumulative counters.
    if saved.get("schema")!=2:saved={"schema":2}
    for who in SOURCES:
        file=(home if who=="personal" else home/"profiles"/who)/"state.db"
        part=saved.setdefault(who,dict(since=0,seen={},totals={}))
        if not file.is_file():
            part["state"]="missing"
            continue
        try:
            db=sqlite3.connect(file.as_uri()+"?mode=ro",uri=True,timeout=.8)
            try:
                rows=db.execute("""SELECT session_id, model, billing_provider, task,
                    input_tokens, output_tokens, cache_read_tokens, cache_write_tokens,
                    actual_cost_usd,estimated_cost_usd,last_seen,api_call_count,billing_base_url,billing_mode
                    FROM session_model_usage WHERE last_seen>=?""",(max(part["since"]-120,time.time()-95*86400),)).fetchall()
            finally:db.close()
        except sqlite3.Error:
            part["state"]="error"
            continue
        part.update(state="ok",lastSuccess=int(time.time()))
        updated=False
        for session,model,provider,task,inp,out,reads,writes,actual,estimate,ts,calls,origin,mode in rows:
            if not ts:continue
            stamp=key([session,model,provider,origin,mode,task])[:32]
            previous=part["seen"].get(stamp,[0,0,0,0,0,0])
            # Hermes v1.1 persists CanonicalUsage's disjoint buckets. Both
            # cost columns default to 0. Prefer a bill to its estimate.
            cost=cash(actual) or cash(estimate)
            basis="reported" if cash(actual) else ("included" if mode=="subscription_included" else
                   ("estimated" if cost else "unknown"))
            values=[natural(inp)+natural(reads)+natural(writes),natural(out),cost,natural(calls),natural(reads),ts]
            if values==previous:continue
            if ts<previous[-1]:continue
            # Keep the native observation time, never re-date legacy daily sums
            # from the latest session counter. Both formats share one baseline.
            delta=[max(0,a-b) for a,b in zip(values[:-1],previous)]
            if any(delta):
                line=json.dumps([ts,str(model or "")[:140],basis])
                totals=part.setdefault("samples",{}).setdefault(line,[0,0,0.,0,0])
                for i,n in enumerate(delta):totals[i]+=n
            part["seen"][stamp]=values
            part["since"]=max(ts,part["since"])
            updated=True
        if updated:
            # The query lookback is not a session lifetime. Keep an anonymous
            # cumulative baseline even when a different chat stays busy for days.
            cutoff=time.time()-95*86400
            part["samples"]={k:v for k,v in part.get("samples",{}).items() if json.loads(k)[0]>=cutoff}
            oldest=date_of(cutoff,zone)
            part["totals"]={k:v for k,v in part["totals"].items() if json.loads(k)[0]>=oldest}
    # A successful zero or an unreadable profile also changes the report.
    saved["zone"]=zone
    write("usage.json",saved)

def schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS measured_calls(
                receipt TEXT PRIMARY KEY, at INTEGER, role TEXT, model TEXT, prompt INTEGER, output INTEGER,
                cached INTEGER, dollars REAL, basis TEXT)""")
    if not any(row[1]=="basis" for row in db.execute("PRAGMA table_info(measured_calls)")):
        db.execute("ALTER TABLE measured_calls ADD COLUMN basis TEXT")
    db.execute("CREATE INDEX IF NOT EXISTS calls_ts ON measured_calls(at)")
    db.execute("CREATE TABLE IF NOT EXISTS portal(key TEXT PRIMARY KEY, data TEXT)")

def quote(endpoint,model,prompt,output,cached):
    # Price only recognized, direct endpoints. Never infer the provider from
    # a credential label or a third-party model name. No endpoint is persisted.
    provider={"https://api.deepseek.com":"deepseek","https://api.deepseek.com/v1":"deepseek",
              "https://api.openai.com/v1":"openai"}.get(endpoint.rstrip("/"))
    if not provider:return None
    rates=read("unit-rates.json",{}).get(provider,{}).get(model.lower())
    if not rates:return None
    incoming,outgoing,hit=rates
    if cached and hit is None:return None
    return ((prompt-cached)*incoming+output*outgoing+cached*(hit or 0))/1_000_000

def record(db,role,model,usage,receipt=None,*,endpoint=""):
    # Metering must not turn a delivered reply into a failed request.
    if not isinstance(usage,dict):return
    inp=natural(usage.get("prompt_tokens",usage.get("inputTokens")))
    out=natural(usage.get("completion_tokens",usage.get("outputTokens")))
    usd=cash(usage.get("cost"))
    if not inp+out+usd:return
    info=usage.get("prompt_tokens_details") or {}
    cache=natural(info.get("cached_tokens")) if isinstance(info,dict) else 0
    cache=min(inp,cache or natural(usage.get("prompt_cache_hit_tokens")) or natural(usage.get("cachedInputTokens")))
    basis="reported" if type(usage.get("cost")) in (int,float) else "unknown"
    if basis=="unknown" and endpoint:
        try:
            amount=quote(endpoint,model,inp,out,cache)
            if amount is not None:
                usd,basis=amount,"estimated"
        except (OSError,ValueError,TypeError,AttributeError):pass
    try:
        schema(db)
        db.execute("INSERT OR IGNORE INTO measured_calls VALUES(?,?,?,?,?,?,?,?,?)",
               (key([role,receipt]) if receipt else key([role,time.time_ns()]),int(time.time()),role,
                str(model or "")[:140],inp,out,cache,usd,basis))
    except sqlite3.Error:pass

def columns(db,table):
    return {row[1] for row in db.execute("PRAGMA table_info("+table+")")}

def preference(db,name,fallback):
    # Workbench queries can run before the first call or preference write.
    if not columns(db,"portal"):return fallback
    row=db.execute("SELECT data FROM portal WHERE key=?",(name,)).fetchone()
    return json.loads(row[0]) if row else fallback

def save(db,name,data):
    schema(db)
    db.execute("INSERT OR REPLACE INTO portal VALUES (?,?)",(name,json.dumps(data)))

def prices(db):
    return preference(db,"prices",dict(exchange=7,plans=[]))

def change_prices(db,args):
    import studio
    valid=lambda test:studio.ensure(test,"api.cost_input")
    data=json.loads(args.get("value","{}"))
    valid(isinstance(data,dict) and isinstance(data.get("plans"),list) and len(data["plans"])<=12)
    val=cash(data.get("exchange"))
    valid(.0001<=val<=10000)
    plans=[]
    for plan in data["plans"]:
        valid(isinstance(plan,dict))
        members=plan.get("members")
        valid(isinstance(members,list) and members and all(k in ROLES for k in members))
        label=plan.get("label")
        valid(isinstance(label,str) and 0<len(label.strip())<=48 and .01<=cash(plan.get("fee"))<1e7)
        start=dt.date.fromisoformat(plan["start"])
        end=dt.date.fromisoformat(plan["end"]) if plan.get("end") else None
        valid(not end or start<=end)
        valid(all(not set(members).intersection(p["members"]) or
               (p["end"] and p["end"]<start.isoformat()) or (end and end.isoformat()<p["start"]) for p in plans))
        plans.append(dict(label=label.strip(),fee=round(cash(plan["fee"]),2),
                          start=start.isoformat(),end=end.isoformat() if end else "",members=sorted(set(members))))
    save(db,"prices",dict(plans=plans,exchange=val))
    return prices(db)

def days(zone,count,end=None):
    last=dt.date.fromisoformat(end or date_of(time.time(),zone))
    return [(last-dt.timedelta(days=i)).isoformat() for i in reversed(range(count))]

def bounds(day,zone):
    since=dt.datetime.combine(dt.date.fromisoformat(day),dt.time(),tzinfo=ZoneInfo(zone))
    return since.timestamp(),(since+dt.timedelta(days=1)).timestamp()

def paperclip(role,profile,day,zone):
    import desktop
    lo,hi=bounds(day,zone)
    sig=(profile["company"],tuple(sorted(role.items())),lo,hi)
    with LOCK:
        cached=CACHE.get(sig)
        if cached and time.monotonic()<cached[0]:return cached[1]
    def utc(ts):
        return dt.datetime.fromtimestamp(ts,dt.timezone.utc).isoformat(timespec="milliseconds").replace("+00:00","Z")
    path="companies/"+profile["company"]+"/costs/by-agent-model?"+urlencode({"from":utc(lo),"to":utc(hi-.001)})
    raw=desktop.pc(profile,path)
    values=[]
    for row in raw:
        actor=role.get(row.get("agentId"),"paperclip")
        # The Hermes adapter emits an additional copy of its usage into
        # Paperclip. Prefer the native team ledger, which also identifies
        # the served model and captures title generation. Leave other
        # agents and independently billed providers untouched.
        if actor=="hermes" and row.get("provider")=="hermes_gateway" and row.get("biller")=="hermes_gateway":
            continue
        # Paperclip reports uncached input and cached input separately.
        cached=natural(row.get("cachedInputTokens"))
        inp,out=natural(row.get("inputTokens"))+cached,natural(row.get("outputTokens"))
        calls=natural(row.get("eventCount"))
        unknown=natural(row.get("unpricedEventCount"))
        model=str(row.get("model") or "").strip()[:140]
        # Native aggregates include zero-filled counters even without a receipt.
        # Preserve priced zeroes alongside unpriced events in the same bucket.
        values.append(dict(day=day,agent=actor,agentId=row.get("agentId"),model="" if model.lower()=="unknown" else model,
            input=inp,cached=cached,output=out,usageUnknown=bool(unknown and not (inp or out)),
            usd=cash(float(row.get("costCentsExact") or row.get("costCents") or 0))/100,
            calls=calls,source="Paperclip",billed=row.get("billingType")=="metered_api",
            included=row.get("billingType")=="subscription_included",priced=calls>unknown,
            estimated=bool(row.get("estimatedEventCount")),unpriced=bool(unknown)))
    with LOCK:
        if len(CACHE)>120:CACHE.clear()
        CACHE[sig]=(time.monotonic()+(25 if hi>time.time() else 300),values)
    return values

def allocate(rows,calendar_days,rates):
    # Allocate one monthly fee once per local calendar day. Use integer fen
    # and cumulative rounding so a complete month sums to the exact plan.
    # Rate application must never mutate Paperclip's cached native receipts.
    rows=[dict(row) for row in rows]
    for row in rows:
        # Included estimates describe the value of traffic, never an extra
        # charge. A local plan is not evidence that other API calls are free.
        amount=row.pop("usd")*rates["exchange"]
        row["metered"]=0 if row.get("included") else amount
        if row.get("included"):row["estimated"]=False
        row["share"]=0
    for day in calendar_days:
        d=dt.date.fromisoformat(day)
        length=calendar.monthrange(d.year,d.month)[1]
        for plan in rates["plans"]:
            if day<plan["start"] or (plan["end"] and day>plan["end"]):continue
            total=round(plan["fee"]*100)
            amount=round(total*d.day/length)-round(total*(d.day-1)/length)
            relevant=[r for r in rows if r["day"]==day and r["agent"] in plan["members"]]
            tokens=sum(r["input"]+r["output"] for r in relevant)
            if not tokens:
                rows.append(dict(day=day,agent="plan",model=plan["label"],input=0,output=0,cached=0,calls=0,
                                 metered=0,share=amount/100,source="plan"))
                continue
            prev=weight=0
            for r in relevant:
                weight+=r["input"]+r["output"]
                subtotal=round(amount*weight/tokens)
                r["share"]+=(subtotal-prev)/100
                prev=subtotal
    return rows

def report(db,zone,count,ids,profile):
    dates=days(zone,count)
    rows=[]
    gaps=[]
    try:saved=read("usage.json",{}) or {}
    except (OSError,ValueError):
        saved={}
        gaps.append("Hermes")
    enabled=False
    if columns(db,"studio"):
        import studio
        cfg=studio.config(db)
        enabled=bool(cfg.get("active") and cfg.get("model"))
    sources={}
    lo,hi=bounds(dates[0],zone)[0],bounds(dates[-1],zone)[1]
    legacy=False
    # UTC-12 to UTC+14 can move a receipt by two calendar dates.
    margin=dt.timedelta(days=2)
    first=(dt.date.fromisoformat(dates[0])-margin).isoformat()
    last=(dt.date.fromisoformat(dates[-1])+margin).isoformat()
    for name,role in SOURCES.items():
        part=saved.get(name,{})
        success=part.get("lastSuccess")
        state=part.get("state","pending") if enabled else "disabled"
        # Allow missed 15-second ticks during startup. A stopped collector
        # cannot mark its own ledger unavailable.
        if state=="ok" and (not success or not 0<=time.time()-success<=90):state="stale"
        sources[name]=dict(state=state,lastSuccess=success)
        if enabled and state!="ok" and "Hermes" not in gaps:gaps.append("Hermes")
        daily=part.get("totals",{}).copy()
        # Older snapshots can already mix zones. Their original dates are
        # the only evidence left, including days outside this window.
        legacy |= any(first<=json.loads(k)[0]<=last and any(v) for k,v in daily.items())
        for line,stats in part.get("samples",{}).items():
            ts,model,basis=json.loads(line)
            if lo<=ts<hi:
                k=json.dumps([date_of(ts,zone),model,basis])
                daily[k]=[a+b for a,b in zip(daily.get(k,[0]*5),stats)]
        for line,stats in daily.items():
            day,model,basis=json.loads(line)
            if day in dates:
                inp,out,usd,calls,cached=stats
                if inp or out or calls or usd:
                    rows.append(dict(day=day,model=model,agent=role,input=inp,output=out,cached=cached,
                                     usd=usd,calls=calls,source="Hermes",billed=basis=="reported" or basis is True,
                                     included=basis=="included",estimated=basis=="estimated",unpriced=basis=="unknown"))
    fields=columns(db,"measured_calls")
    basis_col="basis" if "basis" in fields else "NULL"
    calls=db.execute(f"""SELECT at,role,model,prompt,output,cached,dollars,{basis_col} FROM measured_calls
                        WHERE at>=? AND at<?""",(lo,hi)) if fields else []
    groups={}
    for ts,role,model,inp,out,cache,usd,basis in calls:
        if not basis:basis="reported" if usd else "unknown"
        day=date_of(ts,zone)
        entry=groups.setdefault((day,role,model,basis),dict(day=day,model=model,agent=role,
                input=0,output=0,cached=0,usd=0,calls=0,source="Cogniva",billed=basis=="reported",
                estimated=basis=="estimated",unpriced=basis=="unknown"))
        for k,v in zip(("input","output","cached","usd","calls"),(inp,out,cache,usd,1)):entry[k]+=v
    rows+=list(groups.values())
    missing_days=set(dates)
    if profile:
        latest=dates[::-1]
        for i in range(0,len(latest),2):
            batch={day:BOARD.submit(paperclip,ids,profile,day,zone) for day in latest[i:i+2]}
            for day,request in batch.items():
                try:rows.extend(request.result())
                except (OSError,HTTPException,ValueError,TypeError,KeyError,AttributeError):continue
                missing_days.remove(day)
            if all(day in missing_days for day in batch):break
    if missing_days:gaps.append("Paperclip")
    rates=prices(db)
    allocated=allocate(rows,dates,rates)
    for row in allocated:row.setdefault("agentId",None)
    return dict(days=dates,rows=allocated,rates=rates,missing=gaps,legacyDays=legacy,
                sources=sources,paperclipMissingDays=sorted(missing_days))

if __name__=="__main__":
    # The one-shot exporter runs in the Hermes image. Use only bundled
    # constant rates. The general model resolver may contact providers.
    import sys
    sys.path.insert(0,"/opt/hermes")
    from agent.usage_pricing import _OFFICIAL_DOCS_PRICING
    result={}
    for (provider,model),item in _OFFICIAL_DOCS_PRICING.items():
        if provider not in ("openai","deepseek") or item.tier_threshold_tokens or item.request_cost:continue
        if item.input_cost_per_million is None or item.output_cost_per_million is None:continue
        rates=[item.input_cost_per_million,item.output_cost_per_million,item.cache_read_cost_per_million]
        result.setdefault(provider,{})[model]=[float(v) if v is not None else None for v in rates]
    print(json.dumps(result,allow_nan=False))
