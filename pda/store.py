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
        CREATE TABLE IF NOT EXISTS projects(id TEXT PRIMARY KEY, name TEXT, workspace TEXT, folders TEXT, tools TEXT, assistant TEXT, model TEXT, instruction TEXT, created REAL);
        CREATE TABLE IF NOT EXISTS panels(id TEXT PRIMARY KEY, type TEXT, title TEXT, board TEXT, config TEXT, data TEXT, every INTEGER, width INTEGER, height TEXT, pos REAL, updated REAL, error TEXT, created REAL);
        CREATE TABLE IF NOT EXISTS schedules(id TEXT PRIMARY KEY, name TEXT, prompt TEXT, project TEXT, assistant TEXT, model TEXT, kind TEXT, at TEXT, days TEXT, every INTEGER, allow TEXT,
            enabled INTEGER, next REAL, last REAL, last_session TEXT, error TEXT, created REAL);
        """)
        have = {r["name"] for r in self.db.execute("PRAGMA table_info(sessions)")}
        for col, kind in (("folders", "TEXT"), ("tools", "TEXT"), ("project", "TEXT"), ("unread", "INTEGER"), ("usage", "TEXT"), ("parent", "TEXT"), ("job", "TEXT"), ("allowed", "TEXT")):          # 旧数据库补上新列
            if col not in have:
                self.db.execute(f"ALTER TABLE sessions ADD COLUMN {col} {kind}")
        have = {r["name"] for r in self.db.execute("PRAGMA table_info(panels)")}
        for col, kind in (("color", "TEXT"), ("frost", "INTEGER NOT NULL DEFAULT 0")):
            if col not in have:
                self.db.execute(f"ALTER TABLE panels ADD COLUMN {col} {kind}")
        if "hidden" not in {r["name"] for r in self.db.execute("PRAGMA table_info(projects)")}:
            self.db.execute("ALTER TABLE projects ADD COLUMN hidden INTEGER NOT NULL DEFAULT 0")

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

    def new_session(self, workspace, assistant, model, title="新对话", task=None, folders=(), tools=None, project=None):
        id, now = uuid.uuid4().hex, time.time()
        self.q("INSERT INTO sessions(id,title,workspace,assistant,model,task,created,updated,folders,tools,project) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
               id, title, str(workspace), assistant, model, task, now, now, json.dumps(list(folders)), json.dumps(tools), project)
        return self.session(id)

    def session(self, id):
        return next(iter(self.sessions("WHERE id=?", id)), None)

    def sessions(self, where="", *args):
        """folders 是额外挂载的文件夹 [{path, readonly}]；tools 是这个对话自己选的工具组，None 表示跟随助手。"""
        return [{**r, "folders": json.loads(r["folders"] or "[]"), "tools": json.loads(r["tools"] or "null")} for r in self.q("SELECT * FROM sessions " + where, *args)]

    def find(self, q, most=50):
        """搜对话：每个词都要在标题或聊天内容里出现过。标题全中的在前，其余按时间；内容里找到的带一小段原文。"""
        words = list(dict.fromkeys(q.lower().split()))[:8]
        all_ = self.q("SELECT s.id, s.title, s.workspace, s.updated, p.name AS project_name FROM sessions s LEFT JOIN projects p ON p.id=s.project WHERE s.parent IS NULL ORDER BY s.updated DESC")
        if not words:
            return all_[:most]
        seen, at = {}, {}                                 # 对话 → 内容里出现过的词；对话 → 最近一条提到的消息
        safe = lambda w: json.dumps(w, ensure_ascii=False)[1:-1].replace("!", "!!").replace("%", "!%").replace("_", "!_")
        like = " OR ".join("data LIKE ? ESCAPE '!'" for _ in words)
        for r in self.q(f"SELECT session, data FROM events WHERE (data LIKE '{{\"type\": \"user\"%' OR data LIKE '{{\"type\": \"assistant\"%') AND ({like}) ORDER BY seq DESC", *(f"%{safe(w)}%" for w in words)):
            text = json.loads(r["data"]).get("text") or ""
            if hit := {w for w in words if w in text.lower()}:
                seen.setdefault(r["session"], set()).update(hit)
                if len(hit) > len(at.get(r["session"], ((), ""))[0]):
                    at[r["session"]] = hit, text
        top, rest = [], []
        for s in all_:
            title = (s["title"] or "").lower()
            if all(w in title for w in words):
                top.append(s)
            elif all(w in title or w in seen.get(s["id"], ()) for w in words):
                hit, text = at[s["id"]]
                word = max(hit, key=len)
                i = max(text.lower().find(word), 0)
                rest.append({**s, "word": word, "text": ("…" if i > 24 else "") + " ".join(text[max(i - 24, 0):i + 120].replace("**", "").split())})
        return (top + rest)[:most]

    # 项目和定时任务：JSON 字段在这里统一编解码
    JSON = {"projects": ("folders", "tools"), "schedules": ("days", "allow"), "panels": ("config", "data")}

    def rows(self, table, where="ORDER BY created", *args):
        return [{**r, **{k: json.loads(r[k] or "null") for k in self.JSON[table]}} for r in self.q(f"SELECT * FROM {table} {where}", *args)]

    def row(self, table, id):
        return next(iter(self.rows(table, "WHERE id=?", id)), None)

    def insert(self, table, **v):
        v = {"id": uuid.uuid4().hex, "created": time.time(), **v}
        self.q(f"INSERT INTO {table}({','.join(v)}) VALUES({','.join('?' * len(v))})", *self._enc(table, v))
        return self.row(table, v["id"])

    def update(self, table, id, **v):
        if v:
            self.q(f"UPDATE {table} SET {','.join(k + '=?' for k in v)} WHERE id=?", *self._enc(table, v), id)
        return self.row(table, id)

    def _enc(self, table, v):
        return [json.dumps(x, ensure_ascii=False) if k in self.JSON[table] else x for k, x in v.items()]

    def setup(self, id, **values):
        for k in ("folders", "tools"):
            if k in values:
                self.q(f"UPDATE sessions SET {k}=? WHERE id=?", json.dumps(values[k], ensure_ascii=False), id)

    # 这个对话一共用了多少 token：sent 输入，got 输出，cached 输入里命中缓存的；last 是最近一次的输入，size 是模型的上下文
    def usage(self, id):
        r = self.one("SELECT usage FROM sessions WHERE id=?", id)
        return json.loads(r["usage"]) if r and r["usage"] else None

    def add_usage(self, id, sent, got, cached, size, parts=None):
        with self.lock:
            u = self.usage(id) or {"sent": 0, "got": 0, "cached": 0}
            u = {"sent": u["sent"] + sent, "got": u["got"] + got, "cached": u["cached"] + cached, "last": sent, "size": size, "parts": parts}
            self.q("UPDATE sessions SET usage=? WHERE id=?", json.dumps(u), id)

    def add_spent(self, id, sent, got, cached):
        """派出去的人用掉的，也算到上级对话的累计里；不影响「最近一次」。"""
        with self.lock:
            u = {"sent": 0, "got": 0, "cached": 0, "last": 0, "size": 1, "parts": None, **(self.usage(id) or {})}
            self.q("UPDATE sessions SET usage=? WHERE id=?", json.dumps({**u, "sent": u["sent"] + sent, "got": u["got"] + got, "cached": u["cached"] + cached}), id)

    def add_event(self, session, data):
        with self.lock:
            cur = self.db.execute("INSERT INTO events(session,data) VALUES(?,?)", (session, json.dumps(data, ensure_ascii=False, default=str)))
            self.db.execute("UPDATE sessions SET updated=? WHERE id=?", (time.time(), session))
            return cur.lastrowid

    def events(self, session, after=0):
        return [{"seq": r["seq"], **json.loads(r["data"])} for r in self.q("SELECT * FROM events WHERE session=? AND seq>? ORDER BY seq", session, after)]

    def set_event(self, seq, **values):
        with self.lock:
            r = self.db.execute("SELECT data FROM events WHERE seq=?", (seq,)).fetchone()
            if r:
                self.db.execute("UPDATE events SET data=? WHERE seq=?", (json.dumps({**json.loads(r["data"]), **values}, ensure_ascii=False), seq))

    def truncate(self, session, seq):
        """删掉从 seq 起的对话记录。文件改动的记录留着，之后还能撤销。"""
        for x in self.events(session, seq - 1):
            if x["type"] not in ("change", "reverted"):
                self.q("DELETE FROM events WHERE seq=?", x["seq"])

    def add_change(self, session, path, before, after):
        id = uuid.uuid4().hex
        self.q("INSERT INTO changes VALUES(?,?,?,?,?,?,0)", id, session, str(path), before, after, time.time())
        return id

    def delete_session(self, id):
        for t in ("events", "changes"):
            self.q(f"DELETE FROM {t} WHERE session=?", id)
        self.q("DELETE FROM sessions WHERE id=?", id)
