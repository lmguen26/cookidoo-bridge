import json
import threading
import tempfile
from pathlib import Path
import unittest
from http.server import ThreadingHTTPServer
from urllib.request import Request,urlopen
from urllib.error import HTTPError
import family_memory as m
import analytics_dashboard as d
class DashboardTests(unittest.TestCase):
    def test_loopback_auth_and_private_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"family.sqlite3";m.initialize(path)
            server=ThreadingHTTPServer(("127.0.0.1",0),d.handler(path,port=0,token="test-token"))
            port=server.server_address[1]
            server.RequestHandlerClass=d.handler(path,port=port,token="test-token")
            thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
            url=f"http://127.0.0.1:{port}"
            try:
                with urlopen(url+"/") as r:self.assertIn(b"Intelligence culinaire",r.read())
                with self.assertRaises(HTTPError) as e:urlopen(url+"/analytics")
                self.assertEqual(e.exception.code,403)
                with urlopen(Request(url+"/analytics",headers={"X-Local-Token":"test-token"})) as r:self.assertEqual(json.load(r)["status"],"empty")
                with self.assertRaises(HTTPError) as e:urlopen(Request(url+"/period",data=b'{}',headers={"X-Local-Token":"test-token","Origin":"https://evil.example"}))
                self.assertEqual(e.exception.code,403)
            finally:server.shutdown();server.server_close();thread.join()
