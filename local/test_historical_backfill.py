import asyncio
import datetime as dt
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock,patch
import historical_backfill as h
import family_memory as m

END=dt.date(2025,12,31)
def raw(anchor):
    return [{"id":anchor.isoformat(),"recipes":[{"id":"r12","name":"Soupe"}],"customer_recipe_ids":[]}]

class BackfillTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.path=Path(self.tmp.name)/"family.sqlite3"
        m.initialize(self.path)
    def tearDown(self):self.tmp.cleanup()
    async def test_730_range_and_existing_days(self):
        manifest,data=h.prepare(self.path,730,END)
        self.assertEqual((END-dt.date.fromisoformat(data["start"])).days,729)
        self.assertTrue(m.verify(self.path.parent/"backups"/data["backup"]))
        start=END-dt.timedelta(days=6)
        dates=h.dates_between(start,END)
        m.import_calendar(self.path,{"days":[{"date":d,"known":True,"entries":[]} for d in dates]},dates)
        api=AsyncMock()
        api.get_recipes_in_calendar_week.side_effect=raw
        result=await h.backfill(self.path,api,manifest,data,max_calls=1)
        api.get_recipes_in_calendar_week.assert_awaited_once_with(END-dt.timedelta(days=13))
        self.assertEqual(result["known_days"],14)
    async def test_resume_after_failure(self):
        manifest,data=h.prepare(self.path,14,END)
        api=AsyncMock()
        api.get_recipes_in_calendar_week.side_effect=[raw(END-dt.timedelta(days=6)),RuntimeError("secret")]
        with patch("historical_backfill.asyncio.sleep",new_callable=AsyncMock):
            result=await h.backfill(self.path,api,manifest,data)
        self.assertEqual(result["known_days"],7)
        self.assertEqual(result["stop_reason"],"read_failed")
        self.assertNotIn("secret",manifest.read_text())
        manifest,resumed=h.prepare(self.path,14,END)
        self.assertEqual(resumed["backup"],data["backup"])
        api.get_recipes_in_calendar_week.reset_mock()
        api.get_recipes_in_calendar_week.side_effect=None
        api.get_recipes_in_calendar_week.return_value=raw(END-dt.timedelta(days=13))
        result=await h.backfill(self.path,api,manifest,resumed)
        self.assertTrue(result["complete"])
        self.assertEqual(result["planned_entries"],2)
        api.get_recipes_in_calendar_week.assert_awaited_once()
    async def test_empty_unverified_not_known(self):
        manifest,data=h.prepare(self.path,7,END)
        api=AsyncMock()
        api.get_recipes_in_calendar_week.return_value=[]
        r=await h.backfill(self.path,api,manifest,data)
        self.assertEqual(r["empty_unverified_windows"],1)
        self.assertEqual(r["unknown_days"],7)
        self.assertFalse(r["complete"])
        r=await h.backfill(self.path,api,manifest,data)
        self.assertEqual(r["calls_this_run"],0)
        h.reset(self.path)
        self.assertFalse(manifest.exists())
    async def test_interruption_commit_and_resume(self):
        manifest,data=h.prepare(self.path,14,END)
        api=AsyncMock()
        api.get_recipes_in_calendar_week.side_effect=[raw(END-dt.timedelta(days=6)),asyncio.CancelledError()]
        with patch("historical_backfill.asyncio.sleep",new_callable=AsyncMock):
            with self.assertRaises(asyncio.CancelledError):await h.backfill(self.path,api,manifest,data)
        self.assertEqual(m.summary(self.path)["counts"]["calendar_day"],7)
        _,saved=h.prepare(self.path,14,END)
        self.assertEqual(len(saved["windows"]),1)
    async def test_malformed_no_erase(self):
        manifest,data=h.prepare(self.path,7,END)
        api=AsyncMock()
        api.get_recipes_in_calendar_week.return_value=[{"id":"1900-01-01"}]
        r=await h.backfill(self.path,api,manifest,data)
        self.assertEqual(r["stop_reason"],"read_failed")
        self.assertEqual(m.summary(self.path)["counts"]["calendar_day"],0)
    def test_session_period_fixed(self):
        h.prepare(self.path,730,END)
        with self.assertRaises(ValueError):h.prepare(self.path,365,END)
        with self.assertRaises(ValueError):h.prepare(self.path,730,END-dt.timedelta(days=1))
