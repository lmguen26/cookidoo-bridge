import datetime as dt
from pathlib import Path
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor

import family_calendar as cal
import family_cooklang as cook
import family_catalog as catalog
import family_memory as mem
import family_needs as needs
import family_planner as planner
import family_release as release
import family_supply as supply
import family_sync as sync

TODAY=dt.date.today().isoformat()
TOMORROW=(dt.date.today()+dt.timedelta(days=1)).isoformat()
OFFICIAL={"kind":"official","id":"r101","title":"Soupe de test"}
OTHER={"kind":"official","id":"r102","title":"Salade de test"}
DOCUMENT="""---
title: Repas synthétique
servings: 4
---
Mélanger @carotte{1-2%kg} dans #casserole{}.
Patienter ~repos{10%minutes} et ajouter @sel{}.
"""


class Remote:
    def __init__(self):
        self.items=[]
        self.calls=0
        self.interrupt=False

    def run(self,action,args):
        assert action=="calendar_compare"
        return {"days":[{"date":args["dates"][0],"known":True,"entries":[dict(ref) for ref in self.items]}]}

    def confirm_addition(self,day,recipe,allow_existing=False):
        self.calls+=1
        self.items.append({k:recipe[k] for k in ("kind","id","title")})
        if self.interrupt:
            raise RuntimeError("synthetic interruption")
        return {"status":"verified"}


class FamilyV080Tests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = mem.initialize(Path(temp.name)/"family.sqlite3")

    def edit(self,day,*refs):
        state=cal.read(self.path,day,day)["days"][0]
        return cal.edit(self.path,day,state["etag"],None,None,False,preparations=list(refs))

    def test_verified_backup_precedes_migration_and_legacy_remains(self):
        self.edit(TODAY,OFFICIAL,OTHER)
        original = cal.read(self.path,TODAY,TODAY)
        backup = release.prepare(self.path)
        self.assertIsNotNone(backup)
        self.assertTrue(mem.verify(backup))
        self.assertEqual(cal.read(backup,TODAY,TODAY),original)
        self.assertEqual(cal.read(self.path,TODAY,TODAY),original)
        self.assertIsNone(release.prepare(self.path))
        with mem.connection(self.path,True) as c:
            self.assertEqual({r[0] for r in c.execute("SELECT version FROM bridge_migration")},set(range(1,13)))
            self.assertTrue(all(r["strict"] for r in c.execute("PRAGMA table_list") if r["name"].startswith("bridge_")))

    def test_batch_two_recipes_preserves_existing_and_is_idempotent(self):
        state=self.edit(TODAY,OFFICIAL,OTHER)
        remote=Remote()
        existing={"kind":"official","id":"r999","title":"Existant"}
        remote.items.append(existing)
        log=[]
        result=sync.publish_day(self.path,remote,TODAY,state["etag"],"admin",log.append)
        self.assertEqual([i["status"] for i in result["items"]],["verified","verified"])
        self.assertEqual(remote.items,[existing,OFFICIAL,OTHER])
        self.assertEqual(remote.calls,2)
        again=sync.publish_day(self.path,remote,TODAY,state["etag"],"admin")
        self.assertEqual([i["status"] for i in again["items"]],["already_present","already_present"])
        self.assertEqual(remote.calls,2)
        self.assertEqual(len(log),6)

    def test_sync_explicit_duplicate_and_concurrent_confirmation(self):
        self.edit(TODAY,OFFICIAL)
        remote = Remote()
        first = sync.preview(self.path,remote,TODAY,"synthetic-admin")
        self.assertEqual(first["status"],"pending")
        self.assertEqual(remote.calls,0)
        with self.assertRaises(ValueError):
            sync.confirm(self.path,remote,first["id"],"another-user")
        with ThreadPoolExecutor(max_workers=2) as pool:
            results=list(pool.map(lambda _:sync.confirm(self.path,remote,first["id"],"synthetic-admin"),(1,2)))
        self.assertIn("verified",[r["status"] for r in results])
        self.assertEqual(remote.calls,1)
        self.assertEqual(sync.preview(self.path,remote,TODAY,"synthetic-admin")["status"],"already_present")

    def test_uncertain_journal_reconciles_after_restart_without_resending(self):
        self.edit(TODAY,OFFICIAL)
        remote=Remote()
        remote.interrupt=True
        preview=sync.preview(self.path,remote,TODAY,"first")
        result=sync.confirm(self.path,remote,preview["id"],"first")
        self.assertEqual(result["status"],"uncertain")
        self.assertEqual(sync.journal(self.path,TODAY,TODAY)[0]["status"],"uncertain")
        self.assertEqual(sync.confirm(self.path,remote,preview["id"],"first")["status"],"uncertain")
        self.assertEqual(sync.reconcile(self.path,remote,preview["id"],"new-session")["status"],"verified")
        self.assertEqual(remote.calls,1)
        self.assertEqual(cal.read(self.path,TODAY,TODAY)["days"][0]["observed"]["recipes"],[OFFICIAL])

    def test_failed_read_is_journaled_without_a_write(self):
        self.edit(TODAY,OFFICIAL)
        class Offline(Remote):
            def run(self,action,args):
                raise TimeoutError("synthetic")
        remote=Offline()
        result=sync.preview(self.path,remote,TODAY,"first")
        self.assertEqual(result["status"],"failed")
        self.assertEqual(sync.journal(self.path,TODAY,TODAY)[0]["status"],"failed")
        self.assertEqual(sync.confirm(self.path,remote,result["id"],"first")["status"],"failed")
        self.assertEqual(remote.calls,0)

    def test_sync_composite_and_stale_preview_do_not_write(self):
        remote=Remote()
        self.edit(TODAY,OFFICIAL,OTHER)
        self.assertEqual(sync.preview(self.path,remote,TODAY,"first")["status"],"conflict")
        self.edit(TODAY,OFFICIAL)
        preview=sync.preview(self.path,remote,TODAY,"first")
        self.edit(TODAY,OTHER)
        self.assertEqual(sync.confirm(self.path,remote,preview["id"],"first")["status"],"conflict")
        self.assertEqual(remote.calls,0)

    def test_consolidation_alias_intervals_unknown_and_stock_shared(self):
        import json
        self.edit(TODAY,dict(OFFICIAL,portions=4),OTHER)
        self.edit(TOMORROW,OTHER)
        identifier=needs.save_ingredient(self.path,{"name":"Carotte","aliases":["carottes"],
            "unit":"g","category":"Légumes","store":"Maxi"})
        with mem.write(self.path) as c:
            catalog.migrate(c,2,catalog.DETAIL_SCHEMA)
            payloads=[
                {"servings":2,"ingredients":[{"name":"Carottes","quantity":0.1,"quantity_max":0.2,"unit":"kg"},
                    {"name":"Carotte","quantity":None,"unit":"g"},{"name":"Carotte","quantity":50,"unit":"ml"}]},
                {"servings":4,"ingredients":[{"name":"Carotte","quantity":200,"unit":"g"}]}]
            for recipe,payload in zip((OFFICIAL,OTHER),payloads):
                c.execute("INSERT INTO bridge_recipe_detail VALUES(?,?,?,?,?,NULL)",
                          (recipe["kind"],recipe["id"],json.dumps(payload),mem.utc(),mem.utc()))
        supply.save_stock(self.path,{"ingredient_id":identifier,"mode":"frozen","quantity":0.5,"unit":"kg"})
        result=supply.supply(self.path,TODAY,3)
        grams=next(r for r in result["shopping"] if r["unit"]=="g")
        volume=next(r for r in result["shopping"] if r["unit"]=="ml")
        self.assertEqual((grams["known_min"],grams["known_max"],grams["unknown"]),(600,800,1))
        self.assertEqual((grams["available"],grams["net_min"],grams["net_max"],grams["status"]),(500,100,None,"partial"))
        self.assertIsNone(volume["available"])
        product=supply.save_item(self.path,{"start":TODAY,"days":3,"name":"Produit synthétique","purchased":True})
        with self.assertRaises(cal.Conflict):
            supply.save_item(self.path,{"start":TODAY,"days":3,"key":product["key"],"name":"Conflit"})
        self.assertTrue(any(r.get("purchased") for r in supply.supply(self.path,TODAY,3)["shopping"]))
        self.assertEqual(supply.inventory(self.path)["stock"][0]["quantity"],500)

    def test_stock_lot_cannot_satisfy_two_dimensions(self):
        item={"ingredient_id":"poulet","mode":"frozen","review_due":False,"unit":"g","quantity":500,
              "pieces":2,"piece_weight_g":250}
        demands=[{"ingredient_id":"poulet","unit":unit,"known_min":1} for unit in ("g","unité")]
        self.assertEqual(supply.allocation([item],demands,{"poulet":{"unit":"g"}}),{("poulet","g"):500})
        self.assertEqual(supply.allocation([item],demands[1:],{}),{("poulet","unité"):2})

    def test_official_cookcli_versioning_approval_export_and_planning(self):
        document={"filename":"Repas.cook","content":DOCUMENT,"source":"photo"}
        created,=cook.ingest(self.path,[document])
        identifier=created["id"]
        duplicate,=cook.ingest(self.path,[document])
        self.assertTrue(duplicate["duplicate"])
        self.assertEqual(cal.candidates(self.path),[])
        display=cook.view(self.path,identifier,1)
        self.assertEqual(display["content"],DOCUMENT)
        self.assertEqual(display["parsed"]["timers"][0]["name"],"repos")
        cook.approval(self.path,{"id":identifier,"version":1,"revision":1,"reviewed":True,"category":"main"})
        ref,=cal.candidates(self.path)
        self.edit(TODAY,dict(ref,portions=2))
        report=needs.needs(self.path,TODAY,3)
        carrot, salt=report["ingredients"]
        self.assertEqual((carrot["known_min"],carrot["known_max"]),(500,1000))
        self.assertIsNone(salt["known_min"])
        self.assertEqual(planner.generate(self.path,TODAY)["scenarios"]["discovery"][0]["main"]["id"],identifier)
        second,=cook.ingest(self.path,[dict(document,id=identifier,revision=2,content=DOCUMENT+"Servir chaud.\n")])
        self.assertEqual(second["version"],2)
        self.assertEqual(cook.rebuild(self.path),2)
        remote=Remote()
        self.assertEqual(sync.preview(self.path,remote,TODAY,"test")["status"],"local_only")
        self.assertEqual(remote.calls,0)
        self.assertTrue(mem.verify(self.path))

    def test_explicit_cooklang_subrecipe_batches_consolidate(self):
        docs=cook.ingest(self.path,[
            {"filename":"Sauce.cook","content":"Mélanger @oignon{100%g}."},
            {"filename":"Soupe.cook","content":"Incorporer @./Sauce{2%lots}."}])
        for doc in docs:
            cook.approval(self.path,{"id":doc["id"],"version":1,"revision":1,"reviewed":True})
        self.edit(TODAY,next(ref for ref in cal.candidates(self.path) if ref["id"]==docs[1]["id"]))
        result=needs.needs(self.path,TODAY,3)
        self.assertEqual(result["missing_recipes"],[])
        self.assertEqual(result["ingredients"][0]["known_min"],200)
        self.assertEqual(result["ingredients"][0]["sources"][0]["subrecipe_path"],["Sauce.cook"])
