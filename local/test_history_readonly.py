import unittest
from unittest.mock import AsyncMock,MagicMock
from history_readonly import parse_history,parse_rating,parse_note,HistoryReader

class HistoryTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.api=MagicMock()
        self.api.auth_data.access_token="secret"
        self.session=MagicMock()
        self.reader=HistoryReader(self.api,self.session)
    def test_history_distinct_from_calendar(self):
        good={"recipe":{"id":"r12","title":"Test"},"details":{"timestamp":"2025-01-01T12:00:00Z"}}
        result=parse_history({"entries":[good,good,{}]})
        self.assertEqual(result["status"],"partial")
        self.assertEqual(len(result["entries"]),1)
        self.assertEqual(result["invalid_count"],1)
        self.assertFalse(result["complete"])
        with self.assertRaises(ValueError):parse_history({"days":[]})
        self.assertEqual(parse_history({"entries":[]})["status"],"observed")
    def test_rating_and_note(self):
        self.assertEqual(parse_rating({"rating":4}),{"rating":4})
        self.assertEqual(parse_rating({"aggregatedRating":0,"numberOfRatings":0},True),{"average":0,"count":0})
        with self.assertRaises(ValueError):parse_rating({"rating":4.5})
        with self.assertRaises(ValueError):parse_rating({})
        self.assertEqual(parse_note({"text":"test"})["text"],"test")
        self.assertFalse(parse_note([])["present"])
        with self.assertRaises(ValueError):parse_note({})
    async def test_fixed_origin_and_no_redirect(self):
        response=MagicMock(status=404)
        ctx=MagicMock()
        ctx.__aenter__=AsyncMock(return_value=response)
        ctx.__aexit__=AsyncMock(return_value=False)
        self.session.get.return_value=ctx
        result=await self.reader.history()
        self.assertEqual(result["status"],"not_found")
        self.session.get.assert_called_once_with("https://cookidoo.ca/organize/fr-CA/api/cooking-history",headers={"Authorization":"Bearer secret","Accept":"application/json"},allow_redirects=False)
        self.assertNotIn("secret",str(result))
    async def test_note_opt_in_and_id_validation(self):
        self.reader._read=AsyncMock(return_value={"status":"observed"})
        result=await self.reader.interactions("r12")
        self.assertEqual(result["personal_note"]["status"],"not_requested")
        self.assertEqual(self.reader._read.await_count,2)
        await self.reader.interactions("r12",True)
        self.assertEqual(self.reader._read.await_count,5)
        with self.assertRaises(ValueError):await self.reader.interactions("../bad")
    async def test_json_response_and_unknown_shape(self):
        async def chunks():
            yield b'{"entries":[]}'
        response=MagicMock(status=200,content_type="application/json")
        response.content.iter_chunked.return_value=chunks()
        ctx=MagicMock()
        ctx.__aenter__=AsyncMock(return_value=response)
        ctx.__aexit__=AsyncMock(return_value=False)
        self.session.get.return_value=ctx
        result=await self.reader.history()
        self.assertEqual(result["status"],"observed")
        self.assertEqual(result["entries"],[])
        async def wrong():
            yield b'{"days":[]}'
        response.content.iter_chunked.return_value=wrong()
        self.assertEqual((await self.reader.history())["status"],"unknown_shape")
