import datetime as dt
from pathlib import Path
import tempfile
import unittest

import family_calendar as calendar
import family_catalog as catalog
import family_memory as memory
import family_needs as needs
import family_planner as planner
import family_supper as supper


class SupperTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path=memory.initialize(Path(temp.name)/"family.sqlite3")
        today=dt.date.today()
        self.start=(today+dt.timedelta(days=6-today.weekday())).isoformat()
        self.refs=[{"kind":"official","id":f"r{i}","title":title} for i,title in enumerate(
            ("Soupe repas","Poulet rôti","Riz","Sauce citron","Pâtes"),1)]
        with memory.write(self.path) as c:
            for ref in self.refs:
                memory.upsert_recipe(c,ref)
        for ref, category, complete in zip(self.refs,("main","main","side","sauce","main"),
                                           (True,False,False,False,True)):
            planner.save_traits(self.path,ref["kind"],ref["id"],
                                {"category":category,"complete_meal":complete})
        dates=[(today-dt.timedelta(days=i)).isoformat() for i in (5,3)]
        memory.import_calendar(self.path,{"days":[{"date":day,"known":True,"entries":self.refs[:4]}
                                                 for day in dates]},dates)

    def test_three_strategies_two_distinct_suppers_without_writing(self):
        result=supper.week(self.path,self.start)
        proposals=[]
        for days in result["strategies"].values():
            self.assertEqual(len(days),7)
            for day in days:
                a,b=day["options"]
                self.assertNotEqual(a["components"][0],b["components"][0])
                self.assertNotIn(a["components"][0]["id"],("r3","r4"))
                proposals.extend((a,b))
        mains={x["components"][0]["id"]:x["components"] for x in proposals}
        self.assertEqual([x["id"] for x in mains["r1"]],["r1"])
        self.assertEqual([x["id"] for x in mains["r2"]],["r2","r3","r4"])
        self.assertTrue(all(not row["components"] for row in result["days"]))
        self.assertEqual(needs.needs(self.path,self.start,7)["missing_recipes"],[])
        self.assertEqual(supper.week(self.path,self.start),result)
        self.assertNotEqual(supper.week(self.path,self.start,1)["strategies"],result["strategies"])

    def test_regeneration_changes_unordered_options(self):
        for i in range(20,40):
            with memory.write(self.path) as c:
                memory.upsert_recipe(c,{"kind":"official","id":f"r{i}","title":f"Plat {i}"})
            planner.save_traits(self.path,"official",f"r{i}",{"category":"main","complete_meal":True,"cuisine":"italien"})
        def sets(rotation):
            result=supper.week(self.path,self.start,rotation,theme="italien")
            return [frozenset(o["components"][0]["id"] for o in d["options"])
                    for d in result["strategies"]["balance"]]
        self.assertTrue(all(a != b for a,b in zip(sets(0),sets(1))))
        self.assertTrue(all(a != b for a,b in zip(sets(1),sets(2))))

    def test_themes_and_diversity(self):
        for i in range(10,34):
            recipe={"kind":"official","id":f"r{i}","title":f"Plat de test {i}"}
            with memory.write(self.path) as c:memory.upsert_recipe(c,recipe)
            planner.save_traits(self.path,"official",recipe["id"],{"category":"main","complete_meal":True,"cuisine":("italien","mexicain","thai")[i%3]})
        themed=supper.week(self.path,self.start,theme="mexicain")
        self.assertEqual(themed["theme_main_count"],8)
        self.assertEqual(supper.week(self.path,self.start,theme="libanais")["theme_main_count"],0)
        for days in themed["strategies"].values():
            self.assertTrue(all(len(day["options"])==2 for day in days))
            self.assertTrue(all(x["cuisine"]=="mexicain" for day in days for x in day["options"]))
        mixed=supper.week(self.path,self.start,theme="varie")
        for days in mixed["strategies"].values():
            options=[x for day in days for x in day["options"]]
            self.assertEqual(len({x["components"][0]["id"] for x in options}),14)
            self.assertGreaterEqual(len({x["cuisine"] for x in options}),3)
        self.assertNotEqual(mixed["strategies"],supper.week(self.path,self.start,1,theme="varie")["strategies"])
        self.assertTrue(all(not day["options"] for day in supper.week(self.path,self.start,theme="libanais")["strategies"]["balance"]))
        with self.assertRaises(ValueError):supper.week(self.path,self.start,theme="invalid")

    def test_lock_move_confirmation_and_supply_use_selected_only(self):
        result=supper.week(self.path,self.start)
        first,second=result["days"][:2]
        picked=result["strategies"]["balance"][0]["options"][1]["components"]
        saved=calendar.edit(self.path,first["day"],first["etag"],None,None,True,preparations=picked)
        again=supper.week(self.path,self.start,4)
        self.assertEqual(again["days"][0],saved)
        self.assertTrue(all(days[0]["options"]==[] for days in again["strategies"].values()))
        with self.assertRaises(calendar.Conflict):
            calendar.move(self.path,first["day"],saved["etag"],second["day"],second["etag"])
        saved=calendar.edit(self.path,first["day"],saved["etag"],None,None,False,preparations=saved["components"])
        with self.assertRaises(calendar.Conflict):
            calendar.move(self.path,first["day"],saved["etag"],second["day"],"stale")
        self.assertEqual(calendar.read(self.path,first["day"],first["day"])["days"][0],saved)
        calendar.move(self.path,first["day"],saved["etag"],second["day"],second["etag"])
        current=supper.week(self.path,self.start)
        self.assertEqual([x["id"] for x in current["days"][1]["components"]],[x["id"] for x in picked])
        self.assertEqual({x["day"] for x in needs.needs(self.path,self.start,7)["missing_recipes"]},{second["day"]})
        with self.assertRaises(calendar.Conflict):
            supper.confirm(self.path,self.start,[row["etag"] for row in result["days"]])
        supper.confirm(self.path,self.start,[row["etag"] for row in current["days"]])
        self.assertTrue(supper.week(self.path,self.start)["confirmed"])

    def test_curated_complement_combines_cookidoo_with_cooklang(self):
        from family_cooklang import approval, ingest
        local,=ingest(self.path,[{"filename":"Légumes.cook","content":"Rôtir @carotte{300%g}."}])
        approval(self.path,{"id":local["id"],"version":1,"revision":1,"reviewed":True,"category":"side"})
        planner.save_traits(self.path,"official","r2",{"category":"main","complete_meal":False,
                                                      "complements":[{"kind":"unknown","id":local["id"]}]})
        options=[item for days in supper.week(self.path,self.start)["strategies"].values()
                 for day in days for item in day["options"] if item["components"][0]["id"]=="r2"]
        self.assertTrue(options)
        self.assertEqual(options[0]["components"][1]["id"],local["id"])

    def test_cache_and_links_cover_original_and_created_recipes(self):
        catalog.remember_browsed(self.path,"collections",{"items":[{"recipes":[
            {"id":"r1","name":"Soupe repas","image":"https://assets.tmecosys.com/soup.jpg"}]}]})
        card=supper.recipe_card(self.path,"official","r1")
        self.assertEqual(card["image"],"https://assets.tmecosys.com/soup.jpg")
        self.assertEqual(card["url"],"https://cookidoo.ca/recipes/recipe/fr-CA/r1")
        self.assertEqual(card["assignments"],2)
        self.assertTrue(card["can_refresh"])
        catalog.remember_browsed(self.path,"details",{"recipe":{"kind":"official","id":"r1","title":"Soupe repas",
                                                               "source":"cookidoo","image":None},"data":{}})
        self.assertEqual(supper.recipe_card(self.path,"official","r1")["image"],card["image"])
        with memory.write(self.path) as c:
            memory.upsert_recipe(c,{"kind":"created","id":"custom_1","title":"Recette personnelle"})
        class Remote:
            connected=True
            calls=0
            def run(self,action,args):
                self.calls+=1
                return {"recipe":{"kind":"created","id":"custom_1","title":"Recette personnelle",
                                  "source":"cookidoo","ingredients":[{"name":"Carotte","quantity":42}]},
                        "data":{"active_time":600,"total_time":1200,"tools":["four"]}}
        remote=Remote()
        remote_card=supper.refresh_card(self.path,remote,"created","custom_1")
        self.assertEqual(remote_card["url"],"https://cookidoo.ca/created-recipes/fr-CA/custom_1")
        self.assertEqual((remote_card["active_minutes"],remote_card["minutes"]),(10,20))
        remote.connected=False
        self.assertEqual(supper.refresh_card(self.path,remote,"created","custom_1"),remote_card)
        self.assertEqual(remote.calls,1)
