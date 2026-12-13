"""Private local SQLite memory; planned observations never imply consumption."""
import datetime as dt
import os
from pathlib import Path
import re
import sqlite3
from contextlib import contextmanager

VERSION=1
APP_ID=1129268290
ID=re.compile(r"[A-Za-z0-9_-]{1,100}")
OFFICIAL=re.compile(r"r[0-9]{1,20}")
SCHEMA=(
"""CREATE TABLE recipe(kind TEXT NOT NULL CHECK(kind IN ('official','created','unknown')),
id TEXT NOT NULL CHECK(length(id) BETWEEN 1 AND 100), title TEXT NOT NULL CHECK(length(title) BETWEEN 1 AND 500),
PRIMARY KEY(kind,id)) STRICT""",
"""CREATE TABLE import_run(id INTEGER PRIMARY KEY, observed_at TEXT NOT NULL,
source TEXT NOT NULL CHECK(source IN ('calendar','cooked_history')),
requested INTEGER NOT NULL CHECK(requested>=0), known INTEGER NOT NULL CHECK(known BETWEEN 0 AND requested),
entries INTEGER NOT NULL CHECK(entries>=0), status TEXT NOT NULL CHECK(status IN ('observed','partial','unavailable'))) STRICT""",
"""CREATE TABLE calendar_day(day TEXT PRIMARY KEY, observed_at TEXT NOT NULL, run_id INTEGER NOT NULL REFERENCES import_run(id)) STRICT""",
"""CREATE TABLE planned(day TEXT NOT NULL REFERENCES calendar_day(day) ON DELETE CASCADE,
kind TEXT NOT NULL, recipe_id TEXT NOT NULL,
PRIMARY KEY(day,kind,recipe_id), FOREIGN KEY(kind,recipe_id) REFERENCES recipe(kind,id)) STRICT""",
"""CREATE TABLE planned_observation(day TEXT NOT NULL, kind TEXT NOT NULL, recipe_id TEXT NOT NULL,
first_seen TEXT NOT NULL,last_seen TEXT NOT NULL,
PRIMARY KEY(day,kind,recipe_id), FOREIGN KEY(kind,recipe_id) REFERENCES recipe(kind,id)) STRICT""",
"""CREATE TABLE cooked_observation(kind TEXT NOT NULL,recipe_id TEXT NOT NULL,cooked_at TEXT NOT NULL,observed_at TEXT NOT NULL,
PRIMARY KEY(kind,recipe_id,cooked_at), FOREIGN KEY(kind,recipe_id) REFERENCES recipe(kind,id)) STRICT""",
"""CREATE TABLE family_feedback(day TEXT NOT NULL,kind TEXT NOT NULL,recipe_id TEXT NOT NULL,
outcome TEXT NOT NULL CHECK(outcome IN ('prepared','not_prepared')), appreciation INTEGER CHECK(appreciation BETWEEN 1 AND 5),
updated_at TEXT NOT NULL, CHECK(outcome='prepared' OR appreciation IS NULL),
PRIMARY KEY(day,kind,recipe_id), FOREIGN KEY(kind,recipe_id) REFERENCES recipe(kind,id)) STRICT""",
)

def default_path():
    # Explicit opt-in configuration; not relative to source checkout.
    root=Path(os.environ.get("LOCALAPPDATA") or (Path.home()/".local"/"share"))
    return root/"CookidooBridge"/"family.sqlite3"

def utc():
    return dt.datetime.now(dt.timezone.utc).isoformat()

def day_value(value):
    if not isinstance(value,str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}",value):
        raise ValueError("Date ISO requise")
    if dt.date.fromisoformat(value).isoformat()!=value: raise ValueError("Date invalide")
    return value

def recipe_value(row):
    kind,rid,title=row.get("kind"),row.get("id"),row.get("title")
    if kind not in ("official","created","unknown") or not isinstance(rid,str) or not ID.fullmatch(rid) or (kind=="official" and not OFFICIAL.fullmatch(rid)):
        raise ValueError("Identité recette invalide")
    if not isinstance(title,str) or not title.strip() or len(title)>500: raise ValueError("Titre invalide")
    return kind,rid,title

def timestamp(value):
    if not isinstance(value,str) or len(value)>64: raise ValueError("Horodatage invalide")
    d=dt.datetime.fromisoformat(value.replace("Z","+00:00"))
    if d.tzinfo is None: raise ValueError("Fuseau horaire requis")
    return d.astimezone(dt.timezone.utc).isoformat()

@contextmanager
def connection(path,readonly=False):
    path=Path(path).expanduser().resolve()
    if readonly:
        c=sqlite3.connect(path.as_uri()+"?mode=ro",uri=True,timeout=10)
    else:
        c=sqlite3.connect(path,timeout=10)
    try:
        c.row_factory=sqlite3.Row
        c.execute("PRAGMA foreign_keys=ON")
        c.execute("PRAGMA busy_timeout=10000")
        if readonly: c.execute("PRAGMA query_only=ON")
        yield c
    finally:
        c.close()

def assert_schema(c):
    if c.execute("PRAGMA application_id").fetchone()[0]!=APP_ID or c.execute("PRAGMA user_version").fetchone()[0]!=VERSION:
        raise ValueError("Base étrangère ou version incompatible")

def initialize(path):
    path=Path(path).expanduser().resolve()
    path.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    with connection(path) as c:
        c.execute("BEGIN IMMEDIATE")
        try:
            v=c.execute("PRAGMA user_version").fetchone()[0]
            if v==0:
                if c.execute("PRAGMA application_id").fetchone()[0]!=0 or c.execute("SELECT count(*) FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'").fetchone()[0]:
                    raise ValueError("Base étrangère; aucune migration appliquée")
                for sql in SCHEMA:c.execute(sql)
                c.execute(f"PRAGMA application_id={APP_ID}")
                c.execute(f"PRAGMA user_version={VERSION}")
            else: assert_schema(c)
            c.commit()
        except BaseException:
            c.rollback()
            raise
        c.execute("PRAGMA journal_mode=WAL")
    return path

@contextmanager
def write(path):
    with connection(path) as c:
        assert_schema(c)
        c.execute("BEGIN IMMEDIATE")
        try:
            yield c
            c.commit()
        except BaseException:
            c.rollback()
            raise

def upsert_recipe(c,row):
    kind,rid,title=recipe_value(row)
    c.execute("""INSERT INTO recipe VALUES(?,?,?) ON CONFLICT(kind,id) DO UPDATE SET title=CASE WHEN excluded.title=excluded.id THEN recipe.title ELSE excluded.title END""",(kind,rid,title))
    return kind,rid

def import_calendar(path,payload,expected_dates):
    # Exact coverage contract, validate all rows before a single atomic write.
    expected=[day_value(x) for x in expected_dates]
    if not expected or len(expected)>90 or len(set(expected))!=len(expected): raise ValueError("Période invalide")
    if not isinstance(payload,dict) or not isinstance(payload.get("days"),list): raise ValueError("Calendrier invalide")
    rows=payload["days"]
    if len(rows)!=len(expected) or set(day_value(x["date"]) for x in rows)!=set(expected): raise ValueError("Couverture inattendue")
    known=entries=0
    for row in rows:
        if type(row.get("known")) is not bool or not isinstance(row.get("entries"),list):raise ValueError("Jour invalide")
        if not row["known"] and row["entries"]:raise ValueError("Jour inconnu avec entrées")
        keys=[recipe_value(r)[:2] for r in row["entries"]]
        if len(keys)!=len(set(keys)):raise ValueError("Recettes dupliquées")
        known+=int(row["known"])
        entries+=len(keys)
    now=utc()
    status="observed" if known==len(expected) else "partial" if known else "unavailable"
    with write(path) as c:
        run=c.execute("INSERT INTO import_run(observed_at,source,requested,known,entries,status) VALUES(?,?,?,?,?,?)",(now,"calendar",len(expected),known,entries,status)).lastrowid
        for row in rows:
            if not row["known"]:continue # Failed read cannot erase previously known data.
            day=row["date"]
            c.execute("INSERT INTO calendar_day VALUES(?,?,?) ON CONFLICT(day) DO UPDATE SET observed_at=excluded.observed_at,run_id=excluded.run_id",(day,now,run))
            c.execute("DELETE FROM planned WHERE day=?",(day,))
            for recipe in row["entries"]:
                kind,rid=upsert_recipe(c,recipe)
                c.execute("INSERT INTO planned VALUES(?,?,?)",(day,kind,rid))
                c.execute("INSERT INTO planned_observation VALUES(?,?,?,?,?) ON CONFLICT(day,kind,recipe_id) DO UPDATE SET last_seen=excluded.last_seen",(day,kind,rid,now,now))
    return {"requested_days":len(expected),"known_days":known,"unknown_days":len(expected)-known,"planned_entries":entries,"status":status}

def import_history(path,payload):
    if not isinstance(payload,dict):raise ValueError("Historique invalide")
    status=payload.get("status")
    if status not in ("observed","partial"):
        with write(path) as c:
            c.execute("INSERT INTO import_run(observed_at,source,requested,known,entries,status) VALUES(?,?,?,?,?,?)",(utc(),"cooked_history",1,0,0,"unavailable"))
        return {"status":"unavailable","entries":0}
    rows=payload.get("entries")
    if not isinstance(rows,list) or len(rows)>100:raise ValueError("Historique invalide")
    checked=[(r,timestamp(r["cooked_at"])) for r in rows]
    now=utc()
    with write(path) as c:
        c.execute("INSERT INTO import_run(observed_at,source,requested,known,entries,status) VALUES(?,?,?,?,?,?)",(now,"cooked_history",1,1,len(rows),status))
        for r,stamp in checked:
            kind,rid=upsert_recipe(c,r)
            c.execute("INSERT INTO cooked_observation VALUES(?,?,?,?) ON CONFLICT(kind,recipe_id,cooked_at) DO UPDATE SET observed_at=excluded.observed_at",(kind,rid,stamp,now))
    return {"status":status,"entries":len(rows),"complete":False}

def record_feedback(path,day,recipe,outcome,appreciation=None):
    day=day_value(day)
    if day>dt.date.today().isoformat():raise ValueError("Repas futur")
    if outcome not in ("prepared","not_prepared") or (appreciation is not None and (type(appreciation) is not int or not 1<=appreciation<=5 or outcome!="prepared")):
        raise ValueError("Appréciation invalide")
    with write(path) as c:
        kind,rid=upsert_recipe(c,recipe)
        c.execute("INSERT INTO family_feedback VALUES(?,?,?,?,?,?) ON CONFLICT(day,kind,recipe_id) DO UPDATE SET outcome=excluded.outcome,appreciation=excluded.appreciation,updated_at=excluded.updated_at",(day,kind,rid,outcome,appreciation,utc()))

def summary(path):
    with connection(path,True) as c:
        assert_schema(c)
        c.execute("BEGIN")
        counts={t:c.execute("SELECT count(*) FROM "+t).fetchone()[0] for t in ("recipe","calendar_day","planned","planned_observation","cooked_observation","family_feedback","import_run")}
        bounds=c.execute("SELECT min(day),max(day) FROM calendar_day").fetchone()
        return {"schema_version":VERSION,"counts":counts,"calendar_first":bounds[0],"calendar_last":bounds[1],"semantics":"planned != prepared; source cooking observations != consumption"}

def context(path,start,end,limit=300):
    start,end=day_value(start),day_value(end)
    if not start<=end or (dt.date.fromisoformat(end)-dt.date.fromisoformat(start)).days>90 or type(limit) is not int or not 1<=limit<=500:raise ValueError("Période ou limite invalide")
    with connection(path,True) as c:
        assert_schema(c)
        c.execute("BEGIN")
        known=[dict(r) for r in c.execute("SELECT day,observed_at FROM calendar_day WHERE day BETWEEN ? AND ? ORDER BY day",(start,end))]
        result={"known_days":known,"source":"local_sqlite","semantics":"observations only; not a complete consumption log"}
        queries={
          "planned":("SELECT p.day,p.kind,p.recipe_id,r.title FROM planned p JOIN recipe r ON r.kind=p.kind AND r.id=p.recipe_id WHERE p.day BETWEEN ? AND ? ORDER BY p.day,p.kind,p.recipe_id",(start,end)),
          "previously_planned":("SELECT p.day,p.kind,p.recipe_id,r.title,p.first_seen,p.last_seen FROM planned_observation p JOIN recipe r ON r.kind=p.kind AND r.id=p.recipe_id WHERE p.day BETWEEN ? AND ? ORDER BY p.day,p.kind,p.recipe_id",(start,end)),
          "cooked_source":("SELECT p.cooked_at,p.kind,p.recipe_id,r.title FROM cooked_observation p JOIN recipe r ON r.kind=p.kind AND r.id=p.recipe_id WHERE substr(p.cooked_at,1,10) BETWEEN ? AND ? ORDER BY p.cooked_at,p.kind,p.recipe_id",(start,end)),
          "family_feedback":("SELECT p.day,p.kind,p.recipe_id,r.title,p.outcome,p.appreciation FROM family_feedback p JOIN recipe r ON r.kind=p.kind AND r.id=p.recipe_id WHERE p.day BETWEEN ? AND ? ORDER BY p.day,p.kind,p.recipe_id",(start,end))}
        for key,(sql,args) in queries.items():
            rows=[dict(r) for r in c.execute(sql+" LIMIT ?",(*args,limit+1))]
            result[key]=rows[:limit]
            result[key+"_truncated"]=len(rows)>limit
        return result

def verify(path):
    with connection(path,True) as c:
        assert_schema(c)
        if [r[0] for r in c.execute("PRAGMA integrity_check")]!=["ok"] or c.execute("PRAGMA foreign_key_check").fetchone() is not None:
            raise ValueError("Intégrité non validée")
    return True

def backup(path,target):
    path,target=Path(path).resolve(),Path(target).resolve()
    if path==target or target.exists():raise FileExistsError("Destination existante")
    target.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    # Exclusive reservation; no overwrite. SQLite backup API includes committed WAL data.
    fd=os.open(target,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
    os.close(fd)
    try:
        with connection(path,True) as src,connection(target) as dst:
            assert_schema(src)
            src.backup(dst)
        verify(target)
    except BaseException:
        target.unlink(missing_ok=True)
        raise
    return target
