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
        end = e.store.events(sid)[-1]; assert end["status"] == "stopped" and end["steps"] == 1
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
    sh = tools.shell_tools(tools.Roots(tmp_path), config.Shell(timeout=1))[0]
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
        assert ev[-1]["status"] == "error" and any(x["type"] == "error" for x in ev) and e.state(sid) == "idle"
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


def test_read_documents(tmp_path):
    import openpyxl, xlwt, docx, datetime as dt
    from reportlab.pdfgen import canvas
    wb = openpyxl.Workbook(); ws = wb.active; ws.title = "空"; ws = wb.create_sheet("服务"); ws.append(["名称", "日期", "金额"]); ws.append(["电话", dt.datetime(2026, 1, 2), 3.0]); wb.save(tmp_path / "a.xlsx")
    wb = xlwt.Workbook(); ws = wb.add_sheet("S1"); ws.write(0, 0, "旧格式"); ws.write(1, 0, 1.5); wb.save(str(tmp_path / "b.xls"))
    (tmp_path / "c.xls").write_text("<html><table><tr><td>网页</td><td>表格</td></tr></table></html>")
    (tmp_path / "d.xls").write_bytes("甲\t乙\n1\t2\n".encode("gb18030"))
    d = docx.Document(); d.add_heading("标题", 1); d.add_paragraph("正文"); d.add_table(1, 2).rows[0].cells[0].text = "格子"; d.save(str(tmp_path / "e.docx"))
    c = canvas.Canvas(str(tmp_path / "f.pdf")); c.drawString(50, 700, "Hello PDF"); c.save()
    c = canvas.Canvas(str(tmp_path / "g.pdf")); c.rect(1, 1, 5, 5); c.save()
    (tmp_path / "h.xls").write_bytes(b"\xd0\xcf\x11\xe0junk")
    async def go(e, sid):
        ev, asked = await turn(e, sid, *[call("read_file", path=p) for p in ("a.xlsx", "b.xls", "c.xls", "d.xls", "e.docx", "f.pdf", "g.pdf", "h.xls")], call("read_file", path="a.xlsx", sheet="没有"), "完")
        r = results(ev); assert not asked
        assert "2\t电话\t2026-01-02\t3" in r[0] and "旧格式" in r[1] and "1.5" in r[1] and "网页\t表格" in r[2] and "甲\t乙" in r[3]
        assert "# 标题" in r[4] and "格子" in r[4] and "Hello PDF" in r[5] and "扫描件" in r[6] and [x["ok"] for x in ev if x["type"] == "tool_done"][7] is False and "服务" in r[8]
    run(go, tmp_path)


def test_big_sheet_is_paged(tmp_path):
    import openpyxl
    wb = openpyxl.Workbook(write_only=True); ws = wb.create_sheet("S")
    for i in range(300): ws.append([f"服务{i}", "x" * 200])
    wb.save(tmp_path / "a.xlsx")
    read = tools.file_tools(tools.Roots(tmp_path), None, 5000)[1]
    a = asyncio.run(read("a.xlsx")); n = a["content"].count("\n") + 1
    assert n < 40 and len(a["content"]) < 5400 and f"第 {n + 1} 行" in a["note"]
    assert asyncio.run(read("a.xlsx", start_line=n + 1))["content"].startswith(f"{n + 1}\t服务{n}\t")


def test_scratch(tmp_path):
    async def go(e, sid):
        ev, asked = await turn(e, sid, call("write_file", path=".tmp/a.py", content="print(1)"), call("run_command", command="$DATA_PYTHON .tmp/a.py && $DATA_PYTHON -c 'import pandas, xlrd'"), "完", choices=[("session",)])
        assert asked == 1 and results(ev)[1] == "1\n" and not [x for x in ev if x["type"] == "change"]        # 写临时文件不问、不算改动
        assert next(x for x in ev if x["type"] == "approval")["detail"]["scripts"][0]["content"] == "print(1)"
        assert (tmp_path / ".tmp/.gitignore").read_text() == tools.MARK
        cmd = "$DATA_PYTHON .tmp/a.py"
        _, asked = await turn(e, sid, call("run_command", command=cmd), call("run_command", command=cmd), call("write_file", path=".tmp/a.py", content="print(2)"), call("run_command", command=cmd), "完", choices=[("session",), ("deny",)])
        assert asked == 2                                                       # 脚本内容变了，要重新确认
        _, asked = await turn(e, sid, call("write_file", path=".tmp/../b.py", content="1"), call("write_file", path=".tmp/.env", content="1"), call("write_file", path="c.py", content="1"), "完", choices=[("deny",), ("deny",), ("scratch",)])
        assert asked == 3 and not (tmp_path / "c.py").exists() and (tmp_path / ".tmp/c.py").exists() and not (tmp_path / "b.py").exists()
    run(go, tmp_path)


def test_mounted_folders(tmp_path):
    main, rw, ro, out = (tmp_path / x for x in ("main", "rw", "ro", "out"))
    for d in (main, rw, ro, out): d.mkdir(); (d / "f.txt").write_text(d.name + "内容")
    async def go(e, _):
        s = e.store.new_session(main, "general", "local", folders=[{"path": str(rw), "readonly": False}, {"path": str(ro), "readonly": True}])
        ev, asked = await turn(e, s["id"], call("read_file", path=str(ro / "f.txt")), call("write_file", path=str(ro / "x"), content="1"), call("write_file", path=str(rw / "x"), content="1"),
                               call("read_file", path=str(out / "f.txt")), call("list_files", path=str(rw)), "完", choices=[("once",)])
        r = results(ev)
        assert asked == 1 and "ro内容" in r[0] and "只读" in r[1] and (rw / "x").exists() and "只能访问" in r[3] and str(rw / "f.txt") in r[4]
        assert next(x for x in ev if x["type"] == "change")["path"] == str(rw / "x")
        assert str(ro) + "（只读）" in json.dumps(fake_llm.requests[-1], ensure_ascii=False)
    run(go, tmp_path)
    r = tools.Roots(main, [{"path": str(main / "in"), "readonly": True}])
    with pytest.raises(ValueError, match="只读"): r.resolve("in/x", write=True)
    p = tools.sandbox_profile(r, True)
    assert p.index(f'allow file-write* (subpath "{main}")') < p.index(f'deny file-write* (subpath "{main}/in")')


def test_session_tools(tmp_path):
    async def go(e, sid):
        names = lambda: {t["function"]["name"] for t in fake_llm.requests[-1].get("tools", [])}
        await turn(e, sid, "x"); assert {"run_command", "read_file"} <= names()
        e.store.setup(sid, tools=["web", "mcp:gone"]); await turn(e, sid, "x"); assert names() == {"fetch_url"}
        e.store.setup(sid, tools=[]); await turn(e, sid, "x"); assert not names()
        e.store.setup(sid, tools=None); await turn(e, sid, "x"); assert "run_command" in names()
    run(go, tmp_path)


def test_old_database(tmp_path):
    import sqlite3
    from pda.store import Store
    db = sqlite3.connect(tmp_path / "a.db")
    db.execute("CREATE TABLE sessions(id TEXT PRIMARY KEY, title TEXT, workspace TEXT, assistant TEXT, model TEXT, task TEXT, created REAL, updated REAL)")
    db.execute("INSERT INTO sessions VALUES('a','t','/tmp','general','local',NULL,1,1)"); db.commit(); db.close()
    s = Store(tmp_path / "a.db").session("a")
    assert s["folders"] == [] and s["tools"] is None


def test_next_run():
    from pda.schedule import next_run
    D = datetime.datetime; tue = D(2026, 12, 29, 8, 30)      # 周二
    day = {"kind": "days", "at": "08:30", "days": [1, 2, 3, 4, 5]}
    assert next_run(day, tue - datetime.timedelta(minutes=1)) == tue
    assert next_run(day, tue) == D(2026, 12, 30, 8, 30)
    assert next_run(day, D(2027, 1, 1, 9)) == D(2027, 1, 4, 8, 30)       # 周五之后是周一
    assert next_run({**day, "days": [2]}, tue) == D(2027, 1, 5, 8, 30)
    assert next_run({"kind": "hours", "every": 6}, tue) == D(2026, 12, 29, 14, 30)
    assert next_run({"kind": "once", "at": "2026-12-29T08:30"}, tue) is None


def test_schedule_runs(tmp_path):
    def add(e, **kw): return e.save_schedule(None, {**dict(name="简报", prompt="hi", project=None, assistant=None, model=None, kind="days", at="08:30", days=[1, 2, 3, 4, 5, 6, 7], every=None, allow=[], enabled=1), **kw})
    later = lambda **k: datetime.datetime.now() + datetime.timedelta(**k)
    async def go(e, sid):
        old = e.store.rows("schedules"); assert [s["name"] for s in old] == ["旧任务"] and old[0]["days"] == [2]      # 从配置导入
        e.import_tasks(); assert len(e.store.rows("schedules")) == 1
        e.store.update("schedules", old[0]["id"], enabled=0)
        d = tmp_path / "proj"; d.mkdir()
        p = e.store.insert("projects", name="片子", workspace=str(d), folders=[], tools=None, assistant=None, model=None, instruction="只用中文")
        cmd = 'x [[{"name":"write_file","args":{"path":"a","content":"1"}},{"name":"run_command","args":{"command":"echo 1"}},"完"]]'
        s = add(e, project=p["id"], prompt=cmd, allow=["write"])
        e.tick(datetime.datetime.now()); assert not e.runs                                  # 没到点
        e.tick(later(days=2)); sess = e.store.row("schedules", s["id"])["last_session"]
        while not e.runs[sess].pending: await asyncio.sleep(.02)
        assert (d / "a").exists()                                                            # 允许的改文件没问，命令还是问了
        e.tick(later(days=9)); assert len(e.runs) == 1                                       # 等确认时不叠加
        e.decide(sess, next(iter(e.runs[sess].pending)), "deny"); await e.runs[sess].task
        got = e.store.session(sess); assert got["project"] == p["id"] and got["unread"] == 1 and got["workspace"] == str(d)
        assert "只用中文" in json.dumps(fake_llm.requests[-1], ensure_ascii=False)
        o = add(e, kind="once", at=later(hours=1).isoformat(timespec="minutes"))
        e.store.update("schedules", s["id"], enabled=0)
        e.tick(later(hours=2)); assert not e.store.row("schedules", o["id"])["enabled"]; await next(iter(e.runs.values())).task
        with pytest.raises(ValueError, match="过了"): add(e, kind="once", at="2020-01-01T00:00")
        d.rename(tmp_path / "gone")
        with pytest.raises(RuntimeError): e.start_schedule(e.store.row("schedules", s["id"]))
        assert "不存在" in e.store.row("schedules", s["id"])["error"]
        e.delete_project(p["id"]); assert e.store.session(sess)["project"] is None and "删除" in e.store.row("schedules", s["id"])["error"]
    run(go, tmp_path, tasks=[{"name": "旧任务", "at": "08:30", "days": [2], "prompt": "hi"}])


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
        d = Path(tempfile.mkdtemp()).resolve(); (d / "sub").mkdir(); (d / "a.md").write_text("# hi"); (d / "p.svg").write_text("<svg/>"); (d / "b.bin").write_bytes(b"\xff\xfe\x00"); (d / "esc").symlink_to("/etc")
        get = lambda u, **k: c.get("/api/fs/" + u, params={"root": str(d), **k})
        assert [x["name"] for x in get("list").json()["entries"]][:2] == ["esc", "sub"]
        assert get("read", path="a.md").json()["content"] == "# hi" and get("read", path="b.bin").json()["kind"] == "binary"
        assert get("read", path="../x").status_code == get("list", path="esc").status_code == get("read", path="gone").status_code == 400
        (d / "node_modules").mkdir(); (d / "node_modules/x.js").write_text(""); (d / "sub/deep.txt").write_text("")
        assert get("index").json()["paths"] == ["a.md", "b.bin", "esc", "p.svg", "sub/", "sub/deep.txt"]
        assert get("search", q="A MD").json()["files"] == ["a.md"]
        assert "sandbox" in get("raw", path="p.svg").headers["content-security-policy"] and get("raw", path="a.md").status_code == 400
        assert c.post("/api/fs/clear-scratch", json={"text": str(d)}).status_code == 400
        tools.Roots(d).prepare_scratch(); assert c.post("/api/fs/clear-scratch", json={"text": str(d)}).status_code == 200 and not (d / ".tmp").exists()
        loose = c.post("/api/sessions", json={"workspace": str(d)}).json()
        p = c.post("/api/projects", json={"name": "P", "workspace": str(d)}).json()
        assert next(x for x in c.get("/api/sessions").json() if x["id"] == loose["id"])["project"] == p["id"]
        assert c.patch(f"/api/sessions/{loose['id']}", json={"project": None, "title": "新名字"}).json()["project"] is None
        bad = c.post("/api/schedules", json={"name": "", "prompt": "x", "kind": "days", "at": "8:30", "days": [1]}); assert bad.status_code == 400 and "名字" in bad.json()["detail"]
        assert "星期" in c.post("/api/schedules", json={"name": "a", "prompt": "x", "kind": "days", "at": "08:30"}).json()["detail"]
        t = c.post("/api/schedules", json={"name": "a", "prompt": "x", "kind": "days", "at": "08:30", "days": [1], "project": p["id"]}).json(); assert t["next"]
        assert c.patch(f"/api/schedules/{t['id']}", json={"enabled": False}).json()["next"] is None
        assert c.delete(f"/api/projects/{p['id']}").status_code == 200 and c.delete(f"/api/schedules/{t['id']}").status_code == 200
        s = c.post("/api/sessions", json={"folders": [{"path": str(d)}, {"path": str(d)}], "tools": ["web", "nope"]}).json()
        assert s["folders"] == [{"path": str(d), "readonly": False}] and s["tools"] == ["web"]
        assert c.patch(f"/api/sessions/{s['id']}", json={"folders": [{"path": "/no/such"}]}).status_code == 400
        s = c.patch(f"/api/sessions/{s['id']}", json={"folders": [], "tools": None}).json()
        assert s["folders"] == [] and s["tools"] is None
        assert c.delete(f"/api/sessions/{s['id']}").status_code == 200
