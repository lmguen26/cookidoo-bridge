"""Deterministic local analytics over calendar snapshots, not consumption.
Policy is stored in an additive, versioned SQLite table; original schema stays v1
for compatibility with earlier readers. Policy writes are explicit local actions.
"""
import datetime as dt
from collections import Counter,defaultdict
from itertools import combinations
import re
import unicodedata
import family_memory as mem

CATEGORY=("main","side","sauce","dessert","base","drink","technical","unclassified")
COFFEE=re.compile(r"^(?:(?:mouture|moudre|broyage|broyer) (?:du |de |des |les )?(?:grains de )?cafe|cafe moulu|grains de cafe moulus|grinding coffee beans|grind coffee beans|ground coffee|coffee grinding|moler (?:granos de )?cafe|cafe molido)(?: thermomix)?$")

def norm(s):
    return " ".join(re.sub(r"[^a-z0-9]+"," ", "".join(x for x in unicodedata.normalize("NFKD",s.casefold()) if not unicodedata.combining(x))).split())

def suggested_technical(title):
    return bool(COFFEE.fullmatch(norm(title)))

def policy_tables(c):
    c.execute("""CREATE TABLE IF NOT EXISTS analytics_recipe_policy_v1(
       kind TEXT NOT NULL, recipe_id TEXT NOT NULL,
       category TEXT NOT NULL CHECK(category IN ('main','side','sauce','dessert','base','drink','technical','unclassified')),
       excluded INTEGER NOT NULL CHECK(excluded IN (0,1)),
       reason TEXT NOT NULL CHECK(length(reason)<=300),updated_at TEXT NOT NULL,
       PRIMARY KEY(kind,recipe_id),FOREIGN KEY(kind,recipe_id) REFERENCES recipe(kind,id)) STRICT""")
    c.execute("""CREATE TABLE IF NOT EXISTS analytics_period_v1(
       id INTEGER PRIMARY KEY, start_day TEXT NOT NULL,end_day TEXT NOT NULL,
       label TEXT NOT NULL CHECK(length(label) BETWEEN 1 AND 200),
       CHECK(start_day<=end_day),UNIQUE(start_day,end_day,label)) STRICT""")

def exists(c,table):
    return c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(table,)).fetchone() is not None

def set_policy(path,kind,rid,category,excluded,reason=""):
    if category not in CATEGORY or type(excluded) is not bool or not isinstance(reason,str) or len(reason)>300:
        raise ValueError("Politique invalide")
    with mem.write(path) as c:
        policy_tables(c)
        if c.execute("SELECT 1 FROM recipe WHERE kind=? AND id=?",(kind,rid)).fetchone() is None:
            raise ValueError("Recette inconnue")
        c.execute("""INSERT INTO analytics_recipe_policy_v1 VALUES(?,?,?,?,?,?)
         ON CONFLICT(kind,recipe_id) DO UPDATE SET category=excluded.category,excluded=excluded.excluded,reason=excluded.reason,updated_at=excluded.updated_at""",
         (kind,rid,category,int(excluded),reason,mem.utc()))

def add_period(path,start,end,label):
    start,end=mem.day_value(start),mem.day_value(end)
    if start>end or not isinstance(label,str) or not 1<=len(label.strip())<=200:raise ValueError("Période invalide")
    with mem.write(path) as c:
        policy_tables(c)
        c.execute("INSERT OR IGNORE INTO analytics_period_v1(start_day,end_day,label) VALUES(?,?,?)",(start,end,label.strip()))

def remove_period(path,period_id):
    if type(period_id) is not int or period_id<1:raise ValueError("Identifiant invalide")
    with mem.write(path) as c:
        policy_tables(c)
        c.execute("DELETE FROM analytics_period_v1 WHERE id=?",(period_id,))

def policies(c):
    rules={}
    if exists(c,"analytics_recipe_policy_v1"):
        rules={(r["kind"],r["recipe_id"]):dict(r) for r in c.execute("SELECT * FROM analytics_recipe_policy_v1")}
    periods=[dict(r) for r in c.execute("SELECT * FROM analytics_period_v1 ORDER BY start_day,id")] if exists(c,"analytics_period_v1") else []
    return rules,periods

def read_policy(path):
    with mem.connection(path,True) as c:
        mem.assert_schema(c)
        c.execute("BEGIN")
        rules,periods=policies(c)
        recipes=[dict(r) for r in c.execute("SELECT kind,id,title FROM recipe ORDER BY title,kind,id")]
    return {"rules":list(rules.values()),"periods":periods,"coffee_suggestions":[r for r in recipes if suggested_technical(r["title"]) and (r["kind"],r["id"]) not in rules]}

def age_weight(days):
    # Explicit proposed weights; not a prediction of liking.
    return 1.0 if days<365 else .8 if days<730 else .6 if days<1095 else .4 if days<1825 else .2

def analyze(path,start=None,end=None,limit=50,forgotten_days=365,min_pair=2):
    if type(limit) is not int or not 1<=limit<=100 or type(forgotten_days) is not int or not 30<=forgotten_days<=3650 or type(min_pair) is not int or not 2<=min_pair<=100:
        raise ValueError("Paramètre analytique invalide")
    with mem.connection(path,True) as c:
        mem.assert_schema(c)
        c.execute("BEGIN")
        bounds=c.execute("SELECT min(day),max(day) FROM calendar_day").fetchone()
        if not bounds[0]:return {"status":"empty","semantics":"planned_only_not_consumption"}
        first_entry=c.execute("SELECT min(day) FROM planned").fetchone()[0]
        start=mem.day_value(start or first_entry or bounds[0])
        end=mem.day_value(end or min(bounds[1],dt.date.today().isoformat()))
        begin,finish=dt.date.fromisoformat(start),dt.date.fromisoformat(end)
        if begin>finish or (finish-begin).days>7305 or finish>dt.date.today():raise ValueError("Période analytique invalide")
        rules,periods=policies(c)
        known={r[0] for r in c.execute("SELECT day FROM calendar_day WHERE day BETWEEN ? AND ?",(start,end))}
        rows=[dict(r) for r in c.execute("""SELECT p.day,p.kind,p.recipe_id AS id,r.title
            FROM planned p JOIN recipe r ON r.kind=p.kind AND r.id=p.recipe_id
            WHERE p.day BETWEEN ? AND ? ORDER BY p.day,p.kind,p.recipe_id""",(start,end))]
    dates=[(begin+dt.timedelta(days=i)).isoformat() for i in range((finish-begin).days+1)]
    atypical={d for d in dates if any(p["start_day"]<=d<=p["end_day"] for p in periods)}
    raw_by_day=Counter(r["day"] for r in rows)
    excluded=Counter()
    titles={}
    recipe_days=defaultdict(list)
    daily=defaultdict(set)
    category_counts=Counter()
    period_excluded=0
    for row in rows:
        key=(row["kind"],row["id"])
        titles[key]=row["title"]
        rule=rules.get(key)
        # Coffee grinding is a narrowly scoped default; explicit rule overrides it.
        category=rule["category"] if rule else "technical" if suggested_technical(row["title"]) else "unclassified"
        skip=(bool(rule["excluded"]) or category=="technical") if rule else category=="technical"
        if skip:
            excluded[key]+=1
            continue
        if row["day"] in atypical:
            period_excluded+=1
            continue
        recipe_days[key].append(row["day"])
        daily[row["day"]].add(key)
        category_counts[category]+=1
    def ref(key):
        return {"kind":key[0],"id":key[1],"title":titles[key]}
    ranked=[]
    for key,days in recipe_days.items():
        last=days[-1]
        elapsed=(finish-dt.date.fromisoformat(last)).days
        score=sum(age_weight((finish-dt.date.fromisoformat(d)).days) for d in days)
        ranked.append({**ref(key),"count":len(days),"first":days[0],"last":last,"days_since_last":elapsed,"recency_weighted_count":round(score,2)})
    ranked.sort(key=lambda x:(-x["count"],-x["recency_weighted_count"],x["kind"],x["id"]))
    forgotten=sorted((r for r in ranked if r["count"]>=2 and r["days_since_last"]>=forgotten_days),key=lambda r:(-r["count"],-r["days_since_last"],r["kind"],r["id"]))[:limit]
    pairs=Counter()
    pair_skipped_days=0
    for keys in daily.values():
        if len(keys)>50:
            pair_skipped_days+=1
            continue
        pairs.update(combinations(sorted(keys),2))
    associations=[]
    for (a,b),n in pairs.most_common():
        if n<min_pair:break
        associations.append({"a":ref(a),"b":ref(b),"same_day_count":n,"share_of_a":round(n/len(recipe_days[a]),3),"share_of_b":round(n/len(recipe_days[b]),3)})
        if len(associations)>=limit:break
    buckets={}
    def bucket(key):
        return buckets.setdefault(key,{"days":0,"known":0,"unknown":0,"atypical":0,"active":0,"entries":0,"recipes":set()})
    heat=[]
    for day in dates:
        d=dt.date.fromisoformat(day)
        keys=daily.get(day,set())
        state="atypical" if day in atypical else "unknown" if day not in known else "active" if keys else "empty"
        heat.append({"date":day,"state":state,"count":len(keys),"raw_count":raw_by_day[day]})
        for key in ("year:"+day[:4],"month:"+day[:7],"season:"+day[5:7],"weekday:"+str(d.isoweekday())):
            b=bucket(key)
            b["days"]+=1
            if state=="atypical":b["atypical"]+=1;continue
            if state=="unknown":b["unknown"]+=1;continue
            b["known"]+=1
            b["active"]+=bool(keys)
            b["entries"]+=len(keys)
            b["recipes"].update(keys)
    groups={k:{**{x:y for x,y in b.items() if x!="recipes"},"distinct_recipes":len(b["recipes"]),"entries_per_known_day":round(b["entries"]/b["known"],3) if b["known"] else None} for k,b in sorted(buckets.items())}
    return {"status":"ok","start":start,"end":end,"semantics":"calendar_snapshots_not_consumption; associations_are_same_day_not_verified_meals",
            "raw":{"entries":len(rows),"distinct":len({(r["kind"],r["id"]) for r in rows}),"known_days":len(known),"unknown_days":len(dates)-len(known)},
            "filtered":{"entries":sum(len(v) for v in recipe_days.values()),"distinct":len(recipe_days),"active_days":len(daily),"excluded_entries":sum(excluded.values()),"atypical_days":len(atypical),"excluded_period_entries":period_excluded},
            "excluded":[{**ref(k),"count":n} for k,n in excluded.most_common()],
            "categories":dict(category_counts),"ranked":ranked[:limit],"forgotten":forgotten,"associations":associations,"pair_skipped_days":pair_skipped_days,
            "groups":groups,"heatmap":heat,"periods":periods,"policy_version":1,"weights":[1,.8,.6,.4,.2]}
