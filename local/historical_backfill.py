"""Bounded historical calendar backfill, with atomic block commits and durable resume."""
import asyncio
import datetime as dt
import json
from pathlib import Path
import sqlite3
import uuid
import family_memory as mem
from local_cookidoo import calendar_window, plain, diagnostic

MAX_DAYS=3650
MIN_DELAY=1.0

def dates_between(start,end):
    return [(start+dt.timedelta(days=i)).isoformat() for i in range((end-start).days+1)]

def coverage(path,start,end):
    dates=dates_between(start,end)
    with mem.connection(path,True) as c:
        mem.assert_schema(c)
        rows=c.execute("""SELECT d.day,count(p.recipe_id) AS entries FROM calendar_day d
            LEFT JOIN planned p ON p.day=d.day WHERE d.day BETWEEN ? AND ?
            GROUP BY d.day ORDER BY d.day""",(dates[0],dates[-1])).fetchall()
    known={r["day"]:r["entries"] for r in rows}
    return {"requested_days":len(dates),"known_days":len(known),"unknown_days":len(dates)-len(known),
            "days_with_entries":sum(n>0 for n in known.values()),"known_empty_days":sum(n==0 for n in known.values()),
            "planned_entries":sum(known.values()),"first_day":dates[0],"last_day":dates[-1],
            "oldest_nonempty":next((d for d,n in known.items() if n),None),
            "newest_nonempty":next((d for d,n in reversed(list(known.items())) if n),None),
            "semantics":"calendar_observations_not_consumption; omitted_days_in_nonempty_valid_windows_follow_existing_contract; historical_empty_windows_unverified"}

def save_manifest(path,data):
    # Durable checkpoint: the actual committed day coverage remains the authority.
    tmp=path.with_name(path.name+"."+uuid.uuid4().hex+".tmp")
    try:
        with tmp.open("x",encoding="utf-8") as out:
            json.dump(data,out,ensure_ascii=False,indent=2)
            out.flush()
            import os
            os.fsync(out.fileno())
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)

def prepare(path,days=730,end=None):
    if type(days) is not int or not 1<=days<=MAX_DAYS:raise ValueError("Nombre de jours invalide")
    path=Path(path).resolve()
    mem.initialize(path)
    manifest=path.with_name(path.name+".backfill.json")
    if manifest.exists():
        data=json.loads(manifest.read_text(encoding="utf-8"))
        if data.get("version")!=1 or data.get("days")!=days:raise ValueError("Session existante incompatible; utiliser backfill-reset pour une nouvelle période")
        start=dt.date.fromisoformat(mem.day_value(data["start"]))
        finish=dt.date.fromisoformat(mem.day_value(data["end"]))
        if (finish-start).days+1!=days or finish>=dt.date.today():raise ValueError("Période persistée invalide")
        if end is not None and end!=finish:raise ValueError("Date de fin différente de la session")
        backup=path.parent/"backups"/data["backup"]
        if Path(data["backup"]).name!=data["backup"] or not backup.is_file():raise ValueError("Sauvegarde préalable absente")
        mem.verify(backup)
        return manifest,data
    finish=end or dt.date.today()-dt.timedelta(days=1)
    if finish>=dt.date.today():raise ValueError("Date de fin doit être passée")
    start=finish-dt.timedelta(days=days-1)
    name="pre-backfill-"+dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")+".sqlite3"
    mem.backup(path,path.parent/"backups"/name)
    data={"version":1,"days":days,"start":start.isoformat(),"end":finish.isoformat(),"backup":name,"windows":{}}
    save_manifest(manifest,data)
    return manifest,data

def missing_days(path,start,end):
    with mem.connection(path,True) as c:
        mem.assert_schema(c)
        known={r[0] for r in c.execute("SELECT day FROM calendar_day WHERE day BETWEEN ? AND ?",(start.isoformat(),end.isoformat()))}
    return set(dates_between(start,end))-known

def windows(start,end):
    # Newest first, fixed seven-day windows; final oldest block can be shorter.
    finish=end
    while finish>=start:
        anchor=max(start,finish-dt.timedelta(days=6))
        yield anchor,finish
        finish=anchor-dt.timedelta(days=1)

async def backfill(path,api,manifest,data,max_calls=110,delay=MIN_DELAY,progress=print):
    if type(max_calls) is not int or not 1<=max_calls<=600 or delay<MIN_DELAY:
        raise ValueError("Limite ou délai invalide")
    start,end=dt.date.fromisoformat(data["start"]),dt.date.fromisoformat(data["end"])
    missing=missing_days(path,start,end)
    calls=0
    stopped=None
    for anchor,finish in windows(start,end):
        expected=[d for d in dates_between(anchor,finish) if d in missing]
        if not expected:continue
        key=anchor.isoformat()
        prior=data["windows"].get(key,{})
        if prior.get("status")=="empty_unverified":continue
        if calls>=max_calls:stopped="call_limit";break
        if calls:await asyncio.sleep(delay)
        calls+=1
        try:
            raw=plain(await api.get_recipes_in_calendar_week(anchor))
            normalized=calendar_window(raw,anchor)
            # An entirely empty historical response cannot establish coverage:
            # the service may silently omit inaccessible old data.
            if not any(normalized.values()):
                outcome={"status":"empty_unverified","days":len(expected),"entries":0}
            else:
                rows=[{"date":d,"known":True,"entries":list(normalized[dt.date.fromisoformat(d)].values())} for d in expected]
                result=mem.import_calendar(path,{"days":rows},expected)
                missing.difference_update(expected)
                outcome={"status":"observed","days":result["known_days"],"entries":result["planned_entries"]}
        except (asyncio.CancelledError,KeyboardInterrupt):
            raise
        except Exception as exc:
            # Never infer absence from failed/invalid read. Stop to avoid repeated upstream failures.
            outcome={"status":"failed","reason":diagnostic(exc),"days":len(expected)}
            stopped="read_failed"
        data["windows"][key]=outcome
        save_manifest(manifest,data)
        progress("BLOC "+key+" : "+json.dumps(outcome,ensure_ascii=False))
        if stopped:break
    result=coverage(path,start,end)
    result.update({"calls_this_run":calls,"stop_reason":stopped,
                   "empty_unverified_windows":sum(x["status"]=="empty_unverified" for x in data["windows"].values()),
                   "failed_windows":sum(x["status"]=="failed" for x in data["windows"].values()),
                   "complete":result["unknown_days"]==0})
    return result

def reset(path):
    """Archive the checkpoint, never delete SQLite data or previous backups."""
    manifest=Path(path).resolve().with_name(Path(path).name+".backfill.json")
    if manifest.exists():
        dest=manifest.with_name(manifest.name+"."+uuid.uuid4().hex+".archived")
        manifest.replace(dest)
        return dest
    return None
