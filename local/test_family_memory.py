import datetime as dt
from pathlib import Path
import sqlite3
from contextlib import closing
import tempfile
import unittest
import family_memory as m

DAY="2025-01-01"
R={"kind":"official","id":"r12","title":"Soupe"}
def payload(entries,known=True):
    return {"days":[{"date":DAY,"known":known,"entries":entries}]}
class MemoryTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.path=Path(self.tmp.name)/"family.sqlite3"
        m.initialize(self.path)
    def tearDown(self):self.tmp.cleanup()
    def test_idempotence_and_unknown(self):
        for _ in range(2):m.import_calendar(self.path,payload([R]),[DAY])
        self.assertEqual(m.summary(self.path)["counts"]["planned"],1)
        m.import_calendar(self.path,payload([],False),[DAY])
        self.assertEqual(m.summary(self.path)["counts"]["planned"],1)
        m.import_calendar(self.path,payload([]),[DAY])
        self.assertEqual(m.summary(self.path)["counts"]["planned"],0)
        self.assertEqual(m.summary(self.path)["counts"]["planned_observation"],1)
    def test_atomic_validation(self):
        m.import_calendar(self.path,payload([R]),[DAY])
        before=m.summary(self.path)
        with self.assertRaises(ValueError):m.import_calendar(self.path,payload([R,R]),[DAY])
        self.assertEqual(m.summary(self.path),before)
        with self.assertRaises(ValueError):m.import_calendar(self.path,payload([]),["2025-01-02"])
    def test_history_and_feedback_separate(self):
        h={"status":"observed","entries":[{**R,"cooked_at":"2025-01-01T12:00:00Z"}]}
        m.import_calendar(self.path,payload([R]),[DAY])
        m.import_history(self.path,h);m.import_history(self.path,h)
        m.record_feedback(self.path,DAY,R,"prepared",5)
        r=m.context(self.path,DAY,DAY)
        self.assertEqual(len(r["planned"]),1)
        self.assertEqual(len(r["cooked_source"]),1)
        self.assertEqual(r["family_feedback"][0]["appreciation"],5)
        with self.assertRaises(ValueError):m.record_feedback(self.path,DAY,R,"not_prepared",5)
        m.record_feedback(self.path,DAY,R,"not_prepared")
        self.assertEqual(m.context(self.path,DAY,DAY)["family_feedback"][0]["outcome"],"not_prepared")
    def test_backup_and_restore_read(self):
        m.import_calendar(self.path,payload([R]),[DAY])
        target=self.path.parent/"backup.sqlite3"
        m.backup(self.path,target)
        self.assertTrue(m.verify(target))
        self.assertEqual(m.context(self.path,DAY,DAY),m.context(target,DAY,DAY))
        with self.assertRaises(FileExistsError):m.backup(self.path,target)
        m.import_calendar(self.path,payload([]),[DAY])
        self.assertEqual(m.summary(target)["counts"]["planned"],1)
    def test_schema_and_readonly(self):
        m.initialize(self.path)
        with m.connection(self.path,True) as c:
            with self.assertRaises(sqlite3.OperationalError):c.execute("DELETE FROM recipe")
        foreign=self.path.parent/"foreign.sqlite3"
        with closing(sqlite3.connect(foreign)) as c:
            with c:c.execute("CREATE TABLE unrelated(x)")
        with self.assertRaises(ValueError):m.initialize(foreign)
    def test_failed_import_rollback(self):
        m.import_calendar(self.path,payload([R]),[DAY])
        before=m.summary(self.path)
        with self.assertRaises(ValueError):m.import_history(self.path,{"status":"observed","entries":[{**R,"cooked_at":"2025-01-01T12:00:00Z"},{"id":"bad","cooked_at":"2025-01-01T12:00:00Z"}]})
        self.assertEqual(m.summary(self.path),before)
