"""Shared inventory and period shopping lists. Forecasts never consume stock."""
import datetime as dt
import json
import secrets

import family_analytics as ana
import family_calendar as cal
from family_catalog import migrate
import family_memory as mem
import family_needs as needs

LEVELS = ("absent","low","sufficient","abundant","unknown")
SCHEMA = (
    """CREATE TABLE bridge_stock(
        id TEXT PRIMARY KEY, ingredient_id TEXT NOT NULL REFERENCES bridge_ingredient(id),
        mode TEXT NOT NULL CHECK(mode IN ('pantry','frozen')),
        level TEXT CHECK(level IN ('absent','low','sufficient','abundant','unknown')),
        unit TEXT, quantity REAL CHECK(quantity>=0), pieces INTEGER CHECK(pieces>0),
        piece_weight_g REAL CHECK(piece_weight_g>0), purchased TEXT, frozen TEXT,
        validated TEXT NOT NULL, revision INTEGER NOT NULL CHECK(revision>0),
        CHECK((mode='pantry' AND level IS NOT NULL AND unit IS NULL AND quantity IS NULL
            AND pieces IS NULL AND piece_weight_g IS NULL) OR (mode='frozen' AND level IS NULL)),
        CHECK(quantity IS NULL OR unit IS NOT NULL)) STRICT""",
    "CREATE UNIQUE INDEX bridge_pantry_identity ON bridge_stock(ingredient_id) WHERE mode='pantry'",
    """CREATE TABLE bridge_shopping(
        start TEXT NOT NULL, days INTEGER NOT NULL CHECK(days IN (3,5,7,14)),
        key TEXT NOT NULL, document TEXT NOT NULL CHECK(json_valid(document)),
        revision INTEGER NOT NULL CHECK(revision>0), PRIMARY KEY(start,days,key)) STRICT""",
)


def versioned(c, table, where, parameters, expected):
    row = c.execute(f"SELECT revision FROM {table} WHERE {where}", parameters).fetchone()
    actual = row[0] if row else 0
    if type(expected) is not int or expected != actual:
        raise cal.Conflict("Données modifiées sur un autre appareil; actualiser.")
    return actual + 1


def save_stock(path,data):
    mode = data.get("mode")
    if mode not in ("pantry","frozen"):
        raise ValueError("Type de stock invalide")
    ingredient = needs.text(data["ingredient_id"],200)
    identifier = needs.text(data["id"],160) if data.get("id") else (
        "pantry:"+ingredient if mode=="pantry" else secrets.token_hex(12))
    level = data.get("level") if mode=="pantry" else None
    if mode=="pantry" and level not in LEVELS:
        raise ValueError("Niveau invalide")
    dimension, unit, factor = needs.unit(data.get("unit"))
    quantity = needs.amount(data.get("quantity"))
    pieces, weight = data.get("pieces"), needs.amount(data.get("piece_weight_g"))
    if quantity is not None and dimension is None or pieces is not None and (type(pieces) is not int or not 1<=pieces<=10000):
        raise ValueError("Quantité ou pièces invalides")
    quantity = quantity*factor if quantity is not None else None
    purchased = mem.day_value(data["purchased"]) if data.get("purchased") else None
    frozen = mem.day_value(data["frozen"]) if data.get("frozen") else None
    with mem.write(path) as c:
        migrate(c,9,needs.SCHEMA);migrate(c,10,SCHEMA)
        revision = versioned(c,"bridge_stock","id=?",(identifier,),data.get("revision",0))
        if data.get("remove") is True:
            c.execute("DELETE FROM bridge_stock WHERE id=?", (identifier,))
            return {"id":identifier,"removed":True}
        c.execute("""INSERT INTO bridge_stock VALUES(?,?,?,?,?,?,?,?,?,?,?,?)
             ON CONFLICT(id) DO UPDATE SET ingredient_id=excluded.ingredient_id,mode=excluded.mode,
             level=excluded.level,unit=excluded.unit,quantity=excluded.quantity,pieces=excluded.pieces,
             piece_weight_g=excluded.piece_weight_g,purchased=excluded.purchased,frozen=excluded.frozen,
             validated=excluded.validated,revision=excluded.revision""",
            (identifier,ingredient,mode,level,unit,quantity,pieces,weight,purchased,frozen,mem.utc(),revision))
    return {"id":identifier,"revision":revision}


def stocks(c):
    if not ana.exists(c,"bridge_stock"):
        return []
    rows = [dict(r) for r in c.execute("""SELECT s.*,i.name,i.category FROM bridge_stock s
        JOIN bridge_ingredient i ON i.id=s.ingredient_id ORDER BY i.name,s.id""")]
    today = dt.date.today()
    for row in rows:
        row["review_due"] = (today-dt.date.fromisoformat(row["validated"][:10])).days>=30
    return rows


def inventory(path):
    with mem.connection(path,True) as c:
        mem.assert_schema(c)
        c.execute("BEGIN")
        ingredients,_,_=needs.registry(c)
        return {"ingredients":list(ingredients.values()),"stock":stocks(c)}


def allocation(stock, requirements, ingredients):
    requested = {}
    for row in requirements:
        if row["known_min"] is not None:
            requested.setdefault(row["ingredient_id"],set()).add(row["unit"])
    totals = {}
    for row in stock:
        if row["mode"] != "frozen" or row["review_due"]:
            continue
        identifier = row["ingredient_id"]
        amounts = {}
        if row["quantity"] is not None:
            amounts[row["unit"]] = row["quantity"]
        if row["pieces"] is not None:
            amounts.setdefault("unité",row["pieces"])
            if row["piece_weight_g"] is not None:
                amounts.setdefault("g",row["pieces"]*row["piece_weight_g"])
        units = [candidate for candidate in amounts if candidate in requested.get(identifier,())]
        if units:
            preferred = ingredients.get(identifier,{}).get("unit")
            unit = preferred if preferred in units else units[0]
            key = identifier,unit
            totals[key] = totals.get(key,0)+amounts[unit]
    return totals


def availability(need,stock,allocated):
    same = [row for row in stock if row["ingredient_id"] == need["ingredient_id"]]
    pantry = next((row["level"] for row in same if row["mode"]=="pantry" and not row["review_due"]), None)
    available = allocated.get((need["ingredient_id"],need["unit"]),0 if pantry=="absent" else None)
    low, high = need["known_min"], need["known_max"]
    if available is None or low is None:
        status = "missing" if pantry=="absent" else "unknown"
        return {"status":status,"available":available,"net_min":None,"net_max":None,"pantry":pantry}
    short_low, short_high = max(low-available,0), max(high-available,0)
    status = ("missing" if available==0 and high>0 else "partial" if short_high>0 else
              "unknown" if need["unknown"] else "available")
    return {"status":status,"available":available,"net_min":short_low,
            "net_max":None if need["unknown"] else short_high,"pantry":pantry}


def supply(path,start,days):
    with mem.connection(path,True) as c:
        mem.assert_schema(c)
        c.execute("BEGIN")
        report = needs.consolidate(c,start,days)
        stock = stocks(c)
        ingredients,_,_=needs.registry(c)
        allocated=allocation(stock,report["ingredients"],ingredients)
        edits = {}
        if ana.exists(c,"bridge_shopping"):
            edits = {key:dict(json.loads(payload),revision=rev) for key,payload,rev in c.execute(
                "SELECT key,document,revision FROM bridge_shopping WHERE start=? AND days=?", (start,days))}
        shopping = []
        for need in report["ingredients"]:
            forecast = availability(need,stock,allocated)
            edit = edits.pop(need["key"],{})
            shopping.append({**need,**forecast,"revision":0,**edit})
        for key,edit in edits.items():
            if key.startswith("manual:"):
                shopping.append({"key":key,"status":"manual","category":"À classer",**edit})
        report["shopping"] = sorted(shopping,key=lambda x:(x.get("store") or "",x["category"],x["name"]))
    return report


def save_item(path,data):
    start = mem.day_value(data["start"])
    days = data["days"]
    if type(days) is not int or days not in needs.HORIZONS:
        raise ValueError("Horizon invalide")
    key = needs.text(data["key"],1024) if data.get("key") else "manual:"+secrets.token_hex(12)
    values = {}
    for field in ("name","store","category","display_unit"):
        if field in data:
            if data[field] or field in ("store","display_unit"):
                values[field] = needs.text(data[field],500) if data[field] else None
    if key.startswith("manual:") and not values.get("name"):
        raise ValueError("Nom requis")
    for field in ("validated","purchased"):
        if field in data:
            if type(data[field]) is not bool:
                raise ValueError("État invalide")
            values[field] = data[field]
    if "override_quantity" in data:
        values["override_quantity"] = needs.amount(data["override_quantity"])
    with mem.write(path) as c:
        migrate(c,9,needs.SCHEMA);migrate(c,10,SCHEMA)
        revision = versioned(c,"bridge_shopping","start=? AND days=? AND key=?",(start,days,key),data.get("revision",0))
        if data.get("remove") is True:
            c.execute("DELETE FROM bridge_shopping WHERE start=? AND days=? AND key=?", (start,days,key))
            return {"key":key,"removed":True}
        c.execute("""INSERT INTO bridge_shopping VALUES(?,?,?,?,?)
             ON CONFLICT(start,days,key) DO UPDATE SET document=excluded.document,revision=excluded.revision""",
             (start,days,key,json.dumps(values),revision))
    return {"key":key,"revision":revision}
