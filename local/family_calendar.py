"""Shared local calendar, using existing selected-meal and lock tables as authority.
No remote writes. Day revision protects edits from another client.
"""
from contextlib import nullcontext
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

COMPONENT_SCHEMA = ("""CREATE TABLE bridge_meal_component(
    day TEXT NOT NULL REFERENCES bridge_selected_meal(day) ON DELETE CASCADE,
    position INTEGER NOT NULL CHECK(position BETWEEN 0 AND 11),
    kind TEXT NOT NULL, recipe_id TEXT NOT NULL,
    portions INTEGER CHECK(portions BETWEEN 1 AND 100),
    PRIMARY KEY(day,position), UNIQUE(day,kind,recipe_id),
    FOREIGN KEY(kind,recipe_id) REFERENCES recipe(kind,id)) STRICT""",)


def components(c, day, main, side):
    if ana.exists(c, "bridge_meal_component"):
        rows = [dict(row) for row in c.execute("""SELECT r.kind,r.id,r.title,x.portions
             FROM bridge_meal_component x JOIN recipe r ON r.kind=x.kind AND r.id=x.recipe_id
             WHERE x.day=? ORDER BY x.position""", (day,))]
        if rows:
            return rows
    return [dict(ref, portions=None) for ref in (main, side) if ref]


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
    result["components"] = components(c, day, main, side)
    known = c.execute("SELECT observed_at FROM calendar_day WHERE day=?", (day,)).fetchone()
    rows = c.execute("""SELECT r.kind,r.id,r.title FROM planned p JOIN recipe r
        ON r.kind=p.kind AND r.id=p.recipe_id WHERE p.day=? ORDER BY r.kind,r.id""", (day,))
    result["observed"] = {"known": bool(known), "at": known[0] if known else None,
                          "recipes": [dict(row) for row in rows]}
    result["lock_conflict"]=bool(locked and (not main or (main["kind"],main["id"])!=(locked["kind"],locked["id"])))
    lock_key = (locked["kind"],locked["id"]) if locked else None
    revision = {"day":day,"lock":lock_key,"revision":result["revision"],"mode":result["mode"],
                "components":[(r["kind"],r["id"],r.get("portions")) for r in result["components"]]}
    result["etag"]=hashlib.sha256(json.dumps(revision,sort_keys=True).encode()).hexdigest()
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

def edit(path,day,etag,main,side,locked,source="manual",preparations=None,*,connection=None):
    from family_planner import PROFILE_SCHEMA,CHOICE_SCHEMA
    day=editable(day)
    if type(locked) is not bool or not isinstance(etag,str) or source not in ("manual","legacy_import"):raise ValueError("Modification invalide")
    for r in (main,side):
        if r is not None:
            mem.recipe_value(r)
    if side is not None and (main is None or (main["kind"],main["id"])==(side["kind"],side["id"])):raise ValueError("Composition invalide")
    if preparations is not None:
        if not isinstance(preparations,list) or len(preparations)>12:
            raise ValueError("Maximum de 12 préparations")
        keys = []
        for ref in preparations:
            keys.append(mem.recipe_value(ref)[:2])
            portions = ref.get("portions")
            if portions is not None and (type(portions) is not int or not 1<=portions<=100):
                raise ValueError("Portions invalides")
        if len(keys)!=len(set(keys)):
            raise ValueError("Préparations dupliquées")
        main,side=(preparations+[None,None])[:2]
    if locked and main is None:raise ValueError("Verrou sans plat")
    with (mem.write(path) if connection is None else nullcontext(connection)) as c:
        current=read_day(c,day)
        if current["etag"]!=etag:raise Conflict("Le calendrier a changé; actualiser")
        # Locked meal must be explicitly unlocked first; even side changes blocked.
        if current["locked"]:
            def identities(items):
                return [(item["kind"],item["id"],item.get("portions")) if item else None for item in items]
            unchanged = (identities(preparations) == identities(current["components"])) if preparations is not None else (
                identities([main,side]) == identities([current["main"],current["side"]]))
            if locked or not unchanged:raise Conflict("Déverrouiller avant modification")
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
        migrate(c,7,COMPONENT_SCHEMA)
        if preparations is None:
            old = current["components"]
            if main == current["main"] and side == current["side"]:
                preparations = old
            elif len(old)>2:
                raise Conflict("Utiliser l’éditeur de composition complète")
            else:
                preparations = [r for r in (main,side) if r]
        c.execute("DELETE FROM bridge_meal_component WHERE day=?", (day,))
        for position, ref in enumerate(preparations):
            kind,rid=key(ref)
            c.execute("INSERT INTO bridge_meal_component VALUES(?,?,?,?,?)",
                      (day,position,kind,rid,ref.get("portions")))
        if locked:c.execute("INSERT INTO bridge_meal_lock VALUES(?,?,?)",(day,mk,mi))
        touch(c,day,source)
        return read_day(c,day)

def move(path, day, etag, destination, destination_etag):
    day, destination = editable(day), editable(destination)
    if day == destination:
        raise ValueError("Choisir une autre date")
    with mem.write(path) as c:
        origin, target = read_day(c,day), read_day(c,destination)
        if origin["etag"] != etag or target["etag"] != destination_etag:
            raise Conflict("Le calendrier a changé; actualiser")
        if origin["locked"] or target["locked"] or target["components"] or not origin["components"]:
            raise Conflict("Choisir un souper déverrouillé et une date libre")
        edit(path,destination,destination_etag,None,None,False,preparations=origin["components"],connection=c)
        edit(path,day,etag,None,None,False,preparations=[],connection=c)
    return {"day":day,"destination":destination}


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
