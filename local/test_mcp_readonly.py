import datetime as dt
import unittest
from unittest.mock import AsyncMock
from mcp_readonly import Reader,build_server,capability_report

class ReadTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.api=AsyncMock()
        self.reader=Reader(self.api)
    async def test_search_bounded(self):
        self.api.search_recipes.return_value=[{"id":"r12","name":"Soupe","total_time":1200}]
        result=await self.reader.search("soupe",5)
        self.assertEqual(result["recipes"][0]["id"],"r12")
        self.api.search_recipes.assert_awaited_once_with("soupe",page_size=5)
        with self.assertRaises(ValueError): await self.reader.search("soupe",21)
    async def test_collections_complete_and_repeat(self):
        self.api.get_custom_collections.side_effect=[[{"id":"a","name":"Test","recipes":[{"id":"r12","name":"Soupe"}]}],[]]
        r=await self.reader.collections(max_pages=2)
        self.assertTrue(r["complete"])
        self.assertEqual(r["items"][0]["recipes"][0]["id"],"r12")
        self.api.get_custom_collections.side_effect=[[{"id":"a"}],[{"id":"a"}]]
        self.assertFalse((await self.reader.collections(max_pages=2))["complete"])
    async def test_details_preserve_nutrition(self):
        self.api.get_recipe_details.return_value={"name":"Soupe","nutrition_groups":[{"basis":"100 g","energy":123}],"total_time":600,"serving_size":4,"ingredients":[]}
        r=await self.reader.details("r12")
        self.assertEqual(r["nutrition"]["groups"][0]["basis"],"100 g")
        self.assertIsNone(r["servings"])
        self.assertEqual(r["timing_source"]["total_time"],600)
        with self.assertRaises(ValueError): await self.reader.details("../bad")
    async def test_past_calendar_not_consumption_and_unknown(self):
        self.api.get_recipes_in_calendar_week.side_effect=[[],RuntimeError("private token")]
        start=(dt.date.today()-dt.timedelta(days=7)).isoformat()
        r=await self.reader.calendar(start,8)
        self.assertEqual(len(r["days"]),8)
        self.assertTrue(r["days"][0]["known"])
        self.assertFalse(r["days"][-1]["known"])
        self.assertNotIn("private token",str(r))
        self.assertEqual(r["semantics"],"planned_calendar_only_not_cooked_history")
        self.assertFalse(r["complete"])
    async def test_tool_allowlist(self):
        server=build_server(self.reader)
        tools=await server.list_tools()
        self.assertEqual({t.name for t in tools},{"capabilities","search_recipes","list_collections","list_created_recipes","get_recipe_details","get_planned_calendar","get_cooking_history","get_recipe_interactions","get_family_memory_summary","get_family_memory_context","get_family_analytics","discover_cookidoo","generate_family_scenarios","get_local_calendar","get_local_inventory","get_local_ingredient_needs","get_local_recipe_versions","get_local_cooklang_recipe"})
        self.assertTrue(all(t.annotations.readOnlyHint for t in tools))
        self.assertEqual(capability_report()["cooked_history"],"experimental_live_probe_required")
