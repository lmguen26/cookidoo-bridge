import datetime as dt
from pathlib import Path
import tempfile
import unittest
import family_memory as m
import family_analytics as a

DAYS=["2025-01-01","2025-01-02","2025-01-03","2025-01-04"]
def r(id,title):return {"kind":"official","id":id,"title":title}
COFFEE=r("r1","Mouture du café")
SOUP=r("r2","Soupe")
RICE=r("r3","Riz")
CAKE=r("r4","Gâteau au café")
class AnalyticsTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.path=Path(self.tmp.name)/"family.sqlite3"
        m.initialize(self.path)
        m.import_calendar(self.path,{"days":[{"date":d,"known":i!=3,"entries":v} for i,(d,v) in enumerate(zip(DAYS,[[COFFEE,SOUP,RICE],[COFFEE,SOUP,RICE,CAKE],[],[]]))]},DAYS)
    def tearDown(self):self.tmp.cleanup()
    def report(self):return a.analyze(self.path,DAYS[0],DAYS[-1])
    def test_narrow_coffee_and_raw(self):
        before=m.summary(self.path)
        x=self.report()
        self.assertEqual(x["raw"]["entries"],7)
        self.assertEqual(x["filtered"]["entries"],5)
        self.assertEqual(x["excluded"][0]["id"],"r1")
        self.assertFalse(a.suggested_technical("Gâteau au café"))
        self.assertEqual(m.summary(self.path),before)
    def test_unknown_empty_distinct(self):
        x=self.report()
        self.assertEqual([d["state"] for d in x["heatmap"]],["active","active","empty","unknown"])
        self.assertEqual(x["raw"]["unknown_days"],1)
    def test_associations(self):
        x=self.report()
        self.assertEqual(x["associations"][0]["same_day_count"],2)
        self.assertEqual({x["associations"][0]["a"]["id"],x["associations"][0]["b"]["id"]},{"r2","r3"})
    def test_explicit_override_and_period(self):
        a.set_policy(self.path,"official","r1","unclassified",False)
        self.assertEqual(self.report()["filtered"]["entries"],7)
        a.set_policy(self.path,"official","r1","technical",False)
        a.add_period(self.path,DAYS[1],DAYS[1],"Voyage")
        x=self.report()
        self.assertEqual(x["filtered"]["entries"],2)
        self.assertEqual(x["filtered"]["excluded_period_entries"],3)
        self.assertEqual(x["heatmap"][1]["state"],"atypical")
        a.remove_period(self.path,x["periods"][0]["id"])
        self.assertEqual(self.report()["filtered"]["entries"],5)
        self.assertTrue(m.verify(self.path))
    def test_weights_and_forgotten(self):
        x=a.analyze(self.path,DAYS[0],"2026-03-01")
        self.assertEqual({r["id"] for r in x["forgotten"]},{"r2","r3"})
        self.assertEqual(x["ranked"][0]["recency_weighted_count"],1.6)
    def test_validation(self):
        with self.assertRaises(ValueError):a.set_policy(self.path,"official","r999","technical",True)
        with self.assertRaises(ValueError):a.analyze(self.path,DAYS[-1],DAYS[0])
        self.assertEqual(a.read_policy(self.path)["coffee_suggestions"][0]["id"],"r1")
