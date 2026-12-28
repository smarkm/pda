import asyncio, datetime, json, os, sys, tempfile
from pathlib import Path

os.environ["PDA_HOME"] = tempfile.mkdtemp()
os.environ["NO_PROXY"] = "127.0.0.1"
sys.path[:0] = [str(Path(__file__).parents[1]), str(Path(__file__).parent)]
import pytest, yaml
import fake_llm
from pda import config, tools
from pda.engine import Engine

URL = fake_llm.start()


def call(name, **args): return {"name": name, "args": args}


def run(fn, tmp_path, **override):
    async def go():
        config.init_home()
        c = yaml.safe_load((Path(config.__file__).parent / "default_config.yaml").read_text())
        c["models"] = [{"id": "local", "name": "假模型", "model": "openai/fake", "api_base": URL}]
        c["assistants"][0]["tools"] = ["files", "shell", "custom", "skills"]
        c["workspace"] = str(tmp_path / "ws")
        c.update(override)
        config.CONFIG.write_text(yaml.safe_dump(c, allow_unicode=True, sort_keys=False))
        e = Engine()
        s = e.store.new_session(tmp_path, "general", "local")
        try:
            return await fn(e, s["id"])
        finally:
            await e.close()
    return asyncio.run(go())


async def turn(e, sid, *steps, choices=()):
    """发一条消息并依次回答确认，返回这一轮的事件。"""
    start = max([0, *(x["seq"] for x in e.store.events(sid))])
    e.send(sid, "做事 [[" + json.dumps(steps)[1:-1] + "]]")
    task, choices, asked = e.runs[sid].task, list(choices), 0
    for _ in range(600):
        if task.done(): break
        r = e.runs.get(sid)
        for id in list(r.pending) if r else []:
            if not r.pending[id].done():
                asked += 1
                e.decide(sid, id, *choices.pop(0))
        await asyncio.sleep(.02)
    assert task.done()
    return e.store.events(sid, start), asked


def results(ev): return [x["result"] for x in ev if x["type"] == "tool_done"]


def test_edit_approve_and_revert(tmp_path):
    (tmp_path / "a.txt").write_text("一\n二\n")
    async def go(e, sid):
        ev, asked = await turn(e, sid, call("read_file", path="a.txt"), call("edit_file", path="a.txt", old_text="二", new_text="2"), "改好了", choices=[("once",)])
        assert asked == 1 and (tmp_path / "a.txt").read_text() == "一\n2\n"
        assert [x["text"] for x in ev if x["type"] == "assistant"] == ["改好了"]
        c = next(x for x in ev if x["type"] == "change")
        assert "+2" in c["diff"]
        e.revert(c["id"])
        assert (tmp_path / "a.txt").read_text() == "一\n二\n"
        with pytest.raises(RuntimeError): e.revert(c["id"])
    run(go, tmp_path)


def test_deny_reaches_model(tmp_path):
    async def go(e, sid):
        await turn(e, sid, call("run_command", command="touch x"), "知道了", choices=[("deny", "先别动")])
        assert not (tmp_path / "x").exists()
        assert any(m["role"] == "tool" and "先别动" in json.dumps(m, ensure_ascii=False) for m in fake_llm.requests[-1]["messages"])
    run(go, tmp_path)


def test_session_scope_is_exact(tmp_path):
    async def go(e, sid):
        _, asked = await turn(e, sid, call("run_command", command="echo hi"), call("run_command", command="echo hi"), call("run_command", command="echo hi; echo no"), "完", choices=[("session",), ("deny",)])
        assert asked == 2
        _, asked = await turn(e, sid, call("write_file", path="a", content="1"), call("write_file", path="b", content="1"), call("write_file", path=".env", content="1"), "完", choices=[("session",), ("deny",)])
        assert asked == 2 and (tmp_path / "b").exists() and not (tmp_path / ".env").exists()
    run(go, tmp_path)


def test_paths_and_secrets(tmp_path):
    (tmp_path / "link").symlink_to("/etc"); (tmp_path / ".env").write_text("SECRET=1")
    async def go(e, sid):
        ev, asked = await turn(e, sid, call("read_file", path="../../etc/passwd"), call("read_file", path="link/passwd"), call("write_file", path="link/x", content="1"),
                               call("search_files", query="SECRET"), call("read_file", path=".env"), "完", choices=[("deny",)])
        r = results(ev)
        assert asked == 1 and all("只能访问" in x for x in r[:3]) and r[3] == "（没有结果）" and "拒绝" in r[4]
    run(go, tmp_path)


def test_parallel_approvals(tmp_path):
    async def go(e, sid):
        _, asked = await turn(e, sid, [call("write_file", path="a", content="1"), call("write_file", path="b", content="2")], "完", choices=[("once",), ("deny",)])
        assert asked == 2 and (tmp_path / "a").exists() != (tmp_path / "b").exists()
    run(go, tmp_path)


def test_stop_while_waiting_then_continue(tmp_path):
    async def go(e, sid):
        e.send(sid, '做事 [[{"name":"run_command","args":{"command":"touch x"}},"完"]]')
        while not e.runs[sid].pending: await asyncio.sleep(.02)
        t = e.runs[sid].task; e.stop(sid); await t
        assert e.state(sid) == "idle" and not (tmp_path / "x").exists()
        ev, _ = await turn(e, sid, "继续了")
        assert not [x for x in ev if x["type"] == "error"]
        msgs = fake_llm.requests[-1]["messages"]
        ids = {c["id"] for m in msgs for c in m.get("tool_calls") or []}
        assert ids == {m["tool_call_id"] for m in msgs if m["role"] == "tool"}     # 不留没答复的调用
    run(go, tmp_path)


def test_stop_kills_command(tmp_path):
    async def go(e, sid):
        e.send(sid, '做事 [[{"name":"run_command","args":{"command":"sleep 2; touch late"}},"完"]]')
        while not e.runs[sid].pending: await asyncio.sleep(.02)
        e.decide(sid, next(iter(e.runs[sid].pending)), "once"); await asyncio.sleep(.5)
        t = e.runs[sid].task; e.stop(sid); await t; await asyncio.sleep(2.2)
        assert not (tmp_path / "late").exists()
    run(go, tmp_path)


def test_command_env_and_timeout(tmp_path, monkeypatch):
    monkeypatch.setenv("FOO_API_KEY", "sekret")
    sh = tools.shell_tools(tmp_path, config.Shell(timeout=1))[0]
    r = asyncio.run(sh("env; exit 3"))
    assert r["exit_code"] == 3 and "sekret" not in r["output"]
    assert "超过" in asyncio.run(sh("sleep 5"))["error"]
    assert asyncio.run(sh("sleep 30 & echo ok"))["output"] == "ok\n"


def test_custom_tool_and_skill(tmp_path):
    config.init_home()
    (config.HOME / "tools/mine.py").write_text('def double(n: int) -> dict:\n    """翻倍"""\n    return {"content": str(n * 2)}\n')
    (config.HOME / "tools/broken.py").write_text("import nope_nope\n")
    d = config.HOME / "skills/daily-brief"; d.mkdir(exist_ok=True)
    (d / "SKILL.md").write_text("---\nname: daily-brief\ndescription: 写简报\n---\n先列三条。")
    async def go(e, sid):
        ev, asked = await turn(e, sid, call("double", n=4), call("load_skill", skill_name="daily-brief"), "完", choices=[("once",)])
        assert asked == 1 and results(ev)[0] == "8" and "先列三条" in results(ev)[1]
        assert any("broken.py" in x["text"] for x in ev if x["type"] == "notice")
    try: run(go, tmp_path)
    finally: (config.HOME / "tools/broken.py").unlink()


def test_mcp(tmp_path):
    a = [{"id": "general", "name": "g", "instruction": "x {花括号}", "tools": ["mcp:films", "mcp:gone"]}]
    m = {"films": {"command": sys.executable, "args": [str(Path(__file__).parent / "mcp_server.py")]}, "gone": {"command": "/no/such"}}
    async def go(e, sid):
        for _ in range(2):     # 第二轮复用连接
            ev, asked = await turn(e, sid, call("films_get_guide"), call("films_start_generation", title="片子"), "完", choices=[("once",)])
            assert asked == 1 and "指南内容" in results(ev)[0] and "已开始 片子" in results(ev)[1]
            assert any("gone 没连上" in x["text"] for x in ev if x["type"] == "notice")
    run(go, tmp_path, assistants=a, mcp=m)


def test_model_down(tmp_path):
    async def go(e, sid):
        ev, _ = await turn(e, sid, "x")
        assert any(x["type"] == "error" for x in ev) and e.state(sid) == "idle"
    run(go, tmp_path, models=[{"id": "local", "name": "坏", "model": "openai/x", "api_base": "http://127.0.0.1:9/v1", "options": {"num_retries": 0}}])


def test_detect_and_switch(tmp_path):
    ms = [{"id": "local", "name": "假模型", "model": "openai/fake", "api_base": URL},
          {"id": "ol", "name": "Ollama", "model": "ollama_chat/glm-4.7-flash", "api_base": URL.removesuffix("/v1"), "context": 32768},
          {"id": "cloud", "name": "云", "model": "openai/fake", "api_base": URL, "key": "nokey"}]
    async def go(e, sid):
        found = {x["name"]: x for x in await e.detect(e.cfg.get_model("ol"))}
        assert set(found) == {"glm-4.7-flash:latest", "qwen3:8b", "gemma:2b"}        # 向量模型不列
        assert found["glm-4.7-flash:latest"]["current"] and found["qwen3:8b"]["shown"] and not found["gemma:2b"]["shown"]
        e.pick(e.cfg.get_model("ol"), "qwen3:8b", False)
        assert not next(x for x in await e.detect(e.cfg.get_model("ol")) if x["name"] == "qwen3:8b")["shown"]
        m = e.model("ol::qwen3:8b")
        assert m.model == "ollama_chat/qwen3:8b" and m.context == 8192
        with pytest.raises(RuntimeError, match="密钥"): await e.detect(e.cfg.get_model("cloud"))
        assert [x["name"] for x in await e.detect(e.cfg.get_model("local"))] == ["fake", "fake-big"]
        await turn(e, sid, "一")
        assert fake_llm.requests[-1]["model"] == "fake"
        e.store.q("UPDATE sessions SET model=? WHERE id=?", "local::fake-big", sid)      # 对话中途切换
        ev, _ = await turn(e, sid, "二")
        assert fake_llm.requests[-1]["model"] == "fake-big" and "一" in json.dumps(fake_llm.requests[-1], ensure_ascii=False)
    run(go, tmp_path, models=ms)


def test_proxy_skips_lan(monkeypatch):
    import httpx
    from pda import discover, net
    for k in ("HTTP_PROXY", "http_proxy", "HTTPS_PROXY", "https_proxy", "ALL_PROXY", "all_proxy", "NO_PROXY", "no_proxy"):
        monkeypatch.setenv(k, "")
    monkeypatch.setattr(net, "_NO_PROXY", "")
    monkeypatch.setattr(net, "_START", {"http": "http://127.0.0.1:9", "https": "http://127.0.0.1:9"})     # 坏代理
    net.apply_proxy(["http://studio.local:11434", "http://192.168.1.5:11434", "https://api.example.com"])
    c = httpx.AsyncClient()
    direct = lambda u: c._transport_for_url(httpx.URL(u)) is c._transport
    assert direct("http://studio.local:11434/api/tags") and direct("http://192.168.1.5:11434") and direct("http://127.0.0.1:1")
    assert not direct("https://api.example.com")
    m = config.Model(id="o", name="o", model="ollama_chat/glm-4.7-flash", api_base=URL.removesuffix("/v1"))
    assert asyncio.run(discover.discover(m))      # 走坏代理就会失败


def test_diagnose(monkeypatch):
    from pda import net
    go = lambda url: asyncio.run(net.diagnose(url, RuntimeError("x")))
    assert "没有服务在听" in go("http://127.0.0.1:9")
    assert "能连上" in go(URL)
    assert "找不到" in go("http://nope.invalid:1")
    monkeypatch.setattr(sys, "platform", "darwin")
    assert "本地网络" in go("http://nope-nope.local:11434")


def test_schedule(tmp_path):
    async def go(e, sid):
        day = datetime.datetime(2026, 12, 29)     # 周二
        assert not list(e.due(day.replace(hour=8, minute=29)))
        t, = e.due(day.replace(hour=12))
        e.store.q("INSERT INTO task_runs VALUES('简报','2026-12-29')")
        assert not list(e.due(day.replace(hour=13)))
        e.run_task(t); await next(iter(e.runs.values())).task
        s = e.store.one("SELECT * FROM sessions WHERE task='简报'")
        assert any(x["type"] == "assistant" for x in e.store.events(s["id"]))
    run(go, tmp_path, tasks=[{"name": "简报", "at": "08:30", "days": [2], "prompt": "hi"}])


def test_default_workspace_follows_repo():
    c = config.parse((Path(config.__file__).parent / "default_config.yaml").read_text())
    assert c.workspace_path() == Path(__file__).resolve().parents[1] / "workspace"


def test_config_errors():
    good = (Path(config.__file__).parent / "default_config.yaml").read_text()
    c = config.parse(good)
    assert c.permission("films_get_guide") == "auto" and c.permission("films_start_generation") == "ask" and c.permission("run_command") == "ask"
    for bad in (good.replace("default_model: local", "default_model: nope"), good.replace("mcp:films", "mcp:nope"), "", "a: [")  :
        with pytest.raises(Exception): config.parse(bad)


def test_http_guard():
    from starlette.testclient import TestClient
    from pda.server import create_app
    config.CONFIG.write_text((Path(config.__file__).parent / "default_config.yaml").read_text())
    with TestClient(create_app("tok"), base_url="http://127.0.0.1:1") as c:
        assert c.get("/api/info").status_code == 401
        assert c.get("/?token=bad").status_code == 401
        assert c.get("/?token=tok").status_code == 200
        assert c.get("/api/info").status_code == 200
        assert c.get("/api/info", headers={"host": "evil.com"}).status_code == 403
        assert c.post("/api/sessions", json={}, headers={"origin": "http://127.0.0.1:2"}).status_code == 403
        assert c.put("/api/config", json={"text": "x: 1"}).status_code == 400
        s = c.post("/api/sessions", json={}).json()
        assert c.delete(f"/api/sessions/{s['id']}").status_code == 200
