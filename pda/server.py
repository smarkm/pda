"""本机 HTTP 接口。只监听 127.0.0.1，且每次启动换一个随机口令。"""
import asyncio, json, secrets
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal, Optional

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ValidationError

from . import config, discover
from .engine import Engine, build_model, friendly

STATIC = Path(__file__).parent / "static"


class NewSession(BaseModel):
    workspace: Optional[str] = None
    assistant: Optional[str] = None
    model: Optional[str] = None


class Patch(BaseModel):
    assistant: Optional[str] = None
    model: Optional[str] = None


class Message(BaseModel):
    text: str


class Decision(BaseModel):
    choice: Literal["once", "session", "deny"]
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


def create_app(token: str) -> FastAPI:
    @asynccontextmanager
    async def life(app):
        app.state.e = Engine()
        sched = asyncio.create_task(app.state.e.scheduler())
        yield
        sched.cancel()
        await app.state.e.close()

    app = FastAPI(lifespan=life, docs_url=None, redoc_url=None, openapi_url=None)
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
        r.headers["Content-Security-Policy"] = "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
        r.headers["Cache-Control"] = "no-store"
        return r

    e = lambda: app.state.e

    def need(sid):
        s = e().store.session(sid)
        if not s:
            raise HTTPException(404, "没有这个对话")
        return s

    def last_workspace():
        """上次用的文件夹；没有就用默认的。"""
        for s in e().store.q("SELECT workspace FROM sessions WHERE task IS NULL ORDER BY created DESC LIMIT 1"):
            if Path(s["workspace"]).is_dir():
                return s["workspace"]
        return str(e().cfg.workspace_path())

    @app.get("/api/info")
    def info():
        c = e().cfg
        models = []
        for m in c.models:
            ready = not m.key or bool(config.get_key(m.key))
            more = [{"id": f"{m.id}::{x['name']}", "name": x["label"], "source": m.id} for x in e().found(m) if x["shown"] and not x["current"]]
            models += [{"id": m.id, "name": m.name, "source": m.id, "ready": ready, "model": m.model.split("/", 1)[1]}, *({**x, "ready": ready} for x in more)]
        return {"models": models, "sources": [{"id": m.id, "name": m.name} for m in c.models],
                "assistants": [{"id": a.id, "name": a.name, "model": a.model} for a in c.assistants],
                "default_model": e().default_model(), "default_assistant": c.default_assistant, "default_workspace": last_workspace(),
                "home": str(config.HOME), "keys": {k: bool(config.get_key(k)) for k in config.key_names(c)},
                "tasks": [{"name": t.name, "at": t.at} for t in c.tasks], "mcp": list(c.mcp)}

    @app.get("/api/sessions")
    def sessions():
        return [{**s, "state": e().state(s["id"])} for s in e().store.q("SELECT * FROM sessions ORDER BY updated DESC LIMIT 200")]

    @app.post("/api/sessions")
    def new(b: NewSession):
        c = e().cfg
        ws = Path(b.workspace).expanduser() if b.workspace else c.workspace_path()
        if not ws.is_absolute() or not ws.is_dir():
            raise HTTPException(400, f"文件夹不存在：{ws}")
        a = c.get_assistant(b.assistant or c.default_assistant) or c.get_assistant(c.default_assistant)
        return e().store.new_session(ws.resolve(), a.id, b.model or a.model or e().default_model())

    @app.patch("/api/sessions/{sid}")
    def patch(sid: str, b: Patch):
        need(sid)
        if b.assistant and e().cfg.get_assistant(b.assistant):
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
        need(sid)
        if not b.text.strip():
            raise HTTPException(400, "内容是空的")
        try:
            e().send(sid, b.text)
        except RuntimeError as x:
            raise HTTPException(409, str(x))
        return {"ok": True}

    @app.post("/api/sessions/{sid}/stop")
    async def stop(sid: str):
        e().stop(sid)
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
            e().listeners.setdefault(sid, set()).add(q)
            out = lambda d: (f"id: {d['seq']}\n" if "seq" in d else "") + f"data: {json.dumps(d, ensure_ascii=False, default=str)}\n\n"
            try:
                for d in e().store.events(sid, after):
                    yield out(d)
                yield out({"type": "state", "state": e().state(sid), "pending": list(e().runs[sid].pending) if sid in e().runs else []})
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

    @app.get("/api/config")
    def get_config():
        return {"text": config.CONFIG.read_text("utf-8")}

    @app.put("/api/config")
    async def put_config(b: Text):
        try:
            e().cfg = config.save(b.text)
            e().apply_proxy()
        except ValidationError as x:
            raise HTTPException(400, "\n".join(f"{'.'.join(map(str, i['loc']))}：{i['msg'].removeprefix('Value error, ')}" for i in x.errors()))
        except Exception as x:
            raise HTTPException(400, str(x))
        return {"ok": True}

    @app.post("/api/keys")
    def put_key(b: Key):
        if b.name not in config.key_names(e().cfg):
            raise HTTPException(400, "配置里没有用到这个密钥")
        try:
            config.set_key(b.name, b.value.strip())
        except Exception as x:
            raise HTTPException(500, f"写入钥匙串失败：{x}")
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

    @app.post("/api/mcp/{name}/test")
    async def test_mcp(name: str):
        if name not in e().cfg.mcp:
            raise HTTPException(404, "没有这个服务")
        try:
            ts = await e().mcp_toolset(name)
            return {"tools": [t.name for t in await ts.get_tools_with_prefix()]}
        except Exception as x:
            raise HTTPException(400, friendly(x))

    app.mount("/", StaticFiles(directory=STATIC, html=True))
    return app
