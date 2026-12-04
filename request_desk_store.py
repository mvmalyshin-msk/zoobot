"""Storage for the isolated beta intake."""
import hashlib
import json
import secrets
import sqlite3
from contextlib import closing
from pathlib import Path


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


class BetaStore:
    def __init__(self, path):
        self.path = Path(path)
        self.path.touch(mode=0o600, exist_ok=True)
        with closing(sqlite3.connect(self.path)) as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS profiles (
                    token TEXT PRIMARY KEY, name TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS requests (
                    id INTEGER PRIMARY KEY, token TEXT NOT NULL REFERENCES profiles(token),
                    nonce TEXT NOT NULL, service TEXT NOT NULL, pet TEXT NOT NULL,
                    area TEXT NOT NULL, schedule TEXT NOT NULL, care TEXT NOT NULL,
                    UNIQUE(token, nonce)
                );
                CREATE TABLE IF NOT EXISTS workspaces (
                    request_id INTEGER PRIMARY KEY REFERENCES requests(id),
                    revision INTEGER NOT NULL,
                    payload TEXT NOT NULL
                );
            """)

    def invitation(self):
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute("INSERT OR IGNORE INTO settings VALUES ('invite', ?)", (secrets.token_urlsafe(16),))
            return conn.execute("SELECT value FROM settings WHERE key='invite'").fetchone()[0]

    def register(self, name):
        token = secrets.token_urlsafe(32)
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute("INSERT INTO profiles VALUES (?,?)", (digest(token), name))
        return token

    def add_request(self, token, fields):
        with closing(sqlite3.connect(self.path)) as conn, conn:
            key = digest(token)
            if not conn.execute("SELECT 1 FROM profiles WHERE token=?", (key,)).fetchone():
                raise PermissionError
            conn.execute("""
                INSERT INTO requests(token,nonce,service,pet,area,schedule,care) VALUES (?,?,?,?,?,?,?)
                ON CONFLICT(token,nonce) DO NOTHING
            """, (key, *fields))
            return conn.execute("SELECT id FROM requests WHERE token=? AND nonce=?", (key, fields[0])).fetchone()[0]

    def import_request(self, source, record_id, record):
        limits = (80, 120, 120, 100, 160, 1200)
        name, *fields = [(str(value or "").strip() or "Уточнить")[:limit]
                         for value, limit in zip(record, limits)]
        nonce = f"{source}:{record_id}"
        key = digest("source:" + nonce)
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute("INSERT OR IGNORE INTO profiles VALUES (?,?)", (key, name))
            conn.execute("""
                INSERT INTO requests(token,nonce,service,pet,area,schedule,care) VALUES (?,?,?,?,?,?,?)
                ON CONFLICT(token,nonce) DO NOTHING
            """, (key, nonce, *fields))
            return conn.execute("SELECT id FROM requests WHERE token=? AND nonce=?", (key, nonce)).fetchone()[0]

    def list_requests(self):
        with closing(sqlite3.connect(self.path)) as conn:
            conn.row_factory = sqlite3.Row
            records = [dict(row) for row in conn.execute("""
                SELECT requests.id, requests.nonce, name, service, pet, area, schedule, care,
                       workspaces.revision, workspaces.payload
                FROM requests JOIN profiles USING(token)
                LEFT JOIN workspaces ON workspaces.request_id = requests.id
                ORDER BY requests.id DESC LIMIT 100
            """)]
        for row in records:
            origin = row.pop("nonce").split(":", 1)[0]
            row["source"] = {"site": "Сайт", "crm": "зооCRM"}.get(origin, "Бета")
            payload = row.pop("payload")
            row["workspace"] = json.loads(payload) if payload else None
        return records

    def save_workspace(self, request_id, revision, payload):
        encoded = json.dumps(payload, ensure_ascii=False)
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            if not conn.execute("SELECT 1 FROM requests WHERE id=?", (request_id,)).fetchone():
                raise KeyError(request_id)
            current = conn.execute("SELECT revision FROM workspaces WHERE request_id=?", (request_id,)).fetchone()
            version = current[0] if current else 0
            if version != revision:
                return None
            conn.execute("""
                INSERT INTO workspaces VALUES (?,?,?)
                ON CONFLICT(request_id) DO UPDATE SET revision=excluded.revision, payload=excluded.payload
            """, (request_id, version + 1, encoded))
        return version + 1
