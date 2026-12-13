import datetime as dt
from pathlib import Path
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
import family_memory as mem
import family_calendar as cal
import family_planner as planner

def r(i):return {"kind":"official","id":"r"+str(i),"title":"Recette "+str(i)}
class CalendarTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.path=mem.initialize(Path(tmp.name)/"family.sqlite3")
        self.day=dt.date.today().isoformat()
        with mem.write(self.path) as c:
            for i in range(1,5):mem.upsert_recipe(c,r(i))
    def state(self):return cal.read(self.path,self.day,self.day)["days"][0]
    def edit(self,main,side=None,locked=False,source="manual"):
        return cal.edit(self.path,self.day,self.state()["etag"],main,side,locked,source)
    def test_composite_and_stale(self):
        before=self.state()
        x=self.edit(r(1),r(2))
        self.assertEqual(x["side"],r(2))
        with self.assertRaises(cal.Conflict):cal.edit(self.path,self.day,before["etag"],r(3),None,False)
        self.assertEqual(self.state(),x)
        self.assertEqual(mem.summary(self.path)["counts"]["planned"],0)
    def test_lock_preserves_composite_and_unlock(self):
        self.edit(r(1),r(2),True)
        with self.assertRaises(cal.Conflict):self.edit(r(3))
        data=planner.generate(self.path,self.day,7)
        planner.select_scenario(self.path,self.day,7,"balance",data["revisions"]["balance"])
        self.assertEqual(self.state()["side"],r(2))
        self.edit(r(1),r(2),False)
        self.assertIsNone(self.state()["locked"])
        self.edit(r(3))
        self.assertEqual(self.state()["main"],r(3))
    def test_existing_scenario_visible_and_import_guard(self):
        data=planner.generate(self.path,self.day,7)
        planner.select_scenario(self.path,self.day,7,"balance",data["revisions"]["balance"])
        self.assertEqual(self.state()["source"],"scenario")
        with self.assertRaises(cal.Conflict):self.edit(r(2),source="legacy_import")
    def test_import_idempotence_and_backup(self):
        self.edit(r(1),source="legacy_import")
        with self.assertRaises(cal.Conflict):self.edit(r(1),source="legacy_import")
        target=mem.backup(self.path,self.path.with_name("copy.sqlite3"))
        self.assertEqual(cal.read(target,self.day,self.day),cal.read(self.path,self.day,self.day))
        self.assertTrue(mem.verify(target))
    def test_concurrent_edits(self):
        etag=self.state()["etag"]
        def update(i):
            try:cal.edit(self.path,self.day,etag,r(i),None,False);return "ok"
            except cal.Conflict:return "conflict"
        with ThreadPoolExecutor(max_workers=2) as pool:result=list(pool.map(update,[1,2]))
        self.assertCountEqual(result,["ok","conflict"])
    def test_invalid_composition_and_past(self):
        with self.assertRaises(ValueError):self.edit(None,r(1))
        with self.assertRaises(ValueError):self.edit(r(1),r(1))
        with self.assertRaises(ValueError):cal.edit(self.path,"2020-01-01","",r(1),None,False)

    def test_many_components_survive_scenario_and_restore(self):
        initial = self.state()
        prepared = [dict(r(i), portions=i) for i in range(1,5)]
        saved = cal.edit(self.path,self.day,initial["etag"],None,None,False,preparations=prepared)
        self.assertEqual(saved["components"],prepared)
        data=planner.generate(self.path,self.day,7)
        planner.select_scenario(self.path,self.day,7,"balance",data["revisions"]["balance"])
        self.assertEqual(self.state()["components"],prepared)
        copy=mem.backup(self.path,self.path.with_name("multi.sqlite3"))
        self.assertEqual(cal.read(copy,self.day,self.day),cal.read(self.path,self.day,self.day))

    def test_observations_do_not_replace_local_selection(self):
        saved = self.edit(r(1))
        mem.import_calendar(self.path, {"days":[{"date":self.day,"known":True,"entries":[r(2)]}]}, [self.day])
        state = self.state()
        self.assertEqual(state["main"],r(1))
        self.assertEqual(state["observed"]["recipes"],[r(2)])
        self.assertEqual(state["etag"],saved["etag"])
