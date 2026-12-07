"""Shared local calendar, using existing selected-meal and lock tables as authority.
No remote writes. Day revision protects edits from another client.
"""
import datetime as dt
import hashlib
import json
import family_memory as mem
import family_analytics as ana
from family_catalog import migrate

# Add provenance separately; retain older selected-meal schema and readers.
SCHEMA=("""CREATE TABLE bridge_calendar_edit(
    day TEXT PRIMARY KEY, revision INTEGER NOT NULL CHECK(revision>0),
    source TEXT NOT NULL CHECK(source IN ('manual','scenario','legacy_import')),
    updated_at TEXT NOT NULL) STRICT""",)

def range_dates(start,end):
    a,b=dt.date.fromisoformat(mem.day_value(start)),dt.date.fromisoformat(mem.day_value(end))
    if not 0<=(b-a).days<90:raise ValueError("Horizon de 1 à 90 jours requis")
    return [(a+dt.timedelta(days=i)).isoformat() for i in range((b-a).days+1)]

def touch(c,day,source):
    migrate(c,6,SCHEMA)
    c.execute("""INSERT INTO bridge_calendar_edit VALUES(?,1,?,?)
        ON CONFLICT(day) DO UPDATE SET revision=revision+1,source=excluded.source,updated_at=excluded.updated_at""",
        (day,source,mem.utc()))

def read_day(c,day):
    meal=None;lock=None;edit=None
    if ana.exists(c,"bridge_selected_meal"):
        meal=c.execute("SELECT * FROM bridge_selected_meal WHERE day=?",(day,)).fetchone()
    if ana.exists(c,"bridge_meal_lock"):
        lock=c.execute("SELECT kind,recipe_id FROM bridge_meal_lock WHERE day=?",(day,)).fetchone()
    if ana.exists(c,"bridge_calendar_edit"):
        edit=c.execute("SELECT revision,source,updated_at FROM bridge_calendar_edit WHERE day=?",(day,)).fetchone()
    def ref(kind,rid):
        if rid is None:return None
        row=c.execute("SELECT kind,id,title FROM recipe WHERE kind=? AND id=?",(kind,rid)).fetchone()
        if row is None:raise ValueError("Référence absente")
        return dict(row)
    main=ref(meal["main_kind"],meal["main_id"]) if meal else None
    side=ref(meal["side_kind"],meal["side_id"]) if meal else None
    # A pre-existing scenario lock can precede selection; never hide it.
    locked=ref(lock["kind"],lock["recipe_id"]) if lock else None
    # Existing locks may differ from saved plan; surface rather than silently replace.
    result={"day":day,"main":main,"side":side,"locked":locked,"mode":meal["mode"] if meal else None,
            "source":edit["source"] if edit else "scenario" if meal else None,
            "revision":edit["revision"] if edit else 0}
    result["lock_conflict"]=bool(locked and (not main or (main["kind"],main["id"])!=(locked["kind"],locked["id"])))
    result["etag"]=hashlib.sha256(json.dumps(result,sort_keys=True).encode()).hexdigest()
    return result

def read(path,start,end):
    dates=range_dates(start,end)
    with mem.connection(path,True) as c:
        mem.assert_schema(c);c.execute("BEGIN")
        return {"start":start,"end":end,"days":[read_day(c,d) for d in dates],"source":"local_sqlite"}

def editable(day):
    day=mem.day_value(day)
    today=dt.date.today()
    if not today<=dt.date.fromisoformat(day)<=today+dt.timedelta(days=90):
        raise ValueError("Date hors horizon modifiable")
    return day

def edit(path,day,etag,main,side,locked,source="manual"):
    from family_planner import PROFILE_SCHEMA,CHOICE_SCHEMA
    day=editable(day)
    if type(locked) is not bool or not isinstance(etag,str) or source not in ("manual","legacy_import"):raise ValueError("Modification invalide")
    for r in (main,side):
        if r is not None:
            mem.recipe_value(r)
    if side is not None and (main is None or (main["kind"],main["id"])==(side["kind"],side["id"])):raise ValueError("Composition invalide")
    if locked and main is None:raise ValueError("Verrou sans plat")
    with mem.write(path) as c:
        current=read_day(c,day)
        if current["etag"]!=etag:raise Conflict("Le calendrier a changé; actualiser")
        # Locked meal must be explicitly unlocked first; even side changes blocked.
        if current["locked"]:
            if locked or main!=current["main"] or side!=current["side"]:raise Conflict("Déverrouiller avant modification")
            c.execute("DELETE FROM bridge_meal_lock WHERE day=?",(day,))
            touch(c,day,source)
            return read_day(c,day)
        if source=="legacy_import" and (current["main"] or current["side"] or current["source"]):
            raise Conflict("Plan existant conservé")
        migrate(c,3,PROFILE_SCHEMA);migrate(c,5,CHOICE_SCHEMA)
        def key(r):
            if r is None:return (None,None)
            # Existing titles are authoritative; a new manually selected reference is allowed.
            kind,rid,_=mem.recipe_value(r)
            if not c.execute("SELECT 1 FROM recipe WHERE kind=? AND id=?",(kind,rid)).fetchone():mem.upsert_recipe(c,r)
            return kind,rid
        mk,mi=key(main);sk,si=key(side)
        mode=current["mode"] or "continuity" # compatibility with V066 CHECK; source identifies manual.
        c.execute("""INSERT INTO bridge_selected_meal VALUES(?,?,?,?,?,?)
            ON CONFLICT(day) DO UPDATE SET main_kind=excluded.main_kind,main_id=excluded.main_id,
            side_kind=excluded.side_kind,side_id=excluded.side_id""",(day,mode,mk,mi,sk,si))
        if locked:c.execute("INSERT INTO bridge_meal_lock VALUES(?,?,?)",(day,mk,mi))
        touch(c,day,source)
        return read_day(c,day)

class Conflict(ValueError):pass

def candidates(path,query="",limit=50):
    if not isinstance(query,str) or len(query)>120 or type(limit) is not int or not 1<=limit<=100:raise ValueError("Recherche invalide")
    q=ana.norm(query)
    with mem.connection(path,True) as c:
        mem.assert_schema(c);c.execute("BEGIN")
        rules,_=ana.policies(c)
        rows=[]
        for r in c.execute("SELECT kind,id,title FROM recipe ORDER BY title COLLATE NOCASE,kind,id"):
            rule=rules.get((r["kind"],r["id"]))
            if (rule and (rule["excluded"] or rule["category"]=="technical")) or (not rule and ana.suggested_technical(r["title"])):continue
            if q in ana.norm(r["title"]):
                rows.append(dict(r))
                if len(rows)>=limit:break
        return rows
