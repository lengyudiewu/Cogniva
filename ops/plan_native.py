"""Restricted adapter to the cron repository inside the pinned Hermes image.

The Hermes gateway remains the only clock. Its store owns schedules, time zones,
missed occurrences, leases, cancellation and execution history.
"""
import contextlib
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import sqlite3
import sys

sys.path.insert(0, "/opt/hermes")
HOME=Path(os.environ.get("HERMES_HOME","/opt/data"))
REF=r"[0-9a-f]{32}"
SCRIPT=r"^cogniva-("+REF+r")\.py$"

def ref(row):
    match=re.fullmatch(SCRIPT,row.get("script") or "")
    return match[1] if match and row.get("no_agent") else ""

def job(row):
    from cron import jobs
    active=row.get("live_execution") or {}
    schedule=row.get("schedule") or {}
    return dict(id=row["id"],name=row.get("name",""),ref=ref(row),
                prompt=(row.get("prompt") or "")[:16000] if ref(row) else "",
                state=jobs.effective_job_state(row),busy=bool(active),requested=bool(row.get("manual_run_at")),
                zone=row.get("timezone"),schedule={k:schedule.get(k) for k in ("kind","expr","run_at","display","minutes")},
                display=row.get("schedule_display"),next=row.get("next_run_at"),
                created=row.get("created_at"),last=row.get("last_run_at"),status=row.get("last_status"),
                script=bool(row.get("script")),terminal=jobs.is_terminal_job(row))

def write_script(token):
    if not re.fullmatch(REF,token):raise ValueError()
    folder=HOME/"scripts"
    if folder.resolve()!=folder:raise ValueError()
    folder.mkdir(mode=0o700,exist_ok=True)
    path=folder/("cogniva-"+token+".py")
    # Only this read-only, bundled program is registered. User strings never become Python.
    source=Path("/bundle/plan_fire.py").read_bytes()
    try:
        with path.open("xb") as f:f.write(source)
    except FileExistsError:
        # A crash can leave the script before Hermes records the job.
        if path.resolve()!=path or not path.is_file() or path.stat().st_nlink!=1 or path.read_bytes()!=source:
            raise PermissionError() from None
    return path

@contextlib.contextmanager
def scope(folder):
    from cron import jobs
    from hermes_constants import set_hermes_home_override, reset_hermes_home_override
    if folder.resolve()!=folder or (folder/"cron").resolve()!=folder/"cron":raise PermissionError()
    token=set_hermes_home_override(folder)
    try:
        with jobs.use_cron_store(folder):
            yield
    finally:reset_hermes_home_override(token)

def main(req):
    # The gateway multiplexes personal and workspace profiles. Always address
    # a native job in its own store, including its execution ledger.
    folder=HOME/"profiles"/"workbench"
    op=req["op"]
    if op=="warm":
        from cron import jobs, executions
        return {}
    if op in ("list","zone"):
        with scope(HOME):
            base=one(req)
        if (folder/"cron"/"jobs.json").is_file():
            with scope(folder):
                extra=one(req)
            if op=="list":
                for row in extra["jobs"]:
                    row.update(id="workbench:"+row["id"],ref="",prompt="",persona="workbench")
                base["jobs"].extend(extra["jobs"])
            else:base["updated"]+=extra["updated"]
        return base
    if req.get("id","").startswith("workbench:"):
        if op not in ("get","pause","resume","trigger","history","answer","remove","edit"):raise PermissionError()
        if not (folder/"cron"/"jobs.json").is_file():raise LookupError()
        with scope(folder):
            result=one(dict(req,id=req["id"].partition(":")[2],profile="workbench"))
        if "id" in result:result.update(id=req["id"],ref="",prompt="",persona="workbench")
        return result
    with scope(HOME):
        return one(req)

def native_answer(job_id,run_id):
    # Use the native run ledger and the closed write window. A filename alone is
    # ambiguous after a timezone change. Never substitute the most recent result.
    from datetime import datetime
    from cron import executions, jobs
    if not re.fullmatch(r"[0-9a-f]{32}",run_id):raise ValueError()
    attempt=executions.get_execution(run_id)
    if not attempt or attempt["job_id"]!=job_id:raise LookupError()
    if attempt["status"]!="completed" or not attempt.get("finished_at"):return None
    begins=datetime.fromisoformat(attempt["claimed_at"]).timestamp()
    ends=datetime.fromisoformat(attempt["finished_at"]).timestamp()
    folder=jobs.get_cron_output_dir()/job_id
    if folder.resolve()!=folder or not folder.is_dir():return None
    matches=[file for file in folder.glob("*.md") if file.resolve()==file and file.is_file()
             and begins<=file.stat().st_mtime<=ends]
    if len(matches)!=1:return None
    path=matches[0]
    if path.stat().st_size>4*1024*1024:return None
    raw=path.read_text(encoding="utf-8-sig",errors="replace")
    if "\n**Job ID:** "+job_id+"\n" not in raw or "\n**Prompt Characters:** " not in raw:return None
    # Hermes excludes the assembled prompt and suppresses silent deliveries.
    try:from cron.scheduler_prompt import _archive_answer
    except ImportError:return None
    return _archive_answer(raw)

class ExpiredOnce(ValueError):pass
class InvalidCron(ValueError):pass


def parse_timing(jobs, req, timezone=None):
    if not req.get("custom_cron"):
        return jobs.parse_schedule(req["expression"],timezone=timezone)
    try:
        schedule=jobs.parse_schedule(req["expression"],timezone=timezone)
        if schedule.get("kind")!="cron" or not jobs.compute_next_run(schedule,timezone=timezone):
            raise InvalidCron()
        return schedule
    except ValueError:
        raise InvalidCron() from None

def one(req):
    from cron import jobs, executions
    op=req["op"]
    if op=="list":
        return {"jobs":[job(j) for j in jobs.list_jobs(include_disabled=True)]}
    if op=="zone":
        changed=0
        for row in jobs.list_jobs(include_disabled=True):
            if row.get("timezone") or row.get("schedule",{}).get("kind")!="cron":continue
            if row.get("manual_run_at") or row.get("live_execution") or jobs.is_terminal_job(row):continue
            if jobs.effective_job_state(row)=="paused":continue
            nxt=jobs.compute_next_run(row["schedule"])
            if nxt:
                jobs.update_job(row["id"],{"next_run_at":nxt})
                changed+=1
        return {"updated":changed}
    if op=="create":
        existing=[j for j in jobs.load_jobs() if ref(j)==req["ref"]]
        if existing:
            if not req.get("retry") or len(existing)!=1:raise PermissionError()
            return job(existing[0])
        if req.get("custom_cron"):parse_timing(jobs,req)
        path=write_script(req["ref"])
        try:
            new=jobs.create_job(req["prompt"],req["expression"],name=req["name"],deliver="local",
                                no_agent=True,script=path.name,wrap_response=False,jitter_seconds=0)
        except Exception:
            if not any(ref(j)==req["ref"] for j in jobs.load_jobs()):path.unlink(missing_ok=True)
            raise
        return job(new)
    ident=req["id"]
    if not isinstance(ident,str) or not re.fullmatch("[A-Za-z0-9_-]{1,96}",ident):raise ValueError()
    if op=="answer":return dict(answer=native_answer(ident,req["execution"]))
    if op=="history":
        rows=executions.list_executions(job_id=ident,limit=21,before_claimed_at=req.get("cursor") or None)
        keys=("id","status","claimed_at","started_at","finished_at","scheduled_instant","source")
        return dict(items=[{key:r.get(key) for key in keys} for r in rows[:20]],more=len(rows)>20)
    row=jobs.get_job(ident)
    if not row or row["id"]!=ident:raise LookupError()
    live=executions.live_inflight_execution(ident)
    if op=="check":
        if not live or ref(row)!=req["ref"] or row.get("deliver")!="local" or not row.get("enabled"):
            raise PermissionError()
        return dict(execution=live["id"],instant=live.get("scheduled_instant") or live["claimed_at"],
                    id=ident,ref=ref(row),name=row["name"],prompt=row["prompt"],schedule=row["schedule"])
    if op=="get":return job(dict(row,live_execution=live))
    if live:raise BlockingIOError()
    if op=="remove":
        if not jobs.remove_job(ident):raise LookupError()
        if ref(row) and req.get("profile")!="workbench":
            file=HOME/"scripts"/row["script"]
            if file.resolve()==file and file.is_file() and file.read_bytes()==Path("/bundle/plan_fire.py").read_bytes():
                file.unlink()
        return {"removed":True}
    if jobs.is_terminal_job(row):raise ValueError()
    if op=="pause":row=jobs.pause_job(ident,skip_missed=True)
    elif op=="resume":
        if jobs.effective_job_state(row)!="paused":raise ValueError()
        try:row=jobs.resume_job(ident)
        except ValueError as exc:
            # Only translate Hermes' exact refusal for this instant. Never preempt its grace policy.
            schedule=row.get("schedule") or {}
            at=schedule.get("run_at")
            if schedule.get("kind")=="once" and isinstance(at,str):
                grace=0 if row.get("skip_missed_on_resume") else jobs.ONESHOT_GRACE_SECONDS
                reason=(f"Cannot resume: one-shot time {at} is in the past "
                        f"(grace window: {grace}s) and will never fire.")
                if str(exc)==reason:
                    instant=datetime.fromisoformat(at)
                    if instant.tzinfo and (datetime.now(timezone.utc)-instant).total_seconds()>grace:
                        raise ExpiredOnce() from None
            raise
    elif op=="trigger":
        if not row.get("enabled") or row.get("manual_run_at"):raise BlockingIOError()
        row=jobs.trigger_job(ident)
    elif op=="edit":
        changes=dict(schedule=parse_timing(jobs,req,row.get("timezone")))
        if ref(row):
            if req.get("ref")!=ref(row):raise ValueError()
            changes.update(name=req["name"],prompt=req["prompt"])
        row=jobs.update_job(ident,changes)
    else:raise ValueError()
    return job(row)

def respond(line):
    try:
        request=json.loads(line)
        with contextlib.redirect_stdout(sys.stderr):answer=dict(data=main(request))
    except PermissionError:answer={"error":"api.plan_proof"}
    except BlockingIOError:answer={"error":"api.plan_busy"}
    except LookupError:answer={"error":"api.plan_missing"}
    except ExpiredOnce:answer={"error":"api.plan_expired_once"}
    except InvalidCron:answer={"error":"api.plan_cron"}
    except (ValueError,TypeError):answer={"error":"api.plan_input"}
    except (OSError,sqlite3.Error):answer={"error":"api.plan_native"}
    print(json.dumps(answer),flush=True)

if __name__=="__main__":
    for line in sys.stdin:
        respond(line)
