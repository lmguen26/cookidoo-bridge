import tempfile
import unittest
from pathlib import Path
import family_memory as mem
import database_browser as db

class BrowserTests(unittest.TestCase):
    def test_filters_pagination_and_security(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=mem.initialize(Path(tmp)/"family.sqlite3")
            with mem.write(path) as c:
                for i in range(1,31):
                    mem.upsert_recipe(c,{"kind":"official","id":f"r{i}","title":f"Poulet {i:02}"})
                c.execute("CREATE TABLE bridge_account(secret TEXT)")
                c.execute("INSERT INTO bridge_account VALUES('secret')")
            self.assertEqual(db.overview(path)[0]["count"],30)
            self.assertNotIn("bridge_account",[t["name"] for t in db.overview(path)])
            self.assertEqual(db.browse(path,"recipe",q="poulet",limit=25,page=2)["total"],30)
            self.assertEqual(len(db.browse(path,"recipe",limit=25,page=2)["rows"]),5)
            self.assertEqual(db.browse(path,"recipe",column="id",value="r1")["total"],1)
            self.assertEqual(db.browse(path,"recipe",sort="title",direction="desc")["rows"][0]["title"],"Poulet 30")
            self.assertEqual(db.browse(path,"recipe",q="' OR 1=1 --")["total"],0)
            for table in ("bridge_account","recipe; DROP TABLE recipe"):
                with self.assertRaises(ValueError):db.browse(path,table)
            with self.assertRaises(ValueError):db.browse(path,"recipe",sort="invalid")
            self.assertEqual(db.overview(path)[0]["count"],30)
