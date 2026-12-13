import unittest
from types import SimpleNamespace as Row
from unittest.mock import AsyncMock
import cookidough_live as adapter

class AdapterTests(unittest.IsolatedAsyncioTestCase):
    async def test_discovery(self):
        item=Row(id="r123",name="Soupe",image=None)
        session=Row(get_recipe_recommendations=AsyncMock(return_value=[item,item]),
                    search_recipes=AsyncMock(return_value=[item]),
                    suggest_recipes_from_ingredients=AsyncMock(return_value=[Row(recipe=item)]))
        for args in ({},{"source":"search","query":"soupe"},{"source":"ingredients","ingredients":["carotte"]}):
            result=await adapter.discover(session,args)
            self.assertEqual(result["provider"],"cookidough")
            self.assertEqual([x["id"] for x in result["recipes"]],["r123"])
        session.search_recipes.assert_awaited_once_with("soupe",limit=20)
        session.suggest_recipes_from_ingredients.assert_awaited_once_with(["carotte"],max_results=20)
    async def test_history_separate(self):
        session=Row(get_cooking_history=AsyncMock(return_value=[Row(cooked_at="2026-12-01",recipe=Row(id="r1",name="Soupe"))]))
        result=await adapter.history(session)
        self.assertEqual(result["entries"][0]["cooked_at"],"2026-12-01")
    async def test_invalid_input(self):
        with self.assertRaises(ValueError):
            await adapter.discover(Row(),{"source":"ingredients","ingredients":["a"]})
