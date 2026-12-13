"""Bounded, read-only browser for operational data; never expose authentication tables."""
import family_memory as mem

LABELS = {
    "recipe":"Recettes", "planned":"Calendrier Cookidoo observé",
    "planned_observation":"Historique des planifications", "cooked_observation":"Historique cuisiné",
    "calendar_day":"Jours observés", "import_run":"Imports", "family_feedback":"Appréciations",
    "bridge_selected_meal":"Soupers sélectionnés", "bridge_meal_component":"Composantes des repas",
    "bridge_recipe_traits":"Classification des recettes", "bridge_recipe_detail":"Détails en cache",
    "bridge_sync":"Synchronisations", "bridge_calendar_edit":"Modifications du calendrier",
    "bridge_meal_lock":"Repas verrouillés", "bridge_supper_week":"Semaines confirmées",
}
# Explicitly allow only known operational tables. New tables require review.
def ident(name):
    return '"' + name.replace('"', '""') + '"'

def tables(c):
    existing={r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    return [name for name in LABELS if name in existing]

def columns(c, table):
    if table not in tables(c):
        raise ValueError("Table non disponible")
    return [dict(r) for r in c.execute("PRAGMA table_info("+ident(table)+")") if r["type"].upper()!="BLOB" and r["name"] not in ("owner",)]

def overview(path):
    with mem.connection(path,True) as c:
        mem.assert_schema(c)
        return [{"name":name,"label":LABELS[name],"count":c.execute("SELECT count(*) FROM "+ident(name)).fetchone()[0]} for name in tables(c)]

def browse(path, table, *, q="", column="", value="", sort="", direction="asc", page=1, limit=50):
    if type(page) is not int or not 1<=page<=10000 or limit not in (25,50,100) or direction not in ("asc","desc"):
        raise ValueError("Pagination ou tri invalide")
    if len(q)>200 or len(value)>500:
        raise ValueError("Filtre trop long")
    with mem.connection(path,True) as c:
        mem.assert_schema(c)
        c.execute("BEGIN")
        cols=columns(c,table)
        names=[r["name"] for r in cols]
        if (column and column not in names) or (sort and sort not in names):
            raise ValueError("Colonne invalide")
        clauses=[]; params=[]
        if q:
            clauses.append("("+" OR ".join("instr(lower(CAST("+ident(n)+" AS TEXT)),lower(?))>0" for n in names)+")")
            params.extend([q]*len(names))
        if column and value:
            clauses.append("CAST("+ident(column)+" AS TEXT)=?")
            params.append(value)
        where=" WHERE "+" AND ".join(clauses) if clauses else ""
        source=" FROM "+ident(table)+where
        count=c.execute("SELECT count(*)"+source,params).fetchone()[0]
        order=[sort] if sort else []
        order.extend(r["name"] for r in sorted(cols,key=lambda r:r["pk"]) if r["pk"] and r["name"] not in order)
        if not order:order=names[:1]
        ordering=" ORDER BY "+",".join(ident(n)+" "+direction.upper() for n in order)
        rows=c.execute("SELECT "+",".join(ident(n) for n in names)+source+ordering+" LIMIT ? OFFSET ?",[*params,limit,(page-1)*limit])
        return {"table":table,"columns":cols,"total":count,"page":page,"limit":limit,
                "rows":[{k:(v[:4000] if isinstance(v,str) else v) for k,v in dict(row).items()} for row in rows]}
