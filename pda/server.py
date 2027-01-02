"""本机 HTTP 接口。只监听 127.0.0.1，且每次启动换一个随机口令。"""
import asyncio, json, re, secrets, shutil, sys, time
from datetime import datetime
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal, Optional

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, model_validator

from . import abilities, config, discover, files, images, lang, mcps, logs, net, org, panels, sources, tools
from .engine import Engine, build_model, friendly

TOOL_NAMES = {"files": "读写文件", "shell": "执行命令", "web": "查资料", "skills": "技能", "custom": "自己写的工具"}
STATIC = Path(__file__).parent / "static"


class Redo(BaseModel):
    seq: int
    text: str


class Notify(BaseModel):
    wait: bool
    done: bool
    schedule: bool


class HubRepo(BaseModel):
    url: str = Field(max_length=500)


class HubPick(BaseModel):
    repo: str
    path: str
    force: bool = False


class DialogSize(BaseModel):
    id: str = Field(pattern=r"^[a-z0-9]{1,20}$")
    w: Optional[int] = Field(None, ge=100, le=10000)
    h: Optional[int] = Field(None, ge=100, le=10000)


class Lang(BaseModel):
    id: str = Field(max_length=10)


class McpVar(BaseModel):
    name: str = Field("", max_length=200)
    value: str = Field("", max_length=8000)
    secret: bool = False                          # 值存钥匙串，配置里只留引用


class McpForm(BaseModel):
    name: str = Field("", max_length=60)
    kind: Literal["command", "url", "desktop"] = "command"
    command: str = Field("", max_length=4000)
    url: str = Field("", max_length=2000)
    sse: bool = False
    vars: list[McpVar] = Field([], max_length=40)      # 环境变量，或请求头
    assistants: list[str] = []
    modes: dict[str, Literal["auto", "ask", "deny"]] = {}      # 工具（不带服务名）→ 直接执行还是先问
    old: str = ""                                 # 检测时：正在改的是哪一个


class Source(BaseModel):
    name: str = Field("", max_length=60)
    kind: str = "openai"
    api_base: str = Field("", max_length=500)
    key: str = Field("", max_length=1000)        # 只存钥匙串，不写进配置
    model: str = Field("", max_length=200)
    context: int = Field(32768, ge=4096, le=10_000_000)
    use: bool = False                             # 保存后新对话就用它
    id: str = ""                                  # 检测时：正在改的是哪一个


class Hide(BaseModel):
    hidden: bool


class NewDir(BaseModel):
    path: str
    name: str = Field(min_length=1, max_length=120)


class Ability(BaseModel):
    id: str = Field(max_length=200)
    on: bool


class Folder(BaseModel):
    path: str
    readonly: bool = False


class NewSession(BaseModel):
    folders: list[Folder] = []
    tools: Optional[list[str]] = None
    project: Optional[str] = None
    workspace: Optional[str] = None
    assistant: Optional[str] = None
    model: Optional[str] = None


class Patch(BaseModel):
    folders: Optional[list[Folder]] = None
    tools: Optional[list[str]] = None
    assistant: Optional[str] = None
    model: Optional[str] = None
    title: Optional[str] = None
    project: Optional[str] = None


class Project(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    workspace: str
    folders: list[Folder] = []
    tools: Optional[list[str]] = None
    assistant: Optional[str] = None
    model: Optional[str] = None
    instruction: str = ""


class Schedule(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    prompt: str = Field(min_length=1)
    project: Optional[str] = None
    assistant: Optional[str] = None
    model: Optional[str] = None
    kind: Literal["days", "hours", "once"]
    at: Optional[str] = None
    days: list[int] = []
    every: Optional[int] = None
    allow: list[Literal["write", "cmd:*", "host:*"]] = []      # 无人看管时不用再问的操作
    enabled: bool = True

    @model_validator(mode="after")
    def times(self):
        if self.kind == "days" and not (re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", self.at or "") and self.days and set(self.days) <= set(range(1, 8))):
            raise ValueError("请选好时间和星期")
        if self.kind == "hours" and not (self.every and 1 <= self.every <= 168):
            raise ValueError("间隔要在 1 到 168 小时之间")
        if self.kind == "once":
            try:
                self.at = datetime.fromisoformat(self.at or "").replace(tzinfo=None).isoformat(timespec="minutes")
            except ValueError:
                raise ValueError("请选好日期和时间")
        return self


class Panel(BaseModel):
    type: Literal["todo", "feed", "metric", "market", "system", "schedule", "script"]
    title: str = Field(min_length=1, max_length=60)
    board: str = Field("", max_length=30)
    config: dict = {}
    every: int = Field(60, ge=5, le=10080)
    width: int = Field(1, ge=1, le=4)
    height: str = Field("m", pattern=r"^(s|m|l|auto|[1-9]\d{2,3})$")      # 预设、跟随内容，或像素


class Layout(BaseModel):
    width: int = Field(ge=1, le=4)
    height: str = Field(pattern=r"^(s|m|l|auto|[1-9]\d{2,3})$")


class Frost(BaseModel):
    on: bool
    id: Optional[str] = None      # 不填就是全部面板


class Color(BaseModel):
    color: str = Field(pattern=r"^([a-z]{0,10}|#[0-9a-f]{6})$")      # 预设名、自选颜色，或空 = 默认


class Todos(BaseModel):
    todos: list[dict]


class Order(BaseModel):
    ids: list[str]


class Enabled(BaseModel):
    enabled: bool


class Message(BaseModel):
    text: str = ""
    images: list[str] = Field([], max_length=6)      # data:image/png 或 jpeg
    voice: bool = False


class VoiceMode(BaseModel):
    mode: Literal["dictate", "chat"]


class VoiceSet(BaseModel):
    language: Literal["auto", "zh", "en", "yue", "ja", "ko"]
    pause: float = Field(ge=.4, le=4)
    zh: str = Field("", max_length=120)
    en: str = Field("", max_length=120)
    rate: float = Field(ge=.5, le=2)
    barge: Literal["on", "off"] = "on"


class Decision(BaseModel):
    choice: Literal["once", "session", "all", "scratch", "deny"]
    reason: str = ""


class Key(BaseModel):
    name: str
    value: str


class ModelId(BaseModel):
    id: str


class Pick(BaseModel):
    name: str
    shown: bool


class Text(BaseModel):
    text: str


class FileText(BaseModel):
    root: str
    path: str
    text: str
    version: str = ""


def create_app(token: str) -> FastAPI:
    @asynccontextmanager
    async def life(app):
        app.state.e = Engine()
        app.state.e.notify = getattr(app.state, "notify", None)
        app.state.e.resume()
        jobs = [asyncio.create_task(app.state.e.scheduler()), asyncio.create_task(app.state.e.panel_loop())]
        yield
        for j in jobs:
            j.cancel()
        await app.state.e.close()

    app = FastAPI(lifespan=life, docs_url=None, redoc_url=None, openapi_url=None)

    @app.exception_handler(RequestValidationError)
    async def invalid(req, x):
        names = {"name": "名字", "prompt": "要做的事", "title": "标题"}
        msg = "；".join(dict.fromkeys(i["msg"].removeprefix("Value error, ") if i["type"] == "value_error" else f"请检查「{names.get(i['loc'][-1], i['loc'][-1])}」" for i in x.errors()))
        return JSONResponse({"detail": msg}, 400)
    cookie = "pda_" + secrets.token_hex(4)

    @app.middleware("http")
    async def guard(req: Request, call_next):
        host = req.headers.get("host", "")
        if host.rsplit(":", 1)[0] not in ("127.0.0.1", "localhost"):
            return JSONResponse({"detail": "forbidden"}, 403)
        origin = req.headers.get("origin")
        if origin and origin != f"http://{host}":
            return JSONResponse({"detail": "forbidden"}, 403)
        given = req.query_params.get("token")
        if req.url.path == "/" and given and secrets.compare_digest(given, token):
            r = RedirectResponse("/")
            r.set_cookie(cookie, token, httponly=True, samesite="strict")
            return r
        if not secrets.compare_digest(req.cookies.get(cookie, ""), token):
            return JSONResponse({"detail": "请从应用里打开，或使用启动时显示的完整链接"}, 401)
        r = await call_next(req)
        r.headers["X-Content-Type-Options"] = "nosniff"
        r.headers["Content-Security-Policy"] = "default-src 'none'; style-src 'unsafe-inline'; sandbox" if req.url.path == "/api/fs/raw" else "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
        r.headers["Cache-Control"] = "no-store"
        return r

    e = lambda: app.state.e

    def need(sid):
        s = e().store.session(sid)
        if not s:
            raise HTTPException(404, "没有这个对话")
        return s

    def clean_folders(main, folders):
        """检查并整理挂载的文件夹；重复的和主文件夹本身会去掉。"""
        out, seen = [], {Path(main).resolve()}
        for f in folders:
            p = Path(f.path).expanduser()
            if not p.is_absolute() or not p.is_dir():
                raise HTTPException(400, f"文件夹不存在：{f.path}")
            p = p.resolve()
            if p not in seen:
                seen.add(p)
                out.append({"path": str(p), "readonly": f.readonly})
        return out

    def all_keys():
        refs = {k for p in e().store.rows("panels", "WHERE type='metric'") for k in panels.key_refs(p["config"])}
        if any(re.search(r"BRENT|WTI", p["config"].get("symbols", ""), re.I) for p in e().store.rows("panels", "WHERE type='market'")):
            refs.add("eia")                     # 可选：油价改用官方数据
        return sorted({*config.key_names(e().cfg), *refs})

    @app.get("/api/info")
    def info():
        c = e().cfg
        models = []
        for m in c.models:
            ready = not m.key or bool(config.get_key(m.key))
            more = [{"id": f"{m.id}::{x['name']}", "name": x["label"], "source": m.id} for x in e().found(m) if x["shown"] and not x["current"]]
            models += [{"id": m.id, "name": m.name, "source": m.id, "ready": ready, "model": m.model.split("/", 1)[1]}, *({**x, "ready": ready} for x in more)]
        return {"config_error": e().cfg_error, "models": models, "sources": [{"id": m.id, "name": m.name} for m in c.models],
                "assistants": [{"id": a.id, "name": a.name, "model": a.model, "tools": a.tools} for a in c.assistants] + [{"id": "org:" + i, "name": o.name, "model": o.chief.model, "tools": o.chief.tools, "org": True} for i, o in org.everything()[0].items()],
                "default_model": e().default_model(), "default_assistant": c.default_assistant, "default_workspace": str(c.workspace_path()),
                "home": str(config.HOME), "user_home": str(Path.home()), "dialogs": e().store.get("dialogs", {}), "keys": {k: bool(config.get_key(k)) for k in all_keys()},
                "mcp": list(c.mcp),
                "tools": [{"id": k, "name": v} for k, v in TOOL_NAMES.items()] + [{"id": "mcp:" + n, "name": n} for n in c.mcp]}

    @app.put("/api/dialogs")
    def dialog_size(b: DialogSize):
        """记住弹窗大小；宽高都不给就是恢复原样。"""
        rest = {k: v for k, v in e().store.get("dialogs", {}).items() if k != b.id}
        size = {k: v for k, v in (("w", b.w), ("h", b.h)) if v}
        e().store.put("dialogs", {**rest, b.id: size} if size else rest)
        return {"ok": True}

    @app.get("/api/abilities")
    def ability_list():
        return abilities.listing(e().cfg, e().disabled())

    @app.put("/api/abilities")
    def ability_switch(b: Ability):
        e().switch(b.id, b.on)
        return {"ok": True}

    @app.post("/api/search/test")
    async def search_test():
        c = e().cfg.search
        if c.provider == "none":
            raise HTTPException(409, "还没设置搜索服务")
        try:
            r = (await tools.search(c, "Kuala Lumpur"))["results"]
        except ValueError as x:
            raise HTTPException(502, str(x).split("。先把这个原因")[0])
        return {"text": f"能用，搜到 {len(r)} 条，第一条：{r[0]['title']}" if r else "连上了，但没有搜到内容"}

    @app.get("/api/unreachable")
    async def unreachable():
        return await e().unreachable()

    # ---- 团队：一套架构一个文件 ----
    @app.get("/api/orgs")
    def orgs():
        good, bad = org.everything()
        local = [m.id for m in e().cfg.models if discover.is_local(m)]
        return {"orgs": [{"id": i, **o.model_dump()} for i, o in good.items()], "bad": bad, "folder": str(org.DIR), "local": local,
                "templates": [org.Org.model_validate(t).model_dump() for t in org.templates()]}

    @app.get("/api/orgs/live")
    def org_live(chat: str = ""):
        return e().busy_people(chat or None)

    def save_org(id, b: org.Org):
        for p in [b.chief, *(x for t in b.teams for x in [t.lead, *t.members] if x)]:
            if p.model and not e().cfg.get_model(p.model):
                p.model = None
            p.tools = e().cfg.known_tools(p.tools)
        return {"id": org.save(id, b), **b.model_dump()}

    @app.post("/api/orgs")
    def new_org(b: org.Org):
        return save_org(None, b)

    @app.put("/api/orgs/{id}")
    def edit_org(id: str, b: org.Org):
        if not org.valid_id(id) or not (org.DIR / f"{id}.yaml").is_file():
            raise HTTPException(404, "没有这套架构")
        return save_org(id, b)

    @app.delete("/api/orgs/{id}")
    def drop_org(id: str):
        org.remove(id)
        return {"ok": True}

    @app.get("/api/sessions")
    def sessions():
        return [{**s, "state": e().state(s["id"])} for s in e().store.sessions("WHERE parent IS NULL ORDER BY updated DESC LIMIT 200")]

    @app.get("/api/find")
    def find(q: str = ""):
        return e().store.find(q[:200])

    @app.get("/api/sessions/{sid}")
    def one_session(sid: str):
        return {**need(sid), "state": e().state(sid)}

    @app.post("/api/sessions")
    def new(b: NewSession):
        c = e().cfg
        ws = Path(b.workspace).expanduser() if b.workspace else c.workspace_path()
        if not ws.is_absolute() or not ws.is_dir():
            raise HTTPException(400, f"文件夹不存在：{ws}")
        a = e().who(b.assistant or c.default_assistant) or c.get_assistant(c.default_assistant)
        return e().store.new_session(ws.resolve(), a.id, b.model or a.model or e().default_model(),
                                     project=project_id(b.project), folders=clean_folders(ws, b.folders), tools=None if b.tools is None else c.known_tools(b.tools))

    background = set()

    def one_panel(id):
        p = e().store.row("panels", id)
        if not p:
            raise HTTPException(404, "没有这个面板")
        return p

    def panel_values(b: Panel):
        try:
            panels.validate(b.type, b.config)
        except ValueError as x:
            raise HTTPException(400, str(x))
        return {**b.model_dump(), "board": b.board.strip()}

    @app.get("/api/panels")
    async def get_panels():
        rows = e().store.rows("panels", "ORDER BY pos, created")
        now = time.time()
        for p in rows:                                                # 算力只在看的时候取；放后台，不拖慢页面
            if p["type"] == "system" and now - (p["updated"] or 0) >= int(p["config"].get("seconds") or 5) - 1 and p["id"] not in e().refreshing:
                t = asyncio.create_task(e().refresh_panel(p))
                background.add(t)
                t.add_done_callback(background.discard)
        return [e().panel_view(p) for p in e().store.rows("panels", "ORDER BY pos, created")]

    @app.get("/api/panel-system")
    def panel_system():
        return {"items": [{"id": k, "name": v} for k, v in panels.SYSTEM.items()], "default": panels.SYSTEM_DEFAULT, "servers": [{"id": b, "name": n} for b, n in e().model_servers().items()]}

    @app.get("/api/panel-scripts")
    def panel_scripts():
        found, errors = panels.scripts()
        return {"scripts": list(found), "errors": errors, "folder": str(config.HOME / "panels")}

    @app.post("/api/panels")
    async def new_panel(b: Panel):
        last = e().store.one("SELECT max(pos) AS p FROM panels")["p"] or 0
        p = e().store.insert("panels", **panel_values(b), pos=last + 1, data={"todos": []} if b.type == "todo" else None)
        await e().refresh_panel(p)
        return e().panel_view(one_panel(p["id"]))

    @app.put("/api/panel-order")
    def order(b: Order):
        for i, id in enumerate(b.ids):
            e().store.update("panels", id, pos=i)
        return {"ok": True}

    @app.put("/api/panels/{id}")
    async def edit_panel(id: str, b: Panel):
        old = one_panel(id)
        p = e().store.update("panels", id, **{**panel_values(b), "type": old["type"]})
        await e().refresh_panel(p)
        return e().panel_view(one_panel(id))

    @app.put("/api/panels/{id}/layout")
    def layout(id: str, b: Layout):
        one_panel(id)
        e().store.update("panels", id, width=b.width, height=b.height)
        return {"ok": True}

    @app.put("/api/panel-frost")
    def frost(b: Frost):
        if b.id:
            one_panel(b.id)
        e().store.q("UPDATE panels SET frost=? WHERE id=? OR ? IS NULL", int(b.on), b.id, b.id)
        return {"ok": True}

    @app.put("/api/panels/{id}/color")
    def color(id: str, b: Color):
        one_panel(id)
        e().store.update("panels", id, color=b.color)
        return {"ok": True}

    @app.put("/api/panels/{id}/todos")
    def todos(id: str, b: Todos):
        if one_panel(id)["type"] != "todo":
            raise HTTPException(400, "这不是待办面板")
        clean = [{"id": str(t.get("id"))[:40], "text": str(t.get("text", ""))[:4000], "done": bool(t.get("done"))} for t in b.todos[:500]]
        e().store.update("panels", id, data={"todos": clean})
        return {"ok": True}

    @app.post("/api/panels/{id}/refresh")
    async def refresh_panel(id: str):
        p = one_panel(id)
        if p["type"] == "schedule":                                    # 定时任务面板：刷新就是现在再跑一次
            await run_schedule(p["config"].get("schedule") or "")
        await e().refresh_panel(p)
        return e().panel_view(one_panel(id))

    @app.delete("/api/panels/{id}")
    def delete_panel(id: str):
        e().store.q("DELETE FROM panels WHERE id=?", id)
        return {"ok": True}

    def project_id(id):
        if id and not e().store.row("projects", id):
            raise HTTPException(404, "没有这个项目")
        return id or None

    def project_values(b: Project):
        ws = Path(b.workspace).expanduser()
        if not ws.is_absolute() or not ws.is_dir():
            raise HTTPException(400, f"文件夹不存在：{b.workspace}")
        return {**b.model_dump(), "workspace": str(ws.resolve()), "folders": clean_folders(ws, b.folders), "tools": None if b.tools is None else e().cfg.known_tools(b.tools)}

    @app.get("/api/projects")
    def projects():
        return e().store.rows("projects")

    @app.post("/api/projects")
    def new_project(b: Project):
        p = e().store.insert("projects", **project_values(b))
        # 同一个文件夹里已有的散对话一起归进来
        e().store.q("UPDATE sessions SET project=? WHERE project IS NULL AND workspace=? AND task IS NULL", p["id"], p["workspace"])
        return p

    @app.put("/api/projects/{pid}")
    def edit_project(pid: str, b: Project):
        project_id(pid)
        return e().store.update("projects", pid, **project_values(b))

    @app.put("/api/projects/{pid}/hidden")
    def hide_project(pid: str, b: Hide):
        project_id(pid)
        e().store.update("projects", pid, hidden=int(b.hidden))      # 只是不在侧栏显示，对话和定时任务照旧
        return {"ok": True}

    @app.delete("/api/projects/{pid}")
    def delete_project(pid: str):
        e().delete_project(pid)
        return {"ok": True}

    def one_schedule(id):
        s = e().store.row("schedules", id)
        if not s:
            raise HTTPException(404, "没有这个定时任务")
        return s

    def save_schedule(id, v):
        try:
            return e().save_schedule(id, v)
        except ValueError as x:
            raise HTTPException(400, str(x))

    @app.get("/api/schedules")
    def schedules():
        live = {s["id"] for s in e().store.q("SELECT id FROM sessions WHERE task IS NOT NULL")}
        return [{**s, "last_session": s["last_session"] if s["last_session"] in live else None, "state": e().state(s["last_session"])} for s in e().store.rows("schedules")]

    @app.post("/api/schedules")
    async def new_schedule(b: Schedule):
        project_id(b.project)
        return save_schedule(None, b.model_dump())

    @app.put("/api/schedules/{id}")
    async def edit_schedule(id: str, b: Schedule):
        one_schedule(id), project_id(b.project)
        return save_schedule(id, b.model_dump())

    @app.patch("/api/schedules/{id}")
    async def toggle_schedule(id: str, b: Enabled):
        one_schedule(id)
        return save_schedule(id, {"enabled": b.enabled})

    @app.delete("/api/schedules/{id}")
    async def delete_schedule(id: str):
        e().store.q("DELETE FROM schedules WHERE id=?", id)
        return {"ok": True}

    @app.post("/api/schedules/{id}/run")
    async def run_schedule(id: str):
        s = one_schedule(id)
        if s["last_session"] and e().state(s["last_session"]) != "idle":
            raise HTTPException(409, "上一次还没跑完")
        try:
            return e().start_schedule(s)
        except RuntimeError as x:
            raise HTTPException(409, str(x))

    @app.patch("/api/sessions/{sid}")
    def patch(sid: str, b: Patch):
        s = need(sid)
        if b.folders is not None:
            e().store.setup(sid, folders=clean_folders(s["workspace"], b.folders))
            e().grant(sid, "write", "cmd:files", off=True)      # 之前的「都允许改文件」不自动扩大到新文件夹
        if "tools" in b.model_fields_set:                      # 传 null 表示恢复成助手默认
            e().store.setup(sid, tools=None if b.tools is None else e().cfg.known_tools(b.tools))
        if b.title and b.title.strip():
            e().store.q("UPDATE sessions SET title=? WHERE id=?", b.title.strip()[:80], sid)
        if "project" in b.model_fields_set:
            e().store.q("UPDATE sessions SET project=? WHERE id=?", project_id(b.project), sid)
        if b.assistant and not s["parent"] and e().who(b.assistant):
            e().store.q("UPDATE sessions SET assistant=? WHERE id=?", b.assistant, sid)
        if b.model and e().cfg.get_model(b.model):
            e().store.q("UPDATE sessions SET model=? WHERE id=?", b.model, sid)
        return need(sid)

    @app.delete("/api/sessions/{sid}")
    async def delete(sid: str):
        need(sid)
        await e().delete(sid)
        return {"ok": True}

    @app.post("/api/sessions/{sid}/messages")
    async def send(sid: str, b: Message):
        s = need(sid)
        if not b.text.strip() and not b.images:
            raise HTTPException(400, "内容是空的")
        try:
            if b.images and (m := e().model(s["model"]) or e().model(e().cfg.default_model)) and await images.sees(m) is False:
                raise RuntimeError(f"「{m.name}」看不了图片，换一个能看图的模型再发")
            e().say(sid, b.text, b.voice, images.save(sid, b.images))
        except RuntimeError as x:
            raise HTTPException(409, str(x))
        except ValueError as x:
            raise HTTPException(400, str(x))
        return {"ok": True}

    @app.get("/api/sessions/{sid}/images/{name}")
    def image(sid: str, name: str):
        p = images.find(sid, name)
        if not p:
            raise HTTPException(404, "图片不在了")
        return FileResponse(p, media_type="image/" + p.suffix[1:], headers={"cache-control": "private, max-age=31536000, immutable"})

    @app.post("/api/sessions/{sid}/redo")
    async def redo(sid: str, b: Redo):
        need(sid)
        if not b.text.strip() and not any(x["seq"] == b.seq and x.get("images") for x in e().store.events(sid)):
            raise HTTPException(400, "内容是空的")
        try:
            await e().redo(sid, b.seq, b.text)
        except RuntimeError as x:
            raise HTTPException(409, str(x))
        return {"ok": True}

    # ---- 语音 ----
    @app.get("/api/voice")
    async def voice_status():
        return e().voice.status()

    @app.put("/api/voice")
    async def voice_settings(b: VoiceSet):
        e().store.put("voice", b.model_dump())
        return e().voice.status()

    @app.post("/api/voice/download")
    async def voice_download():
        e().voice.download()
        return e().voice.status()

    @app.post("/api/voice/start")
    async def voice_start(b: VoiceMode):
        try:
            return {"id": await asyncio.to_thread(e().voice.start, b.mode)}
        except (RuntimeError, ImportError) as x:
            raise HTTPException(409, str(x))

    @app.post("/api/voice/{id}/{what}")
    async def voice_audio(id: str, what: Literal["audio", "end"], req: Request):
        data = bytearray()
        async for part in req.stream():
            data += part
            if len(data) > 4_000_000:                     # 两分钟的声音，正常不会攒这么多
                raise HTTPException(413, "一次送来的声音太长")
        try:
            return await asyncio.to_thread(e().voice.feed, id, bytes(data), what == "end")
        except KeyError:
            raise HTTPException(404, "语音已经断开，请重新打开")

    # ---- 技能仓库 ----
    @app.get("/api/hub")
    def hub_list():
        return e().hub.listing()

    @app.post("/api/hub/repos")
    async def hub_add(b: HubRepo):
        try:
            return {"id": e().hub.add(b.url)}
        except ValueError as x:
            raise HTTPException(400, str(x))

    @app.post("/api/hub/refresh")
    async def hub_refresh(id: str):
        try:
            e().hub.fetch(id)
        except KeyError:
            raise HTTPException(404, "没有这个仓库")
        return {"ok": True}

    @app.delete("/api/hub/repos")
    async def hub_remove(id: str):
        e().hub.remove(id)
        return {"ok": True}

    @app.get("/api/hub/skill")
    def hub_view(repo: str, path: str):
        try:
            return e().hub.view(repo, path)
        except (KeyError, OSError):
            raise HTTPException(404, "找不到了，更新一下仓库再试")
        except ValueError as x:
            raise HTTPException(400, str(x))

    @app.post("/api/hub/install")
    async def hub_install(b: HubPick):
        try:
            return {"name": await e().hub.install(b.repo, b.path, b.force)}
        except FileExistsError as x:
            raise HTTPException(409, str(x))
        except KeyError:
            raise HTTPException(404, "找不到了，更新一下仓库再试")
        except (ValueError, OSError) as x:
            raise HTTPException(400, str(x))

    @app.delete("/api/skills/{name}")
    async def skill_remove(name: str):
        try:
            return {"path": await e().hub.uninstall(name)}
        except KeyError:
            raise HTTPException(404, "没有这个技能")

    # ---- 日志 ----
    @app.get("/api/logs/{name}")
    def log_text(name: Literal["engine", "desktop"]):
        return {"text": logs.tail(name), "folder": str(logs.DIR)}

    # ---- 选文件夹：只列文件夹名字 ----
    def folder(p: str) -> Path:
        d = Path(p.strip() or "~").expanduser()
        if not d.is_absolute():
            raise HTTPException(400, "请填完整路径，以 / 或 ~ 开头")
        if not d.is_dir():
            raise HTTPException(404, "没有这个文件夹")
        return d

    @app.get("/api/dirs")
    def dirs(path: str = ""):
        d = folder(path)
        try:
            names = sorted((x.name for x in d.iterdir() if not x.name.startswith(".") and x.is_dir() and x.suffix != ".app"), key=str.lower)
        except PermissionError:
            raise HTTPException(403, "没有权限看这个文件夹" if sys.platform != "darwin" else "macOS 没有允许 PDA 看这个文件夹。到「系统设置 → 隐私与安全性 → 文件与文件夹」里打开")
        used = [r["workspace"] for r in e().store.rows("projects")] + [r["workspace"] for r in e().store.q("SELECT workspace, max(updated) u FROM sessions GROUP BY workspace ORDER BY u DESC LIMIT 12")]
        return {"path": str(d), "parent": str(d.parent) if d.parent != d else None, "dirs": names[:2000], "home": str(Path.home()), "recent": [p for p in dict.fromkeys(used) if Path(p).is_dir()][:6]}

    @app.post("/api/dirs")
    def new_dir(b: NewDir):
        name = b.name.strip()
        if "/" in name or name in ("", ".", ".."):
            raise HTTPException(400, "名字里不能有 /")
        d = folder(b.path) / name
        try:
            d.mkdir()
        except FileExistsError:
            raise HTTPException(409, "已经有同名的了")
        except OSError as x:
            raise HTTPException(400, f"没建成：{x.strerror}")
        return {"path": str(d)}

    @app.get("/api/notify")
    def notify():
        return e().notify_on()

    @app.put("/api/notify")
    def set_notify(b: Notify):
        e().store.put("notify", b.model_dump())
        return {"ok": True}

    @app.post("/api/sessions/{sid}/hush")
    async def hush(sid: str):
        need(sid)
        return {"waiting": await e().hush(sid)}

    @app.post("/api/sessions/{sid}/stop")
    async def stop(sid: str):
        e().halt(sid)
        return {"ok": True}

    @app.delete("/api/sessions/{sid}/grants/{name}")
    def ungrant(sid: str, name: str):
        need(sid)
        e().grant(sid, name, off=True)
        return {"ok": True}

    @app.post("/api/sessions/{sid}/approvals/{aid}")
    async def decide(sid: str, aid: str, b: Decision):
        if not e().decide(sid, aid, b.choice, b.reason):
            raise HTTPException(409, "这个确认已经处理过或已失效")
        return {"ok": True}

    @app.get("/api/sessions/{sid}/events")
    async def events(sid: str, req: Request, after: int = 0):
        need(sid)
        after = int(req.headers.get("last-event-id") or after)

        async def stream():
            q = asyncio.Queue()
            e().store.q("UPDATE sessions SET unread=0 WHERE id=?", sid)
            e().listeners.setdefault(sid, set()).add(q)
            out = lambda d: (f"id: {d['seq']}\n" if "seq" in d else "") + f"data: {json.dumps(d, ensure_ascii=False, default=str)}\n\n"
            try:
                for d in e().store.events(sid, after):
                    yield out(d)
                yield out({**e().status(sid), "pending": e().asking(sid)})
                while True:
                    try:
                        yield out(await asyncio.wait_for(q.get(), 15))
                    except asyncio.TimeoutError:
                        yield ": ping\n\n"
            finally:
                e().listeners[sid].discard(q)
        return StreamingResponse(stream(), media_type="text/event-stream")

    @app.post("/api/changes/{cid}/revert")
    async def revert(cid: str):
        try:
            e().revert(cid)
        except (RuntimeError, OSError) as x:
            raise HTTPException(409, str(x))
        return {"ok": True}

    def fs(f, *args):
        try:
            return f(*args)
        except (ValueError, OSError) as x:
            raise HTTPException(400, str(x) if isinstance(x, ValueError) else (x.strerror or str(x)))

    @app.get("/api/fs/list")
    def fs_list(root: str, path: str = ""):
        return fs(files.listing, root, path)

    @app.get("/api/fs/search")
    def fs_search(root: str, q: str):
        return fs(files.search, root, q)

    @app.get("/api/fs/index")
    def fs_index(root: str):
        return fs(files.index, root)

    @app.get("/api/fs/read")
    def fs_read(root: str, path: str):
        return fs(files.read, root, path)

    @app.put("/api/fs/write")
    def fs_write(b: FileText):
        return fs(files.write, b.root, b.path, b.text, b.version)

    @app.post("/api/fs/clear-scratch")
    def clear_scratch(b: Text):
        """清空某个文件夹里由 PDA 建的 .tmp。不是 PDA 建的不动。"""
        d = fs(files.locate, b.text) / tools.SCRATCH
        mark = d / ".gitignore"
        if d.is_symlink() or not mark.is_file() or mark.read_text("utf-8") != tools.MARK:
            raise HTTPException(400, "这个 .tmp 不是 PDA 建的，没有动它")
        shutil.rmtree(d)
        return {"ok": True}

    @app.get("/api/fs/raw")
    def fs_raw(root: str, path: str):
        p = fs(files.locate, root, path)
        t = files.image_type(p)
        if not t:
            raise HTTPException(400, "只能预览图片")
        return FileResponse(p, media_type=t)

    @app.get("/api/config")
    def get_config():
        return {"text": config.CONFIG.read_text("utf-8")}

    @app.put("/api/config")
    async def put_config(b: Text):
        try:
            e().cfg = config.save(b.text)
            e().cfg_error = ""
            e().apply_proxy()
            e().import_tasks()
        except Exception as x:
            raise HTTPException(400, config.problems(x))
        return {"ok": True}

    @app.post("/api/keys")
    def put_key(b: Key):
        if b.name not in all_keys():
            raise HTTPException(400, "配置里没有用到这个密钥")
        try:
            config.set_key(b.name, b.value.strip())
        except Exception as x:
            raise HTTPException(500, f"写入钥匙串失败：{x}" if sys.platform == "darwin" else f"存不进系统的密钥环：{x}。需要 GNOME 密钥环或 KWallet，也可以改用环境变量 {b.name.upper().replace('-', '_')}_API_KEY")
        return {"ok": True}

    @app.post("/api/models/{mid}/detect")
    async def detect(mid: str):
        m = e().cfg.get_model(mid)
        if not m:
            raise HTTPException(404, "没有这个模型")
        try:
            return {"models": await e().detect(m)}
        except Exception as x:
            raise HTTPException(400, await discover.explain(x))

    # ---- 在界面里添加、修改、删除模型服务 ----
    def build(b: Source, id="new"):
        """把表单变成配置里的一项；出错时说人话。"""
        if b.kind not in sources.KINDS:
            raise HTTPException(400, "不认识这种接口")
        base = b.api_base.strip().rstrip("/")
        if base and "://" not in base:
            base = "http://" + base
        if b.kind == "openai" and base.endswith("/chat/completions"):      # 从文档里连着接口名一起复制的
            base = base.removesuffix("/chat/completions")
        try:
            return config.Model(id=id, name=b.name.strip() or id, model=f"{b.kind}/{b.model.strip() or '?'}", api_base=base or None, key=None, context=b.context)
        except Exception as x:
            raise HTTPException(400, config.problems(x))

    def write(text: str, id: str):
        try:
            cfg = sources.check(config.CONFIG.read_text("utf-8"), text, id)
            config.save(text)
        except HTTPException:
            raise
        except Exception as x:
            raise HTTPException(400, config.problems(x))
        e().cfg, e().cfg_error = cfg, ""
        e().apply_proxy()

    def keep_key(name: str, value: str):
        try:
            config.set_key(name, value)
        except Exception as x:
            raise HTTPException(500, f"写入钥匙串失败：{x}" if sys.platform == "darwin" else f"存不进系统的密钥环：{x}。需要 GNOME 密钥环或 KWallet，也可以改用环境变量 {name.upper().replace('-', '_')}_API_KEY")

    def healthy():
        if e().cfg_error:
            raise HTTPException(400, "配置文件里有错误，先到「设置 → 配置文件」里改好")

    @app.get("/api/models/{mid}")
    def source_get(mid: str):
        m = next((m for m in e().cfg.models if m.id == mid), None)
        if not m:
            raise HTTPException(404, "没有这个模型")
        kind, _, name = m.model.partition("/")
        return {"id": m.id, "name": m.name, "kind": kind, "model": name, "api_base": m.api_base or "", "context": m.context, "has_key": bool(m.key and config.get_key(m.key)), "editable": kind in sources.KINDS or kind == "ollama"}

    @app.post("/api/probe-models")
    async def probe(b: Source):
        m, old, secret = build(b), next((x for x in e().cfg.models if x.id == b.id), None), b.key.strip()
        # 改了地址就不能拿旧密钥去试，免得把密钥发给别人
        if not secret and old and old.key and (old.api_base or "").rstrip("/") == (m.api_base or "").rstrip("/") and old.model.split("/")[0] == b.kind:
            secret = config.get_key(old.key) or ""
        net.apply_proxy([m.api_base, *(x.api_base for x in e().cfg.models)])
        try:
            return {"models": await discover.discover(m, secret)}
        except Exception as x:
            raise HTTPException(400, await discover.explain(x))
        finally:
            e().apply_proxy()

    @app.post("/api/models")
    def source_add(b: Source):
        healthy()
        if not b.name.strip() or not b.model.strip():
            raise HTTPException(400, "请填好名字和模型")
        id = sources.new_id(e().cfg, b.name, b.kind); m = build(b, id); secret = b.key.strip()
        try:
            text = sources.add(config.CONFIG.read_text("utf-8"), {"id": id, "name": m.name, "model": m.model, "api_base": m.api_base, "key": id if secret else None, "context": m.context})
        except ValueError as x:
            raise HTTPException(400, str(x))
        if secret:
            keep_key(id, secret)
        try:
            write(text, id)
        except HTTPException:
            if secret:
                config.set_key(id, "")
            raise
        for k in ("models:", "picks:"):              # 以前删掉的同名项留下的
            e().store.put(k + id, [] if k == "models:" else {})
        if b.use:
            e().store.put("last_model", id)
        return {"id": id}

    @app.put("/api/models/{mid}")
    def source_edit(mid: str, b: Source):
        healthy()
        old = next((m for m in e().cfg.models if m.id == mid), None)
        if not old:
            raise HTTPException(404, "没有这个模型")
        if not b.name.strip() or not b.model.strip():
            raise HTTPException(400, "请填好名字和模型")
        m, secret, key = build(b, mid), b.key.strip(), old.key
        if old.key and not secret and (old.api_base or "").rstrip("/") != (m.api_base or "").rstrip("/"):
            raise HTTPException(400, "地址改了，请重新填一次密钥，免得把旧密钥发到新地址")
        if secret:
            key = old.key if old.key and sum(x.key == old.key for x in e().cfg.models) == 1 else mid if all(x.key != mid for x in e().cfg.models if x.id != mid) else sources.new_id(e().cfg, mid + "-key", b.kind)
        kind = old.model.split("/")[0] if old.model.split("/")[0] == "ollama" and b.kind == "ollama_chat" else b.kind
        try:
            text = sources.edit(config.CONFIG.read_text("utf-8"), mid, {"name": m.name, "model": f"{kind}/{b.model.strip()}", "api_base": m.api_base, "key": key, "context": m.context})
        except (ValueError, KeyError) as x:
            raise HTTPException(400, str(x))
        if secret:
            keep_key(key, secret)
        write(text, mid)
        if b.use:
            e().store.put("last_model", mid)
        return {"ok": True}

    @app.delete("/api/models/{mid}")
    def source_remove(mid: str):
        healthy()
        old = next((m for m in e().cfg.models if m.id == mid), None)
        if not old:
            raise HTTPException(404, "没有这个模型")
        using = [a.name for a in e().cfg.assistants if (a.model or "").split("::")[0] == mid]
        if using:
            raise HTTPException(400, f"助手「{'、'.join(using)}」固定用它，先到配置文件里改掉")
        try:
            write(sources.remove(config.CONFIG.read_text("utf-8"), mid), mid)
        except (ValueError, KeyError) as x:
            raise HTTPException(400, str(x))
        if old.key and old.key not in all_keys():
            try:
                config.set_key(old.key, "")
            except Exception:
                pass
        return {"ok": True}

    @app.post("/api/detect-local")
    async def detect_local():
        """打开应用时悄悄刷新本地模型；连不上就沿用上次的结果。"""
        await asyncio.gather(*(e().detect(m) for m in e().cfg.models if discover.is_local(m)), return_exceptions=True)
        return {"ok": True}

    @app.put("/api/models/{mid}/pick")
    def pick(mid: str, b: Pick):
        m = e().cfg.get_model(mid)
        if not m:
            raise HTTPException(404, "没有这个模型")
        e().pick(m, b.name, b.shown)
        return {"ok": True}

    @app.put("/api/last-model")
    def last_model(b: ModelId):
        if not e().cfg.get_model(b.id):
            raise HTTPException(404, "没有这个模型")
        e().store.put("last_model", b.id)
        return {"ok": True}

    @app.post("/api/test-model")
    async def test_model(b: ModelId):
        from google.adk.models.llm_request import LlmRequest
        from google.genai import types
        m = e().model(b.id)
        if not m:
            raise HTTPException(404, "没有这个模型")
        try:
            async def ask():
                req = LlmRequest(model=None, contents=[types.Content(role="user", parts=[types.Part(text="只回复 OK")])], config=types.GenerateContentConfig())
                llm = build_model(m)
                req.model = llm.model
                async for r in llm.generate_content_async(req):
                    if r.error_message:
                        raise RuntimeError(r.error_message)
            await asyncio.wait_for(ask(), 120)
        except Exception as x:
            raise HTTPException(400, friendly(x))
        return {"ok": True}

    # ---- 在界面里添加、修改、删除 MCP 服务 ----
    def mcp_form(b: McpForm, name: str, old):
        try:
            if not old:
                mcps.check_name(e().cfg, name)
            return mcps.build(b, name, old)
        except ValueError as x:
            raise HTTPException(400, config.problems(x))

    def mcp_write(name, spec, secrets, b=None):
        before = set(all_keys())
        try:
            text = mcps.apply(config.CONFIG.read_text("utf-8"), name, spec and spec.model_dump(exclude_defaults=True), b.assistants if b else (), {f"{name}_{k}": v for k, v in b.modes.items()} if b else None)
        except ValueError as x:
            raise HTTPException(400, config.problems(x))
        for k, v in secrets.items():
            keep_key(k, v)
        try:
            e().cfg, e().cfg_error = config.save(text), ""
        except Exception as x:
            raise HTTPException(400, config.problems(x))
        e().apply_proxy()
        for k in before - set(all_keys()):
            if k.startswith(f"mcp-{name}-"):
                try:
                    config.set_key(k, "")
                except Exception:
                    pass

    def mcp_old(name):
        healthy()
        if name not in e().cfg.mcp:
            raise HTTPException(404, "没有这个服务")
        return e().cfg.mcp[name]

    @app.get("/api/mcp-desktop")
    def mcp_desktop():
        return mcps.desktop_names(e().cfg)

    @app.post("/api/mcp-try")
    async def mcp_try(b: McpForm):
        name = b.old or b.name.strip()
        spec, secrets = mcp_form(b, name, mcp_old(b.old) if b.old else None)
        try:
            real = config.resolve_mcp(name, spec, secrets)
            net.apply_proxy([real.url, *(x.api_base for x in e().cfg.models), *(s.url for s in e().cfg.mcp.values())])
            return {"tools": await e().mcp_try(name, real)}
        except Exception as x:
            msg = str(x)
            for k in config.KEYREF.findall(spec.model_dump_json()):      # 有的程序出错时会把密钥打印出来
                if v := secrets.get(k) or config.get_key(k):
                    msg = msg.replace(v, "•••")
            raise HTTPException(400, msg)
        finally:
            e().apply_proxy()

    @app.get("/api/mcp/{name}")
    def mcp_get(name: str):
        mcp_old(name)
        return mcps.show(e().cfg, name)

    @app.post("/api/mcp")
    def mcp_add(b: McpForm):
        healthy()
        name = b.name.strip()
        spec, secrets = mcp_form(b, name, None)
        mcp_write(name, spec, secrets, b)
        return {"name": name}

    @app.put("/api/mcp/{name}")
    def mcp_edit(name: str, b: McpForm):
        spec, secrets = mcp_form(b, name, mcp_old(name))
        mcp_write(name, spec, secrets, b)
        return {"ok": True}

    @app.delete("/api/mcp/{name}")
    async def mcp_remove(name: str):
        mcp_old(name)
        mcp_write(name, None, {})
        await e().mcp_drop(name)
        return {"ok": True}

    @app.post("/api/mcp/{name}/test")
    async def test_mcp(name: str):
        if name not in e().cfg.mcp:
            raise HTTPException(404, "没有这个服务")
        try:
            ts = await e().mcp_toolset(name)
            return {"tools": [t.name for t in await ts.get_tools_with_prefix()]}
        except Exception as x:
            raise HTTPException(400, friendly(x))

    @app.get("/api/lang")
    def lang_get():
        return {"lang": lang.current(), "options": lang.options()}

    @app.put("/api/lang")
    def lang_set(b: Lang):
        try:
            lang.choose(b.id)
        except ValueError as x:
            raise HTTPException(400, str(x))
        return {"ok": True}

    @app.get("/lang.js")
    def lang_script():
        return Response(lang.script(), media_type="text/javascript; charset=utf-8")

    @app.get("/")
    def home():
        return HTMLResponse((STATIC / "index.html").read_text(encoding="utf-8").replace('lang="zh-CN"', f'lang="{lang.current()}"', 1))

    app.mount("/", StaticFiles(directory=STATIC, html=True))
    return app
