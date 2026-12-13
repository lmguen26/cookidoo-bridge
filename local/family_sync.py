"""Durable confirmation and reconciliation for a single eligible Cookidoo addition per day."""
import datetime as dt
import json
import secrets

import family_calendar as calendar
from family_catalog import migrate
import family_memory as mem
import family_analytics as ana

SCHEMA = (
    """CREATE TABLE bridge_sync(
        id TEXT PRIMARY KEY, day TEXT NOT NULL, etag TEXT NOT NULL,
        created_at TEXT NOT NULL, owner TEXT NOT NULL, status TEXT NOT NULL,
        plan TEXT NOT NULL CHECK(json_valid(plan)), observed TEXT NOT NULL CHECK(json_valid(observed)),
        result TEXT CHECK(result IS NULL OR json_valid(result))) STRICT""",
    "CREATE INDEX bridge_sync_day ON bridge_sync(day,status)",
)


def read_remote(connection, day):
    response = connection.run("calendar_compare", {"dates": [day]})
    rows = response.get("days", [])
    if len(rows) != 1 or rows[0].get("date") != day or rows[0].get("known") is not True:
        raise ValueError("Calendrier Cookidoo non vérifiable")
    return rows[0]


def key(recipe):
    return recipe["kind"], recipe["id"]


def preview(path, connection, day, owner, recipe_key=None):
    day = calendar.editable(day)
    state = calendar.read(path, day, day)["days"][0]
    read_failed = False
    try:
        remote = read_remote(connection, day)
        mem.import_calendar(path, {"days": [remote]}, [day])
    except Exception:
        remote = {"entries":[]}
        read_failed = True
    observed = {key(ref) for ref in remote["entries"]}
    items = [{"recipe": ref, "status": ("local_only" if not eligible(ref) else
              "failed" if read_failed else "already_present" if key(ref) in observed else "pending")}
             for ref in state["components"] if recipe_key is None or key(ref)==recipe_key]
    pending = [item["recipe"] for item in items if item["status"] == "pending"]
    status = "pending" if len(pending) == 1 and (recipe_key is not None or not observed) else "conflict" if pending else "already_present"
    if not items or all(item["status"] == "local_only" for item in items):
        status = "local_only"
    if read_failed and any(eligible(ref) for ref in state["components"]):
        status = "failed"
    identifier = secrets.token_urlsafe(24)
    with mem.write(path) as c:
        migrate(c, 8, SCHEMA)
        if c.execute("SELECT 1 FROM bridge_sync WHERE day=? AND status='uncertain'", (day,)).fetchone():
            status = "uncertain"
        c.execute("INSERT INTO bridge_sync VALUES(?,?,?,?,?,?,?,?,NULL)",
                  (identifier, day, state["etag"], mem.utc(), owner, status,
                   json.dumps(pending), json.dumps(remote["entries"])))
    return {"id": identifier, "day": day, "status": status, "items": items, "observed": remote["entries"]}


def eligible(ref):
    return ref["kind"] in ("official", "created") and not ref["id"].startswith("cook-")


def stored(c, identifier, owner):
    row = c.execute("SELECT * FROM bridge_sync WHERE id=? AND owner=?", (identifier, owner)).fetchone()
    if not row:
        raise ValueError("Aperçu absent")
    return row


def finish(path, identifier, status, detail):
    with mem.write(path) as c:
        c.execute("UPDATE bridge_sync SET status=?,result=? WHERE id=? AND status='uncertain'",
                  (status, json.dumps(detail), identifier))
    return {"id": identifier, "status": status, "detail": detail}


def confirm(path, connection, identifier, owner, allow_existing=False):
    if not isinstance(identifier, str) or len(identifier) != 32:
        raise ValueError("Confirmation invalide")
    with mem.write(path) as c:
        migrate(c, 8, SCHEMA)
        row = stored(c, identifier, owner)
        status, day = row["status"], calendar.editable(row["day"])
        if status != "pending":
            return {"id": identifier, "status": status}
        age = dt.datetime.now(dt.timezone.utc) - dt.datetime.fromisoformat(row["created_at"])
        if age.total_seconds() > 120 or row["etag"] != calendar.read_day(c, day)["etag"]:
            c.execute("UPDATE bridge_sync SET status='conflict' WHERE id=?", (identifier,))
            return {"id": identifier, "status": "conflict"}
        if c.execute("SELECT 1 FROM bridge_sync WHERE day=? AND status='uncertain'", (day,)).fetchone():
            return {"id": identifier, "status": "uncertain"}
        recipe, = json.loads(row["plan"])
        # Commit the uncertainty before crossing the network boundary.
        c.execute("UPDATE bridge_sync SET status='uncertain' WHERE id=?", (identifier,))
    try:
        response = connection.confirm_addition(day, recipe, allow_existing=True) if allow_existing else connection.confirm_addition(day, recipe)
    except Exception:
        return {"id": identifier, "status": "uncertain"}
    status = response.get("status")
    if status in {"verified", "already_present"}:
        try:
            observed = read_remote(connection, day)
            mem.import_calendar(path, {"days": [observed]}, [day])
        except Exception:
            return {"id": identifier, "status": "uncertain"}
        if {key(recipe), *(key(ref) for ref in json.loads(row['observed']))} <= {key(ref) for ref in observed["entries"]}:
            return finish(path, identifier, status, {"date": day})
    elif status == "failed":
        return finish(path, identifier, "failed", {"date":day,"before_write":True})
    elif status in {"occupied", "changed", "blocked"}:
        return finish(path, identifier, "conflict", {"date": day})
    return {"id": identifier, "status": "uncertain"}


def reconcile(path, connection, identifier, owner):
    with mem.connection(path, True) as c:
        mem.assert_schema(c)
        # A new administrator session may reconcile after a restart or revocation.
        row = c.execute("SELECT * FROM bridge_sync WHERE id=?", (identifier,)).fetchone()
        if not row:
            raise ValueError("Aperçu absent")
        if row["status"] != "uncertain":
            return {"id": identifier, "status": row["status"]}
        pending = json.loads(row["plan"])
        day = row["day"]
    observed = read_remote(connection, day)
    mem.import_calendar(path, {"days": [observed]}, [day])
    if pending and {key(ref) for ref in pending} <= {key(ref) for ref in observed["entries"]}:
        return finish(path, identifier, "verified", {"date": day})
    return {"id": identifier, "status": "uncertain", "detail": {"date": day, "observed": "missing"}}


def journal(path, start, end):
    calendar.range_dates(start, end)
    with mem.connection(path, True) as c:
        mem.assert_schema(c)
        if not ana.exists(c, "bridge_sync"):
            return []
        rows = c.execute("""SELECT id,day,status,created_at,plan,observed,result FROM bridge_sync
            WHERE day BETWEEN ? AND ? ORDER BY created_at DESC LIMIT 100""", (start, end))
        return [dict(row, plan=json.loads(row['plan']), observed=json.loads(row['observed']), result=json.loads(row['result']) if row['result'] else None) for row in rows]


def publish_day(path, connection, day, etag, owner, emit=lambda message: None):
    """Publish every saved component independently; never retry uncertain writes."""
    day = calendar.editable(day)
    state = calendar.read(path, day, day)["days"][0]
    if state["etag"] != etag:
        raise calendar.Conflict("Le plan a changé; actualiser avant publication.")
    results = []
    for recipe in state["components"]:
        if calendar.read(path, day, day)["days"][0]["etag"] != etag:
            raise calendar.Conflict("Le plan a changé pendant la publication.")
        emit(day+" | "+recipe["title"]+" | Lecture Cookidoo")
        if not eligible(recipe):
            status = "local_only"
        else:
            p = preview(path, connection, day, owner, key(recipe))
            status = p["status"]
            if status == "pending":
                emit(day+" | "+recipe["title"]+" | Envoi")
                status = confirm(path, connection, p["id"], owner, allow_existing=True)["status"]
        results.append({"recipe":recipe,"status":status})
        emit(day+" | "+recipe["title"]+" | "+status)
    return {"day":day,"items":results}
