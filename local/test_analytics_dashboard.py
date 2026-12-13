import datetime as dt
import ipaddress
import json
import ssl
import threading
import tempfile
from pathlib import Path
import unittest
from http.server import ThreadingHTTPServer
from urllib.request import Request,urlopen
from urllib.error import HTTPError
import family_memory as m
import analytics_dashboard as d
import family_access as access
import unified_bridge as unified
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID
from http.client import HTTPSConnection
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


    def test_https_auth_role_origin_and_revocation(self):
        self.qualify_https(False)

    def test_unified_https_two_accounts_and_stale_calendar_edit(self):
        self.qualify_https(True)

    def qualify_https(self, integrated):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            db = m.initialize(root / "family.sqlite3")
            access.set_account(db, "planner", "synthetic-unique-pass", "planner")
            key = ec.generate_private_key(ec.SECP256R1())
            subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "127.0.0.1")])
            now = dt.datetime.now(dt.timezone.utc)
            certificate = (x509.CertificateBuilder().subject_name(subject).issuer_name(subject)
                           .public_key(key.public_key()).serial_number(x509.random_serial_number())
                           .not_valid_before(now - dt.timedelta(minutes=1)).not_valid_after(now + dt.timedelta(hours=1))
                           .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]), False)
                           .sign(key, hashes.SHA256()))
            cert_file, key_file = root / "local.cert", root / "local.key"
            cert_file.write_bytes(certificate.public_bytes(serialization.Encoding.PEM))
            key_file.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                                   serialization.NoEncryption()))
            tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            tls.load_cert_chain(cert_file, key_file)
            client_tls = ssl.create_default_context(cafile=str(cert_file))
            factory = None
            if integrated:
                access.set_account(db,"admin","synthetic-admin-pass","admin")
                connection = unified.LocalConnection()
                factory = lambda port: unified.handler(db,connection,port,"synthetic-token","127.0.0.1")
            with d.dashboard_server(db, "127.0.0.1", 0, "127.0.0.1", tls, factory) as server:
                worker = threading.Thread(target=server.serve_forever)
                worker.start()
                port = server.server_port
                origin = f"https://127.0.0.1:{port}"
                client = HTTPSConnection("127.0.0.1", port, context=client_tls, timeout=5)

                def request(method, route, data=None, headers=None):
                    values = dict(headers or {})
                    if data is not None:
                        values["Content-Type"] = "application/json"
                    client.request(method, route, None if data is None else json.dumps(data), values)
                    response = client.getresponse()
                    return response.status, response.headers, response.read()

                try:
                    self.assertEqual(request("GET", "/analytics")[0], 401)
                    payload = {"username": "planner", "password": "synthetic-unique-pass"}
                    self.assertEqual(request("POST", "/login", payload)[0], 403)
                    status, headers, _ = request("POST", "/login", payload, {"Origin": origin})
                    self.assertEqual(status, 200)
                    cookie = headers["Set-Cookie"]
                    for option in ("Secure", "HttpOnly", "SameSite=Strict"):
                        self.assertIn(option, cookie)
                    auth = {"Cookie": cookie.split(";", 1)[0], "Origin": origin}
                    self.assertEqual(request("GET", "/analytics", headers=auth)[0], 200)
                    self.assertEqual(request("POST", "/profile", {}, auth)[0], 403)
                    self.assertEqual(request("POST", "/meal-lock", {"day": "2025-01-01"}, auth)[0], 200)
                    if integrated:
                        status,second,_=request("POST","/login",
                            {"username":"admin","password":"synthetic-admin-pass"},{"Origin":origin})
                        self.assertEqual(status,200)
                        admin={"Cookie":second["Set-Cookie"].split(";",1)[0],"Origin":origin}
                        self.assertEqual(request("POST","/ingredients",{"name":"Pomme"},auth)[0],403)
                        self.assertEqual(request("GET","/account-list",headers=auth)[0],403)
                        self.assertEqual(request("POST","/account-revoke",{"username":"admin"},auth)[0],403)
                        self.assertEqual(request("GET","/account-list",headers=admin)[0],200)
                        self.assertEqual(request("POST","/ingredients",{"name":"Pomme"},admin)[0],200)
                        self.assertEqual(request("POST","/sync-confirm",{"id":"x"},admin)[0],403)
                        day=dt.date.today().isoformat()
                        route=f"/calendar-local?start={day}&end={day}"
                        _,_,initial=request("GET",route,headers=auth)
                        change={"day":day,"etag":json.loads(initial)["days"][0]["etag"],"components":[
                            {"kind":"official","id":"r12","title":"Dîner synthétique"}],"locked":False}
                        self.assertEqual(request("POST","/calendar-edit",change,auth)[0],200)
                        self.assertEqual(request("POST","/calendar-edit",change,admin)[0],409)
                    access.revoke_user(db, "planner")
                    self.assertEqual(request("GET", "/analytics", headers=auth)[0], 401)
                finally:
                    client.close()
                    server.shutdown()
                    worker.join()
