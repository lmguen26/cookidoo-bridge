"""Individual password accounts and revocable HTTPS sessions for the private dashboard."""
import datetime as dt
import hashlib
import re
import secrets

import family_memory as mem
from family_catalog import migrate

SCHEMA = (
    """CREATE TABLE bridge_account(
        name TEXT PRIMARY KEY, salt BLOB NOT NULL, verifier BLOB NOT NULL,
        role TEXT NOT NULL CHECK(role IN ('admin','planner'))) STRICT""",
    """CREATE TABLE bridge_session(
        digest TEXT PRIMARY KEY, username TEXT NOT NULL REFERENCES bridge_account(name) ON DELETE CASCADE,
        expires_at TEXT NOT NULL) STRICT""",
    """CREATE TABLE bridge_login_window(
        id INTEGER PRIMARY KEY CHECK(id=1), expires_at TEXT NOT NULL,
        attempts INTEGER NOT NULL) STRICT""",
)
USERNAME = re.compile(r"[a-z0-9][a-z0-9_-]{0,39}")
TOKEN = re.compile(r"[A-Za-z0-9_-]{43}")
DUMMY_SALT = secrets.token_bytes(16)


def derive(password, salt):
    return hashlib.scrypt(password.encode(), salt=salt, n=2**15, r=8, p=1, maxmem=64 * 1024**2)


def user_value(username):
    if not isinstance(username, str) or not USERNAME.fullmatch(username):
        raise ValueError("Identifiant invalide")
    return username


def set_account(path, username, password, role, *, allow_reset=True):
    username = user_value(username)
    if role not in ("admin", "planner") or not isinstance(password, str) or not 12 <= len(password) <= 256:
        raise ValueError("Mot de passe de 12 à 256 caractères requis")
    salt = secrets.token_bytes(16)
    verifier = derive(password, salt)
    with mem.write(path) as c:
        migrate(c, 4, SCHEMA)
        if not allow_reset and c.execute("SELECT 1 FROM bridge_account WHERE name=?",(username,)).fetchone():
            raise ValueError("Ce compte existe déjà. Autorisez explicitement la réinitialisation.")
        c.execute("""INSERT INTO bridge_account VALUES(?,?,?,?) ON CONFLICT(name) DO UPDATE SET
          salt=excluded.salt,verifier=excluded.verifier,role=excluded.role""", (username, salt, verifier, role))
        c.execute("DELETE FROM bridge_session WHERE username=?", (username,))


def revoke_user(path, username, delete=False):
    username = user_value(username)
    with mem.write(path) as c:
        migrate(c, 4, SCHEMA)
        c.execute("DELETE FROM bridge_session WHERE username=?", (username,))
        if delete:
            c.execute("DELETE FROM bridge_account WHERE name=?", (username,))


def login(path, username, password):
    username = user_value(username)
    if not isinstance(password, str) or not 1 <= len(password) <= 256:
        return None
    now = dt.datetime.now(dt.timezone.utc)
    with mem.write(path) as c:
        migrate(c, 4, SCHEMA)
        expiry = (now + dt.timedelta(minutes=1)).isoformat()
        c.execute("""INSERT INTO bridge_login_window VALUES(1,?,0)
            ON CONFLICT(id) DO UPDATE SET expires_at=excluded.expires_at,attempts=0
            WHERE bridge_login_window.expires_at<=?""", (expiry, now.isoformat()))
        if not c.execute("UPDATE bridge_login_window SET attempts=attempts+1 WHERE id=1 AND attempts<12").rowcount:
            return None
        account = c.execute("SELECT salt,verifier FROM bridge_account WHERE name=?", (username,)).fetchone()
    salt, expected = account if account else (DUMMY_SALT, bytes(64))
    if not secrets.compare_digest(derive(password, salt), expected) or account is None:
        return None
    token = secrets.token_urlsafe(32)
    with mem.write(path) as c:
        expires_at = (now + dt.timedelta(hours=12)).isoformat()
        c.execute("DELETE FROM bridge_session WHERE expires_at<=?", (now.isoformat(),))
        saved = c.execute("""INSERT INTO bridge_session(digest,username,expires_at)
            SELECT ?,name,? FROM bridge_account WHERE name=? AND salt=? AND verifier=?""",
                          (digest(token), expires_at, username, salt, expected)).rowcount
    return token if saved else None


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def role(path, token):
    if not isinstance(token, str) or not TOKEN.fullmatch(token):
        return None
    with mem.connection(path, True) as c:
        mem.assert_schema(c)
        if not c.execute("SELECT 1 FROM sqlite_master WHERE name='bridge_session'").fetchone():
            return None
        account = c.execute("""SELECT a.role FROM bridge_session s JOIN bridge_account a ON a.name=s.username
            WHERE s.digest=? AND s.expires_at>?""", (digest(token), mem.utc())).fetchone()
    return account[0] if account else None


def logout(path, token):
    if isinstance(token, str) and TOKEN.fullmatch(token):
        with mem.write(path) as c:
            c.execute("DELETE FROM bridge_session WHERE digest=?", (digest(token),))
