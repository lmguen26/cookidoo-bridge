import datetime as dt
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock

from cookidough_probe import CookidoughProbe, normalize_week


class ProbeTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.anchor = dt.date(2026, 12, 6)
        self.row = {"id": self.anchor.isoformat(), "title": "Sunday",
                    "recipes": [], "custom_recipe_ids": ["custom_1"]}

    async def test_week_read_only(self):
        session = SimpleNamespace(get_calendar_week=AsyncMock(return_value=[self.row]),
                                  add_recipes_to_calendar=AsyncMock())
        result = await CookidoughProbe(session).read_week(self.anchor)
        self.assertEqual(len(result), 7)
        self.assertIn(("created", "custom_1"), result[self.anchor])
        session.add_recipes_to_calendar.assert_not_called()

    def test_missing_custom_is_not_empty(self):
        row = dict(self.row)
        del row["custom_recipe_ids"]
        with self.assertRaises(ValueError):
            normalize_week([row], self.anchor)

    def test_conflicting_fields(self):
        with self.assertRaises(ValueError):
            normalize_week([{**self.row, "customer_recipe_ids": []}], self.anchor)

    def test_duplicate_day(self):
        with self.assertRaises(ValueError):
            normalize_week([self.row, self.row], self.anchor)

    async def test_created_identity(self):
        session = SimpleNamespace(get_custom_recipe_details=AsyncMock(
            return_value=SimpleNamespace(id="other")))
        with self.assertRaises(ValueError):
            await CookidoughProbe(session).read_created("custom_1")
