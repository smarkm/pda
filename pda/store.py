"""界面历史、会话和文件改动（ADK 自己的对话上下文另存在 adk.db）。"""
import json, sqlite3, threading, time, uuid
from .config import HOME


class Store:
    def __init__(self, path=None):
        self.lock = threading.RLock()
        self.db = sqlite3.connect(path or HOME / "app.db", check_same_thread=False, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
        PRAGMA journal_mode=WAL;
        CREATE TABLE IF NOT EXISTS sessions(id TEXT PRIMARY KEY, title TEXT, workspace TEXT, assistant TEXT, model TEXT, task TEXT, created REAL, updated REAL);
        CREATE TABLE IF NOT EXISTS events(seq INTEGER PRIMARY KEY AUTOINCREMENT, session TEXT, data TEXT);
        CREATE INDEX IF NOT EXISTS ev ON events(session, seq);
        CREATE TABLE IF NOT EXISTS changes(id TEXT PRIMARY KEY, session TEXT, path TEXT, before BLOB, after BLOB, ts REAL, reverted INTEGER DEFAULT 0);
        CREATE TABLE IF NOT EXISTS kv(k TEXT PRIMARY KEY, v TEXT);
        CREATE TABLE IF NOT EXISTS task_runs(name TEXT PRIMARY KEY, day TEXT);
        """)

    def q(self, sql, *args):
        with self.lock:
            return [dict(r) for r in self.db.execute(sql, args).fetchall()]

    def one(self, sql, *args):
        rows = self.q(sql, *args)
        return rows[0] if rows else None

    def get(self, k, default=None):
        row = self.one("SELECT v FROM kv WHERE k=?", k)
        return json.loads(row["v"]) if row else default

    def put(self, k, v):
        self.q("INSERT OR REPLACE INTO kv VALUES(?,?)", k, json.dumps(v, ensure_ascii=False))

    def new_session(self, workspace, assistant, model, title="新对话", task=None):
        id, now = uuid.uuid4().hex, time.time()
        self.q("INSERT INTO sessions VALUES(?,?,?,?,?,?,?,?)", id, title, str(workspace), assistant, model, task, now, now)
        return self.session(id)

    def session(self, id):
        return self.one("SELECT * FROM sessions WHERE id=?", id)

    def add_event(self, session, data):
        with self.lock:
            cur = self.db.execute("INSERT INTO events(session,data) VALUES(?,?)", (session, json.dumps(data, ensure_ascii=False, default=str)))
            self.db.execute("UPDATE sessions SET updated=? WHERE id=?", (time.time(), session))
            return cur.lastrowid

    def events(self, session, after=0):
        return [{"seq": r["seq"], **json.loads(r["data"])} for r in self.q("SELECT * FROM events WHERE session=? AND seq>? ORDER BY seq", session, after)]

    def add_change(self, session, path, before, after):
        id = uuid.uuid4().hex
        self.q("INSERT INTO changes VALUES(?,?,?,?,?,?,0)", id, session, str(path), before, after, time.time())
        return id

    def delete_session(self, id):
        for t in ("events", "changes"):
            self.q(f"DELETE FROM {t} WHERE session=?", id)
        self.q("DELETE FROM sessions WHERE id=?", id)
