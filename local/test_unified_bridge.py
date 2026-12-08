import datetime as dt
import json
from pathlib import Path
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from urllib.request import Request,urlopen
from urllib.error import HTTPError
from unittest.mock import Mock
import family_memory as mem
import family_planner as planner
import unified_bridge as unified

class UnifiedTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.path=mem.initialize(Path(tmp.name)/"family.sqlite3")
        with mem.write(self.path) as c:mem.upsert_recipe(c,{"kind":"official","id":"r1","title":"Soupe synthétique"})
        self.start=dt.date.today().isoformat()
        output=planner.generate(self.path,self.start,7)
        planner.select_scenario(self.path,self.start,7,"continuity",output["revisions"]["continuity"])
        self.bridge=Mock()
        self.connection=unified.LocalConnection(self.bridge)
        self.server=ThreadingHTTPServer(("127.0.0.1",0),unified.handler(self.path,self.connection,0,"test"))
        port=self.server.server_port
        self.server.RequestHandlerClass=unified.handler(self.path,self.connection,port,"test")
        self.url=f"http://127.0.0.1:{port}"
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True);self.thread.start()
        self.addCleanup(self.cleanup_server)
    def cleanup_server(self):
        self.server.shutdown();self.server.server_close();self.thread.join()
    def fetch(self,path,data=None,auth=True,origin=None):
        headers={"X-Local-Token":"test"} if auth else {}
        if origin:headers["Origin"]=origin
        if data is not None:headers["Content-Type"]="application/json"
        with urlopen(Request(self.url+path,data=None if data is None else json.dumps(data).encode(),headers=headers)) as r:return r.read()
    def test_navigation_and_selected_read_only(self):
        self.assertIn(b"Ma semaine",self.fetch("/"))
        page=self.fetch("/explorer?historique=1")
        self.assertIn(b"Importer le plan SQLite",page)
        self.assertIn(b"async function importSelected",page)
        rows=json.loads(self.fetch("/selected-refs?start="+self.start+"&end="+self.start))
        self.assertEqual(rows[0]["main_id"],"r1")
        self.bridge.run.assert_not_called()
        self.assertEqual(mem.summary(self.path)["counts"]["planned"],0)
    def test_offline_and_route_guard(self):
        self.connection.connected=False
        self.assertFalse(json.loads(self.fetch("/connection"))["connected"])
        self.assertIn("scenarios",json.loads(self.fetch("/scenarios?start="+self.start)))
        for route,body,auth,origin,code in [
            ("/api/search",{"q":"soupe"},True,None,409),
            ("/api/calendar_confirm",{},False,None,403),
            ("/api/calendar_confirm",{},True,"https://evil.example",403),
            ("/selected-refs?start="+self.start+"&end="+self.start,None,False,None,403)]:
            with self.assertRaises(HTTPError) as e:self.fetch(route,body,auth,origin)
            self.assertEqual(e.exception.code,code)
        self.bridge.run.assert_not_called()
    def test_one_bridge_and_allowlist(self):
        self.connection.run=Mock(return_value={"recipes":[]})
        self.fetch("/api/search",{"q":"soupe"})
        self.connection.run.assert_called_once_with("search",{"q":"soupe"})
        with self.assertRaises(HTTPError):self.fetch("/api/delete",{})
        self.assertEqual(self.connection.run.call_count,1)
