import asyncio
import datetime as dt
import unittest
from unittest.mock import AsyncMock
from local_cookidoo import pages, recipe_rows, ingredient_amount, recipe_details, parse_amount, created_details, media, Bridge, calendar_snapshot, sunday_of, calendar_window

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

    def test_amount(self):
        self.assertEqual(ingredient_amount("250 g"), (250.0,"g"))
        self.assertEqual(ingredient_amount("1,5 kg"), (1.5,"kg"))
        for value in ["2 - 3 g","1 g à 2 g","1/2 l","au goût","0 g","500 g de poulet"]:
            self.assertEqual(ingredient_amount(value),(None,None))
    def test_detail(self):
        data={"name":"Test","serving_size":4,"ingredients":[{"id":"i1","name":"Épinards","description":"250 g","preparation":"lavés"},{"name":"Sel","description":"au goût"},{"description":"invalid"}]}
        r=recipe_details(data,"r123")
        self.assertIsNone(r["servings"])
        self.assertEqual(r["yield_value"],4)
        self.assertEqual(r["ingredients"][0]["normalized_name"],"epinards")
        self.assertEqual(r["ingredients"][0]["quantity"],250)
        self.assertEqual(r["ingredients"][1]["quantity_status"],"unresolved")
        self.assertEqual(r["unrecognized_ingredient_count"],1)
    def test_no_inferred_quantities(self):
        r=recipe_details({"name":"Test","ingredients":None},"r1")
        self.assertIsNone(r["servings"])
        self.assertEqual(r["ingredient_status"],"unavailable")

    def test_observed_quantity_formats(self):
        for raw, expected in [("6",(6,None,"unité")),("2 tsp",(2,None,"tsp")),("1 c. à café",(1,None,"tsp")),("0.25 de c. à café",(.25,None,"tsp")),("1 pincée",(1,None,"pinch")),("1 branche",(1,None,"sprig")),("2 - 3",(2,3,"unité")),("60 - 100 g",(60,100,"g"))]:
            self.assertEqual(parse_amount(raw),expected)
        for raw in ["3 - 2 g","0 g","au goût","1/2 l","500 g de poulet"]:
            self.assertEqual(parse_amount(raw),(None,None,None))
    def test_unknown_yield(self):
        r=recipe_details({"serving_size":350,"ingredients":[]},"r1")
        self.assertIsNone(r["servings"])
        self.assertEqual(r["yield_value"],350)
        self.assertIsNone(r["yield_unit"])

    def test_created_free_text(self):
        r=created_details({"id":"LOCAL_TEST_1","name":"Exemple","ingredients":["20 g farine","2 c. à thé sel","2 cm gingembre","3 œufs"]},"LOCAL_TEST_1")
        self.assertEqual(r["kind"],"created")
        self.assertEqual(r["ingredients"][0]["quantity"],20)
        self.assertEqual(r["ingredients"][1]["unit"],"tsp")
        self.assertIsNone(r["ingredients"][2]["quantity"])
        self.assertEqual(r["ingredients"][3]["quantity"],3)
        self.assertEqual(r["ingredients"][3]["original_description"],"3 œufs")
        self.assertIsNone(r["servings"])

    def test_media(self):
        self.assertEqual(media({"thumbnail":"https://assets.tmecosys.com/a.jpg"})["image"],"https://assets.tmecosys.com/a.jpg")
        self.assertIsNone(media({"thumbnail":"https://tmecosys.com.evil.example/a.jpg"})["image"])
    def test_culinary_extensions(self):
        self.assertEqual(parse_amount("2 sprigs"),(2,None,"sprig"))
        self.assertEqual(parse_amount("1 litre"),(1,None,"l"))

    async def test_detail_cache_and_search_independence(self):
        bridge=Bridge.__new__(Bridge)
        bridge.lock=asyncio.Lock()
        bridge.initial={}
        bridge.detail_cache={}
        bridge.api=AsyncMock()
        bridge.api.get_recipe_details.return_value={"name":"Test","thumbnail":"https://assets.tmecosys.com/example","ingredients":[]}
        bridge.api.search_recipes.return_value={"results":[{"id":"r2","name":"Deuxième"}]}
        first=await bridge.query("details",{"id":"r1"})
        await bridge.query("details",{"id":"r1"})
        bridge.api.get_recipe_details.assert_awaited_once()
        self.assertEqual(first["recipe"]["image"],"https://assets.tmecosys.com/example")
        result=await bridge.query("search",{"q":"deuxieme"})
        self.assertEqual(result["recipes"][0]["id"],"r2")

    def calendar_bridge(self, rows):
        b=Bridge.__new__(Bridge)
        b.lock=asyncio.Lock()
        b.initial={"created":[{"id":"LOCAL_TEST","name":"Création test"}]}
        b.detail_cache={"r1":{"recipe":{"title":"Test officiel"}}}
        b.calendar_pending=None
        b.calendar_uncertain=set()
        b.api=AsyncMock()
        b.api.get_recipes_in_calendar_week.side_effect=rows
        return b
    def day_rows(self, recipes=None, custom=None):
        return [{"id":dt.date.today().isoformat(),"title":"Test","recipes":recipes or [],"customer_recipe_ids":custom or []}]
    async def test_calendar_official_confirm_and_replay(self):
        empty=self.day_rows()
        added=self.day_rows([{"id":"r1","name":"Test officiel","is_custom":False}])
        b=self.calendar_bridge([empty,empty,added])
        p=await b.query("calendar_preview",{"date":dt.date.today().isoformat(),"id":"r1","kind":"official"})
        b.api.add_recipes_to_calendar.assert_not_awaited()
        r=await b.query("calendar_confirm",{"confirmation":p["confirmation"]})
        self.assertEqual(r["status"],"verified")
        b.api.add_recipes_to_calendar.assert_awaited_once_with(dt.date.today(),["r1"])
        with self.assertRaises(ValueError):
            await b.query("calendar_confirm",{"confirmation":p["confirmation"]})
    async def test_calendar_custom_confirm(self):
        empty=self.day_rows()
        b=self.calendar_bridge([empty,empty,self.day_rows(custom=["LOCAL_TEST"])])
        p=await b.query("calendar_preview",{"date":dt.date.today().isoformat(),"id":"LOCAL_TEST","kind":"created"})
        r=await b.query("calendar_confirm",{"confirmation":p["confirmation"]})
        self.assertEqual(r["status"],"verified")
        b.api.add_custom_recipes_to_calendar.assert_awaited_once_with(dt.date.today(),["LOCAL_TEST"])
    async def test_calendar_occupied_and_changed(self):
        empty=self.day_rows()
        occupied=self.day_rows([{"id":"r2","name":"Autre"}])
        b=self.calendar_bridge([occupied,empty,occupied])
        args={"date":dt.date.today().isoformat(),"id":"r1","kind":"official"}
        self.assertEqual((await b.query("calendar_preview",args))["status"],"occupied")
        p=await b.query("calendar_preview",args)
        self.assertEqual((await b.query("calendar_confirm",{"confirmation":p["confirmation"]}))["status"],"changed")
        b.api.add_recipes_to_calendar.assert_not_awaited()
    async def test_calendar_ambiguous_write_no_retry(self):
        empty=self.day_rows()
        b=self.calendar_bridge([empty,empty,empty,empty])
        b.api.add_recipes_to_calendar.side_effect=TimeoutError()
        args={"date":dt.date.today().isoformat(),"id":"r1","kind":"official"}
        p=await b.query("calendar_preview",args)
        self.assertEqual((await b.query("calendar_confirm",{"confirmation":p["confirmation"]}))["status"],"uncertain")
        self.assertEqual((await b.query("calendar_preview",args))["status"],"uncertain")
        b.api.add_recipes_to_calendar.assert_awaited_once()
    async def test_calendar_duplicate_and_bad_shape(self):
        b=self.calendar_bridge([self.day_rows(custom=["LOCAL_TEST"]),[{"id":"invalid","recipes":[],"customer_recipe_ids":[]} ]])
        args={"date":dt.date.today().isoformat(),"id":"LOCAL_TEST","kind":"created"}
        self.assertEqual((await b.query("calendar_preview",args))["status"],"already_present")
        blocked=await b.query("calendar_preview",args)
        self.assertEqual(blocked["status"],"blocked")
        self.assertIn("Date de calendrier invalide",blocked["reason"])
        b.api.add_custom_recipes_to_calendar.assert_not_awaited()
    def test_german_units(self):
        self.assertEqual(parse_amount("1 TL"),(1,None,"tsp"))
        self.assertEqual(parse_amount("2 EL"),(2,None,"tbsp"))

    def test_nutrition_preserves_source_basis(self):
        groups=[{"unit":"portion","quantity":1,"nutrients":[{"name":"energy","value":500,"unit":"kcal"}]}]
        r=recipe_details({"name":"Test","ingredients":[],"nutrition_groups":groups},"r1")
        self.assertEqual(r["nutrition"],{"source":"cookidoo","groups":groups})
        self.assertIsNone(recipe_details({"ingredients":[]},"r1")["nutrition"])
    def test_sunday_anchor(self):
        self.assertEqual(sunday_of(dt.date(2026,12,8)),dt.date(2026,12,6))
        self.assertEqual(sunday_of(dt.date(2026,12,6)),dt.date(2026,12,6))
    async def test_week_cross_boundary(self):
        sunday=dt.date(2026,12,6)
        def make(day,recipes=None):
            return {"id":day.isoformat(),"recipes":recipes or [],"customer_recipe_ids":[]}
        a=[make(sunday,[{"id":"r1","name":"Test"}])]
        b=[make(sunday+dt.timedelta(days=i)) for i in range(1,7)]
        bridge=self.calendar_bridge([a+b])
        result=await bridge.calendar_week(sunday+dt.timedelta(days=2))
        self.assertTrue(result["complete"])
        self.assertEqual(len(result["days"]),7)
        self.assertEqual(result["days"][0]["entries"][0]["id"],"r1")
        self.assertEqual(result["end"],"2026-12-12")
    async def test_week_unknown_not_empty(self):
        bridge=self.calendar_bridge([TimeoutError()])
        result=await bridge.calendar_week(dt.date(2026,12,8))
        self.assertFalse(result["complete"])
        self.assertTrue(all(not x["known"] for x in result["days"]))

    async def test_calendar_read_error_explained(self):
        b=self.calendar_bridge([TimeoutError()])
        r=await b.query("calendar_preview",{"date":dt.date.today().isoformat(),"id":"r1","kind":"official"})
        self.assertEqual(r["status"],"blocked")
        self.assertEqual(r["reason"],"TimeoutError")
        b.api.add_recipes_to_calendar.assert_not_awaited()
    async def test_calendar_confirm_read_error_no_mutation(self):
        b=self.calendar_bridge([self.day_rows(),TimeoutError()])
        p=await b.query("calendar_preview",{"date":dt.date.today().isoformat(),"id":"r1","kind":"official"})
        r=await b.query("calendar_confirm",{"confirmation":p["confirmation"]})
        self.assertEqual(r["status"],"blocked")
        b.api.add_recipes_to_calendar.assert_not_awaited()

    async def test_omitted_day_can_be_added(self):
        b=self.calendar_bridge([[],[],self.day_rows([{"id":"r1","name":"Test"}])])
        p=await b.query("calendar_preview",{"date":dt.date.today().isoformat(),"id":"r1","kind":"official"})
        self.assertEqual(p["status"],"ready")
        b.api.add_recipes_to_calendar.assert_not_awaited()
        r=await b.query("calendar_confirm",{"confirmation":p["confirmation"]})
        self.assertEqual(r["status"],"verified")
        b.api.add_recipes_to_calendar.assert_awaited_once_with(dt.date.today(),["r1"])
    async def test_empty_week_is_known(self):
        b=self.calendar_bridge([[]])
        day=dt.date(2026,12,8)
        result=await b.calendar_week(day)
        self.assertTrue(result["complete"])
        self.assertEqual(len(result["days"]),7)
        self.assertTrue(all(d["known"] and not d["entries"] for d in result["days"]))
        b.api.get_recipes_in_calendar_week.assert_awaited_once_with(dt.date(2026,12,6))
    def test_window_rejects_invalid_duplicate_outside(self):
        anchor=dt.date(2026,12,6)
        row={"id":"2026-12-06","recipes":[],"customer_recipe_ids":[]}
        for data in [None,{},[row,row],[{**row,"id":"2026-12-05"}],[{"id":"2026-12-06"}]]:
            with self.assertRaises(ValueError):
                calendar_window(data,anchor)
    def test_sparse_window_preserves_existing(self):
        anchor=dt.date(2026,12,6)
        rows=calendar_window([{"id":"2026-12-09","recipes":[{"id":"r1","name":"Test"}],"customer_recipe_ids":["LOCAL_TEST"]}],anchor)
        self.assertEqual(len(rows),7)
        self.assertEqual(rows[anchor],{})
        self.assertIn(("official","r1"),rows[anchor+dt.timedelta(days=3)])
        self.assertIn(("created","LOCAL_TEST"),rows[anchor+dt.timedelta(days=3)])

    async def test_resync_does_not_duplicate(self):
        added=self.day_rows([{"id":"r1","name":"Test officiel"}])
        b=self.calendar_bridge([[],[],added,added])
        args={"date":dt.date.today().isoformat(),"id":"r1","kind":"official"}
        p=await b.query("calendar_preview",args)
        self.assertEqual((await b.query("calendar_confirm",{"confirmation":p["confirmation"]}))["status"],"verified")
        p=await b.query("calendar_preview",args)
        self.assertEqual(p["status"],"already_present")
        self.assertIsNone(p["confirmation"])
        b.api.add_recipes_to_calendar.assert_awaited_once()
    async def test_compare_multiple_weeks_read_only(self):
        today=dt.date.today()
        later=today+dt.timedelta(days=8)
        b=self.calendar_bridge([self.day_rows([{"id":"r1","name":"Test"}]),[]])
        response=await b.query("calendar_compare",{"dates":[today.isoformat(),later.isoformat(),today.isoformat()]})
        self.assertEqual(len(response["days"]),2)
        self.assertEqual(response["days"][0]["entries"][0]["id"],"r1")
        self.assertTrue(response["days"][1]["known"])
        self.assertEqual(response["days"][1]["entries"],[])
        self.assertEqual(b.api.get_recipes_in_calendar_week.await_count,2)
        b.api.add_recipes_to_calendar.assert_not_awaited()
        b.api.add_custom_recipes_to_calendar.assert_not_awaited()
    async def test_compare_rejects_invalid_dates(self):
        b=self.calendar_bridge([])
        for dates in [[],["invalid"],[None],[ (dt.date.today()+dt.timedelta(days=91)).isoformat()]]:
            with self.assertRaises(ValueError):
                await b.query("calendar_compare",{"dates":dates})
        b.api.get_recipes_in_calendar_week.assert_not_awaited()
