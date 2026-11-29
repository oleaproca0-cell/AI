"""PostgreSQL in production. SQLite is reserved for explicit demo/tests."""
from contextlib import contextmanager
from datetime import datetime, timezone
import sqlite3
import uuid


class Conflict(Exception):
    pass


class Store:
    def __init__(self, dsn=None, sqlite_path=None):
        if not dsn and not sqlite_path:
            raise ValueError("AT_DB_DSN is missing. Add the existing database DSN to the root .env.")
        self.dsn, self.sqlite_path = dsn, sqlite_path
        self.sessions = "chat_sessions" if sqlite_path else "allied_ui.chat_sessions"
        self.messages = "chat_messages" if sqlite_path else "allied_ui.chat_messages"

    @contextmanager
    def transaction(self):
        if self.sqlite_path:
            conn = sqlite3.connect(self.sqlite_path, timeout=10)
            conn.execute("PRAGMA foreign_keys = ON")
        else:
            import psycopg2
            conn = psycopg2.connect(self.dsn, connect_timeout=5)
        try:
            with conn:
                yield conn.cursor()
        finally:
            conn.close()

    def execute(self, cur, sql, params=()):
        cur.execute(sql if self.sqlite_path else sql.replace("?", "%s"), params)
        return cur

    def init(self):
        with self.transaction() as cur:
            if not self.sqlite_path:
                cur.execute("CREATE SCHEMA IF NOT EXISTS allied_ui")
            cur.execute(f"""CREATE TABLE IF NOT EXISTS {self.sessions} (
                id TEXT PRIMARY KEY, owner TEXT NOT NULL, title TEXT NOT NULL,
                created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
                revision INTEGER NOT NULL DEFAULT 0)""")
            cur.execute(f"""CREATE TABLE IF NOT EXISTS {self.messages} (
                id TEXT PRIMARY KEY, session_id TEXT NOT NULL REFERENCES {self.sessions}(id)
                ON DELETE CASCADE, position INTEGER NOT NULL,
                role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
                content TEXT NOT NULL, created_at TEXT NOT NULL,
                UNIQUE(session_id, position))""")
            cur.execute(f"CREATE INDEX IF NOT EXISTS chat_sessions_owner_idx ON {self.sessions}(owner, updated_at)")

    @staticmethod
    def now():
        return datetime.now(timezone.utc).isoformat()

    @staticmethod
    def session(row):
        return dict(zip(("id", "title", "created_at", "updated_at", "revision"), row))

    def create(self, owner):
        sid, now = str(uuid.uuid4()), self.now()
        with self.transaction() as cur:
            self.execute(cur, f"INSERT INTO {self.sessions} VALUES (?, ?, ?, ?, ?, 0)",
                         (sid, owner, "New conversation", now, now))
        return self.get(owner, sid)

    def list(self, owner):
        with self.transaction() as cur:
            rows = self.execute(cur, f"SELECT id,title,created_at,updated_at,revision FROM {self.sessions} WHERE owner=? ORDER BY updated_at DESC", (owner,)).fetchall()
        return [self.session(r) for r in rows]

    def get(self, owner, sid):
        with self.transaction() as cur:
            row = self.execute(cur, f"SELECT id,title,created_at,updated_at,revision FROM {self.sessions} WHERE owner=? AND id=?", (owner, sid)).fetchone()
            if not row:
                raise KeyError(sid)
            result = self.session(row)
            rows = self.execute(cur, f"SELECT id,role,content,created_at FROM {self.messages} WHERE session_id=? ORDER BY position", (sid,)).fetchall()
        result["messages"] = [dict(zip(("id", "role", "content", "created_at"), r)) for r in rows]
        return result

    def rename(self, owner, sid, title):
        with self.transaction() as cur:
            self.execute(cur, f"UPDATE {self.sessions} SET title=? WHERE owner=? AND id=?", (title, owner, sid))
            if not cur.rowcount:
                raise KeyError(sid)
        return self.get(owner, sid)

    def delete(self, owner, sid):
        with self.transaction() as cur:
            self.execute(cur, f"DELETE FROM {self.sessions} WHERE owner=? AND id=?", (owner, sid))
            if not cur.rowcount:
                raise KeyError(sid)

    def clear(self, owner, sid):
        with self.transaction() as cur:
            self.execute(cur, f"UPDATE {self.sessions} SET revision=revision+1,updated_at=? WHERE owner=? AND id=?", (self.now(), owner, sid))
            if not cur.rowcount:
                raise KeyError(sid)
            self.execute(cur, f"DELETE FROM {self.messages} WHERE session_id=?", (sid,))
        return self.get(owner, sid)

    def save_turn(self, owner, snapshot, question, answer, retry=False):
        sid, now = snapshot["id"], self.now()
        with self.transaction() as cur:
            self.execute(cur, f"UPDATE {self.sessions} SET revision=revision+1,updated_at=? WHERE owner=? AND id=? AND revision=?",
                         (now, owner, sid, snapshot["revision"]))
            if cur.rowcount != 1:
                raise Conflict("This conversation changed while generating. Reload it and try again.")
            count = len(snapshot["messages"])
            if retry:
                self.execute(cur, f"UPDATE {self.messages} SET content=?,created_at=? WHERE session_id=? AND position=? AND role='assistant'", (answer, now, sid, count-1))
            else:
                for offset, (role, content) in enumerate((("user", question), ("assistant", answer))):
                    self.execute(cur, f"INSERT INTO {self.messages} VALUES (?, ?, ?, ?, ?, ?)",
                                 (str(uuid.uuid4()), sid, count+offset, role, content, now))
                if not count and snapshot["title"] == "New conversation":
                    title = " ".join(question.split())[:65]
                    self.execute(cur, f"UPDATE {self.sessions} SET title=? WHERE id=?", (title, sid))
        return self.get(owner, sid)
