import asyncio
import unittest
from unittest.mock import AsyncMock
from local_cookidoo import pages, recipe_rows

class TestBridge(unittest.IsolatedAsyncioTestCase):
    async def test_pagination(self):
        method=AsyncMock(side_effect=[[{"id":"a"}],[{"id":"b"}],[]])
        rows,complete=await pages(method)
        self.assertEqual(len(rows),2)
        self.assertTrue(complete)
    async def test_repeat(self):
        method=AsyncMock(side_effect=[[{"id":"a"}],[{"id":"a"}]])
        rows,complete=await pages(method)
        self.assertEqual(len(rows),1)
        self.assertFalse(complete)
    def test_recipe_ids(self):
        rows=recipe_rows({"chapters":[{"recipes":[{"id":"r123","name":"Poulet","total_time":1800},{"id":"r123","name":"Poulet"},{"id":"x","name":"Autre"}]}]})
        self.assertEqual(rows,[{"id":"r123","name":"Poulet","minutes":30}])
    def test_nested(self):
        self.assertEqual(recipe_rows({"results":[{"id":"r42","title":"Saumon"}]})[0]["id"],"r42")

    def test_photo_optional_and_allowed(self):
        rows=recipe_rows([{"id":"r1","name":"A","image_url":"https://assets.tmecosys.com/a.jpg"},{"id":"r2","name":"B","image_url":"https://evil.example/a.jpg"}])
        self.assertEqual(rows[0]["image"],"https://assets.tmecosys.com/a.jpg")
        self.assertNotIn("image",rows[1])
