"""Versioned UTF-8 .cook documents with a derived index from official CookCLI 0.42."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

import family_analytics as ana
import family_calendar as cal
from family_catalog import migrate
import family_memory as mem
import family_needs as needs

MODES = ("cookidoo_native","cookidoo_adapted","hybrid","external")
SOURCES = ("book","photo","website","personal","chat","adapted","other")
MAX_DOCUMENT = 64 * 1024
SCHEMA = (
    """CREATE TABLE bridge_cook_document(
        id TEXT PRIMARY KEY, revision INTEGER NOT NULL CHECK(revision>0),
        approved_version INTEGER, created_recipe TEXT,
        created_kind TEXT GENERATED ALWAYS AS ('created') STORED,
        FOREIGN KEY(created_kind,created_recipe) REFERENCES recipe(kind,id),
        FOREIGN KEY(id,approved_version) REFERENCES bridge_cook_version(document_id,version)) STRICT""",
    """CREATE TABLE bridge_cook_version(
        document_id TEXT NOT NULL REFERENCES bridge_cook_document(id),
        version INTEGER NOT NULL CHECK(version>0), fingerprint TEXT NOT NULL UNIQUE,
        filename TEXT NOT NULL, original BLOB NOT NULL,
        provenance TEXT NOT NULL CHECK(json_valid(provenance)),
        indexed TEXT NOT NULL CHECK(json_valid(indexed)), imported_at TEXT NOT NULL,
        PRIMARY KEY(document_id,version)) STRICT""",
)


def parser():
    executable = os.environ.get("COOKCLI") or shutil.which("cook") or shutil.which("cook.exe")
    if not executable:
        raise ValueError("CookCLI 0.42.0 requis (variable COOKCLI ou PATH)")
    return str(Path(executable).resolve())


def parse(raw):
    if not 1 <= len(raw) <= MAX_DOCUMENT or b"\0" in raw:
        raise ValueError("Document Cooklang invalide ou trop volumineux")
    raw.decode("utf-8",errors="strict")
    command = parser()
    with tempfile.TemporaryDirectory(prefix="cookidoo-parse-") as directory:
        version = subprocess.run([command,"--version"],cwd=directory,capture_output=True,timeout=10,check=True)
        if not version.stdout.startswith(b"cookcli 0.42.0 "):
            raise ValueError("Version CookCLI non vérifiée")
        result = subprocess.run([command,"recipe","--format","json"],input=raw,
                                cwd=directory,capture_output=True,timeout=10,check=False)
    if result.returncode or len(result.stdout)>2*1024*1024:
        raise ValueError("CookCLI n’a pas pu analyser le document")
    data = json.loads(result.stdout)
    if not isinstance(data,dict) or not data.get("sections") or not isinstance(data.get("ingredients"),list):
        raise ValueError("Au moins une section Cooklang requise")
    warnings = result.stderr.decode("utf-8",errors="replace").strip()[:2000]
    return {"parser":"cookcli 0.42.0","warnings":warnings,"parsed":data}


def metadata(index,filename):
    meta = index["parsed"].get("metadata",{}).get("map",{})
    title = meta.get("title") or filename[:-5]
    servings = str(meta.get("servings",""))
    return needs.text(title,500), int(servings) if servings.isdecimal() and 1<=int(servings)<=100 else None


def ingest(path,documents):
    if not isinstance(documents,list) or not 1<=len(documents)<=12:
        raise ValueError("Importer de 1 à 12 documents")
    checked = []
    for document in documents:
        filename = needs.text(document["filename"],180)
        if not filename.lower().endswith(".cook") or any(char in filename for char in ("/","\\",":")):
            raise ValueError("Un nom de fichier .cook est requis")
        content = document["content"]
        if not isinstance(content,str):
            raise ValueError("Document UTF-8 requis")
        kind = document.get("source","other")
        if kind not in SOURCES:
            raise ValueError("Provenance inconnue")
        provenance = {"source":kind,"note":needs.text(document["note"],1000) if document.get("note") else None}
        raw=content.encode("utf-8")
        index=parse(raw)
        metadata(index,filename)
        checked.append((document,filename,raw,index,provenance,hashlib.sha256(raw).hexdigest()))
    results = []
    with mem.write(path) as c:
        migrate(c,11,SCHEMA)
        for document,filename,raw,index,provenance,fingerprint in checked:
            duplicate=c.execute("SELECT document_id,version FROM bridge_cook_version WHERE fingerprint=?",(fingerprint,)).fetchone()
            if duplicate:
                results.append({"id":duplicate[0],"version":duplicate[1],"duplicate":True})
                continue
            identifier = document.get("id") or "cook-"+fingerprint[:28]
            if document.get("id"):
                current=c.execute("SELECT revision FROM bridge_cook_document WHERE id=?",(identifier,)).fetchone()
                if not current or type(document.get("revision")) is not int or current[0]!=document["revision"]:
                    raise cal.Conflict("Document changé; actualiser avant de créer la version")
                c.execute("UPDATE bridge_cook_document SET revision=revision+1 WHERE id=?",(identifier,))
            else:
                c.execute("INSERT INTO bridge_cook_document(id,revision) VALUES(?,1)",(identifier,))
            version=c.execute("SELECT coalesce(max(version),0)+1 FROM bridge_cook_version WHERE document_id=?",(identifier,)).fetchone()[0]
            c.execute("INSERT INTO bridge_cook_version VALUES(?,?,?,?,?,?,?,?)",
                      (identifier,version,fingerprint,filename,raw,json.dumps(provenance),json.dumps(index),mem.utc()))
            results.append({"id":identifier,"version":version,"duplicate":False})
    return results


def listing(path):
    with mem.connection(path,True) as c:
        mem.assert_schema(c)
        if not ana.exists(c,"bridge_cook_document"):
            return []
        return [dict(row) for row in c.execute("""SELECT d.id,d.revision,d.approved_version,
            v.filename,v.version,v.imported_at FROM bridge_cook_document d JOIN bridge_cook_version v
            ON v.document_id=d.id ORDER BY v.imported_at DESC LIMIT 200""")]


def get_version(c,identifier,version):
    if not ana.exists(c,"bridge_cook_version"):
        raise ValueError("Recette absente")
    row=c.execute("SELECT * FROM bridge_cook_version WHERE document_id=? AND version=?",(identifier,version)).fetchone()
    if not row:
        raise ValueError("Version absente")
    return row


def view(path,identifier,version):
    with mem.connection(path,True) as c:
        mem.assert_schema(c)
        row=get_version(c,identifier,version)
        index=json.loads(row["indexed"])
        _, aliases, _=needs.registry(c)
        matches={item["name"]:aliases.get(ana.norm(item["name"])) for item in index["parsed"]["ingredients"]}
        return {"id":identifier,"version":version,"filename":row["filename"],
                "content":row["original"].decode("utf-8"),"provenance":json.loads(row["provenance"]),
                "matches":matches,**index}


def approval(path,data):
    from family_planner import PROFILE_SCHEMA
    identifier,version = data["id"],data["version"]
    category = data.get("category","unclassified")
    mode = data.get("mode","external")
    if category not in ana.CATEGORY or mode not in MODES or data.get("reviewed") is not True:
        raise ValueError("Confirmer la révision avant approbation")
    with mem.write(path) as c:
        row=get_version(c,identifier,version)
        indexes=json.loads(row["indexed"])
        doc=c.execute("SELECT revision FROM bridge_cook_document WHERE id=?",(identifier,)).fetchone()
        if type(data.get("revision")) is not int or doc[0]!=data["revision"]:
            raise cal.Conflict("Document changé; actualiser avant approbation")
        title,servings=metadata(indexes,row["filename"])
        mem.upsert_recipe(c,{"kind":"unknown","id":identifier,"title":title})
        migrate(c,3,PROFILE_SCHEMA)
        parsed=indexes["parsed"]
        ingredients=[ana.norm(x["name"]) for x in parsed["ingredients"] if not x.get("reference")]
        traits={"category":category,"ingredients":ingredients,"execution_mode":mode}
        if servings is not None:
            traits["portions"]=servings
        c.execute("""INSERT INTO bridge_recipe_traits VALUES('unknown',?,?)
             ON CONFLICT(kind,recipe_id) DO UPDATE SET document=excluded.document""",
             (identifier,json.dumps(traits,ensure_ascii=False)))
        c.execute("UPDATE bridge_cook_document SET approved_version=?,created_recipe=?,revision=revision+1 WHERE id=?",
                  (version,data.get("created_recipe") or None,identifier))
    return {"id":identifier,"version":version}


def number(value):
    if isinstance(value,dict):
        if value.get("type") in ("regular","fraction"):
            return needs.amount(value.get("value"))
    return None


def indexed_ingredients(index):
    for item in index["parsed"]["ingredients"]:
        relation=item.get("relation",{}).get("relation",{})
        if relation.get("type")=="reference" and not item.get("reference"):
            continue
        quantity=item.get("quantity") or {}
        value=quantity.get("value") or {}
        low=high=None
        if value.get("type")=="number":
            low=number(value.get("value"))
        elif value.get("type")=="range":
            low=number(value["value"].get("start"))
            high=number(value["value"].get("end"))
        yield {"name":item["name"],"unit":quantity.get("unit") or ("unité" if low is not None else None),
               "quantity":low,"quantity_max":high,"scalable":quantity.get("scalable",True),
               "original_description":value.get("value") if value.get("type")=="text" else item.get("note"),
               "subrecipe":item.get("reference"),"approximate":value.get("type")=="text"}


def approved_documents(c):
    return list(c.execute("""SELECT v.document_id,v.filename,v.indexed FROM bridge_cook_document d
            JOIN bridge_cook_version v ON v.document_id=d.id AND v.version=d.approved_version"""))


def expand_subrecipes(row, documents, visited, budget):
    index=json.loads(row["indexed"])
    for item in indexed_ingredients(index):
        if budget[0]<=0:
            yield {**item,"subrecipe":True,"name":"Limite de composition atteinte"}
            return
        budget[0]-=1
        ref=item["subrecipe"]
        if not ref:
            yield item
            continue
        # Explicit batch units have deterministic meaning. Parts, weights and unresolved paths need review.
        candidates=[candidate for candidate in documents
                    if candidate["filename"][:-5].casefold()==ref["name"].casefold()]
        low,high=item["quantity"],item["quantity_max"]
        if (len(candidates)!=1 or any(part!="." for part in ref["components"]) or
            ana.norm(item["unit"] or "") not in ("batch","batches","lot","lots") or low is None
            or candidates[0]["document_id"] in visited or len(visited)>=8):
            yield item
            continue
        target=candidates[0]
        for ingredient in expand_subrecipes(target,documents,(*visited,target["document_id"]),budget):
            child_low,child_high=ingredient["quantity"],ingredient["quantity_max"]
            if child_low is not None:
                minimum=child_low*low
                maximum=(child_high if child_high is not None else child_low)*(high if high is not None else low)
                if maximum>1e9:
                    yield item
                    break
                ingredient=dict(ingredient,quantity=minimum,quantity_max=maximum if minimum!=maximum else None)
            yield dict(ingredient,scalable=item["scalable"],subrecipe_path=[
                target["filename"],*ingredient.get("subrecipe_path",())])


def ingredient_entries(c,ref):
    if not ana.exists(c,"bridge_cook_document"):
        return None,None,"cooklang"
    documents=approved_documents(c)
    document=next((row for row in documents if row["document_id"]==ref["id"]),None)
    if document is None:
        return None,None,"cooklang"
    _,servings=metadata(json.loads(document["indexed"]),document["filename"])
    return list(expand_subrecipes(document,documents,(ref["id"],),[2000])),servings,"cooklang"


def rebuild(path):
    with mem.connection(path,True) as c:
        mem.assert_schema(c)
        if not ana.exists(c,"bridge_cook_version"):
            return 0
        documents=list(c.execute("SELECT document_id,version,original,fingerprint FROM bridge_cook_version"))
    indexes=[]
    for identifier,version,raw,fingerprint in documents:
        if hashlib.sha256(raw).hexdigest()!=fingerprint:
            raise ValueError("Empreinte d’un document Cooklang invalide")
        indexes.append((json.dumps(parse(raw)),identifier,version))
    with mem.write(path) as c:
        c.executemany("UPDATE bridge_cook_version SET indexed=? WHERE document_id=? AND version=?",indexes)
    return len(indexes)
