import asyncio, datetime, json, os, sys, tempfile, time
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


def with_films() -> str:
    """默认配置加上一个外部工具服务和用它的助手。"""
    c = yaml.safe_load((Path(config.__file__).parent / "default_config.yaml").read_text())
    c["mcp"] = {"films": {"import_from": "claude_desktop"}}; c["assistants"].append({"id": "film", "name": "拍片", "instruction": "x", "tools": ["files", "web", "custom", "mcp:films"]})
    c["permissions"] = {"films_get_*": "auto", **c["permissions"]}
    return yaml.safe_dump(c, allow_unicode=True, sort_keys=False)


def run(fn, tmp_path, **override):
    async def go():
        config.init_home()
        c = yaml.safe_load((Path(config.__file__).parent / "default_config.yaml").read_text())
        c["models"] = [{"id": "local", "name": "假模型", "model": "openai/fake", "api_base": URL}]
        c["assistants"][0]["tools"] = ["files", "shell", "custom", "skills"]
        c["workspace"] = str(tmp_path / "ws"); c["shell"]["safe"] = False      # 大多数测试要看确认的过程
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
    run(go, tmp_path, assistants=a, mcp=m, permissions={"films_get_*": "auto", "*": "ask"})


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


def test_panels(tmp_path):
    from pda import panels
    rss = b"""<?xml version="1.0"?><rss><channel><title>S</title><item><title>AI &amp; jobs</title><link>https://a.com/1</link><pubDate>Tue, 29 Dec 2026 08:00:00 GMT</pubDate></item><item><title>x</title><link>javascript:alert(1)</link></item></channel></rss>"""
    r = panels.parse_feed(rss, "https://a.com/f"); assert r[0]["title"] == "AI & jobs" and r[0]["time"] and r[1]["url"] == ""
    atom = b"""<feed xmlns="http://www.w3.org/2005/Atom"><title>A</title><entry><title>t</title><link href="/p"/><updated>2026-12-29T00:00:00Z</updated></entry></feed>"""
    assert panels.parse_feed(atom, "https://b.com/f")[0]["url"] == "https://b.com/p"
    with pytest.raises(ValueError): panels.parse_feed(b"<html><body>no</body></html>", "https://a.com")
    assert panels.dig({"a": [{"b": 3}]}, "a[0].b") == 3
    config.init_home()
    (config.HOME / "panels/ga.py").write_text("def visits():\n    return {'metrics': [{'label': '访问', 'value': 12}]}\ndef bad():\n    return 3\n")
    async def go(e, sid):
        add = lambda **k: e.store.insert("panels", **{**dict(title="t", board="", every=60, width=1, height="m", pos=1, data=None), **k})
        fresh = lambda p: e.panel_view(e.store.row("panels", p["id"]))
        m = add(type="metric", config={"url": URL.removesuffix("/v1") + "/api/tags", "fields": "名字 = models[0].name\n长度 = models[9].name"}); await e.refresh_panel(m); assert "models[9]" in fresh(m)["error"]
        m = add(type="metric", config={"url": URL.removesuffix("/v1") + "/num", "fields": "值 = v | USD"}); await e.refresh_panel(m); await e.refresh_panel(e.store.row("panels", m["id"]))
        v = fresh(m); assert v["data"]["metrics"][0]["value"] == 5 and v["data"]["metrics"][0]["unit"] == "USD" and len(v["data"]["metrics"][0]["trend"]) == 2 and "history" not in v["data"]
        k = add(type="metric", config={"url": URL, "headers": "Authorization: Bearer {key:none-such}", "fields": "a=b"}); await e.refresh_panel(k); assert "密钥 none-such" in fresh(k)["error"]
        f = add(type="feed", config={"urls": URL.removesuffix("/v1") + "/rss\nhttp://127.0.0.1:9/x", "filter": "ai"}); await e.refresh_panel(f); v = fresh(f); assert [x["title"] for x in v["data"]["items"]] == ["AI 新闻"] and "没取到" in v["data"]["warning"]
        g = add(type="script", config={"script": "ga.visits"}); await e.refresh_panel(g); assert fresh(g)["data"]["metrics"][0]["value"] == 12
        b = add(type="script", config={"script": "ga.bad"}); await e.refresh_panel(b); assert "返回" in fresh(b)["error"]
        s = add(type="system", config={}); await e.refresh_panel(s); assert {"CPU", "内存"} <= {x["label"] for x in fresh(s)["data"]["metrics"]}
        assert list(e.model_servers()) == [URL.removesuffix("/v1")]
        s = add(type="system", config={"show": ["swap", "net", "battery", "top"], "hosts": URL.removesuffix("/v1") + "\nhttp://127.0.0.1:9"}); await e.refresh_panel(s); v = fresh(s)
        assert not v["error"], v["error"]
        assert [x["label"] for x in v["data"]["metrics"]] == ["交换内存", "下载", "上传", "电池"] and any(x["title"].startswith("glm") for x in v["data"]["items"]) and v["data"]["items"][-1]["state"] == "bad"
        for bad in ({"show": ["rm"]}, {"seconds": 1}, {"hosts": "studio:11434"}):
            with pytest.raises(ValueError): panels.validate("system", bad)
        t = e.save_schedule(None, dict(name="报", prompt='x [["## 今日要点"]]', project=None, assistant=None, model=None, kind="days", at="08:30", days=[1], every=None, allow=[], enabled=1))
        p = add(type="schedule", config={"schedule": t["id"]}); assert "还没有结果" in fresh(p)["data"]["markdown"]
        ses = e.start_schedule(t); await e.runs[ses["id"]].task; assert fresh(p)["data"]["markdown"] == "## 今日要点"
        e.store.q("DELETE FROM panels"); e.store.q("DELETE FROM schedules")
    run(go, tmp_path)


def test_server_dies_midway(tmp_path):
    async def go(e, sid):
        ev, _ = await turn(e, sid, "__die__")
        assert [x["text"] for x in ev if x["type"] == "notice"] == ["模型没有给出文字回复。"]      # 服务还在、内容也不长
        real, e.why_empty = e.why_empty, lambda m, size: real(m.model_copy(update={"api_base": "http://127.0.0.1:9/v1"}), size)
        (tmp_path / "big.txt").write_text("内容" * 9000)
        await turn(e, sid, call("read_file", path="big.txt"), "读完了")
        ev, _ = await turn(e, sid, "__die__")
        note = [x["text"] for x in ev if x["type"] == "notice"][-1]
        assert "中途断开" in note and "127.0.0.1:9" in note and "对话内容 1." in note and "新建一个对话" in note, note
        ev, _ = await turn(e, sid, "好"); assert ev[-1]["status"] == "ok"
    run(go, tmp_path)


def test_abilities(tmp_path):
    from pda import abilities
    config.init_home(); c = config.parse(with_films())
    got = lambda off=(): {x["name"]: x for g in abilities.listing(c, off)["groups"] for x in g["items"]}
    a = got(); assert a["读文件"]["mode"] == "auto" and a["写和改文件"]["mode"] == "ask" and "搜索服务" in a["搜索网络"]["broken"] and a["films"]["mode"] == "mixed" and a["films"]["who"] == ["拍片"]
    assert "写稿" not in a["执行命令"]["who"] and a["读文件"]["who"] == [] and not got({"write_file"})["写和改文件"]["on"]
    names = {f.__name__ for f in tools.file_tools(None, None) + tools.shell_tools(None, c.shell) + tools.web_tools(config.Search(provider="tavily"))}
    assert names == {n for _, _, ns, _ in abilities.BASIC for n in ns}              # 以后加了工具，这里会提醒补上说明
    c.permissions = {"edit_file": "deny", "*": "ask"}; c.search.provider = "searxng"; c.search.url = "http://x"; a = got()
    assert a["写和改文件"]["mode"] == "mixed" and not a["搜索网络"]["broken"] and a["films"]["mode"] == "ask"

    sk, py = config.HOME / "skills" / "week-report", config.HOME / "tools" / "zz_ab.py"
    sk.mkdir(parents=True); (sk / "SKILL.md").write_text("---\nname: week-report\ndescription: 做周报\n---\n正文"); py.write_text('def zz_hi() -> str:\n    """打招呼"""\n    return "hi"\n')
    async def go(e, sid):
        async def sent(): ev, _ = await turn(e, sid, call("list_skills"), "好"); return {t["function"]["name"] for t in fake_llm.requests[-1]["tools"]}, json.dumps(results(ev), ensure_ascii=False)
        n, body = await sent(); assert {"write_file", "edit_file", "zz_hi", "load_skill"} <= n and "week-report" in body
        for id in ("write_file", "tool:zz_hi", "skill:week-report"): e.switch(id, False)
        n, body = await sent(); assert "read_file" in n and not {"write_file", "edit_file", "zz_hi"} & n and "week-report" not in body       # 关掉的真的不给模型
        e.switch("write_file", True); n, _ = await sent(); assert {"write_file", "edit_file"} <= n and "zz_hi" not in n
        for id in ("tool:zz_hi", "skill:week-report"): e.switch(id, True)
    try: run(go, tmp_path)
    finally: import shutil; shutil.rmtree(sk); py.unlink()


def test_redo(tmp_path):
    sent = lambda: json.dumps(fake_llm.requests[-1]["messages"], ensure_ascii=False)
    async def again(e, sid, seq, text):
        await e.redo(sid, seq, text); await e.runs[sid].task
    async def go(e, sid):
        users = lambda: [x for x in e.store.events(sid) if x["type"] == "user"]
        for t in ("甲", "乙", "丙"): await turn(e, sid, f"答{t}")
        a, b, c = users(); assert a["inv"] and a["inv"] != b["inv"] and e.store.session(sid)["title"].startswith("做事")
        await again(e, sid, c["seq"], '换个问法 [["新丙"]]'); s = sent()                       # 重试最后一条
        assert "答甲" in s and "答乙" in s and "答丙" not in s and "换个问法" in s and [x["text"][:4] for x in users()] == ["做事 [", "做事 [", "换个问法"]
        for x in users(): e.store.set_event(x["seq"], inv="")                                  # 以前的对话没记编号
        await again(e, sid, users()[1]["seq"], '改乙 [["新乙"]]'); s = sent()                  # 改中间一条，后面的都不算
        assert "答甲" in s and not any(x in s for x in ("答乙", "新丙", "换个问法")) and len(users()) == 2
        await turn(e, sid, "接着"); s = sent(); assert "新乙" in s and "改乙" in s and "答乙" not in s and "换个问法" not in s
        await turn(e, sid, call("write_file", path="r.txt", content="1"), "写好", choices=[("once",)]); n = e.store.events(sid)
        await again(e, sid, users()[0]["seq"], '全新开始 [["好"]]'); s = sent()                # 从头来：文件和改动记录还在，标题跟着换
        assert "答甲" not in s and "接着" not in s and e.store.session(sid)["title"].startswith("全新开始") and (tmp_path / "r.txt").exists()
        ch = [x for x in e.store.events(sid) if x["type"] == "change"]; assert len(ch) == 1; e.revert(ch[0]["id"]); assert not (tmp_path / "r.txt").exists()
        e.send(sid, '停 [[{"name": "write_file", "args": {"path": "z.txt", "content": "1"}}]]')
        with pytest.raises(RuntimeError, match="还没做完"): await e.redo(sid, users()[0]["seq"], "x")
        await asyncio.sleep(.5); e.stop(sid); await asyncio.gather(e.runs[sid].task, return_exceptions=True)
        await again(e, sid, users()[-1]["seq"], '停完再来 [["行"]]'); s = sent(); assert "全新开始" in s and '停 [[' not in s
        with pytest.raises(RuntimeError, match="找不到"): await e.redo(sid, 99999, "x")
    run(go, tmp_path)


def test_notify(tmp_path):
    async def go(e, sid):
        got = []; e.notify = got.append
        await turn(e, sid, call("write_file", path="n.txt", content="1"), "写好了\n第二行", choices=[("once",)])
        assert [(x["kind"], x["body"]) for x in got] == [("wait", "写文件 n.txt"), ("done", "写好了 第二行")] and got[0]["title"].startswith("等你确认：做事") and got[0]["id"] == sid
        got.clear(); e.store.put("notify", {"wait": False, "done": False, "schedule": True}); await turn(e, sid, "好"); assert not got
        ws = e.store.new_session(tmp_path, "general", "local", title="简报", task="t1"); await turn(e, ws["id"], "今天三条"); assert [(x["title"], x["body"]) for x in got] == [("简报", "今天三条")]
        e.store.put("notify", {})
    run(go, tmp_path)


def test_voice(tmp_path, monkeypatch):
    import hashlib, io, tarfile, httpx
    from pda import voice
    async def go(e, sid):
        v = e.voice; assert not v.status()["ready"] and v.settings()["language"] == "auto"
        with pytest.raises(RuntimeError, match="识别模型"): v.start("chat")
        with pytest.raises(KeyError): v.feed("x", b"12")
        def pack(names):
            b = io.BytesIO()
            with tarfile.open(fileobj=b, mode="w:bz2") as t:
                for n in names: i = tarfile.TarInfo(n); i.size = 3; t.addfile(i, io.BytesIO(b"abc"))
            return b.getvalue()
        good = pack([voice.NAME + "/model.int8.onnx", voice.NAME + "/tokens.txt", "../../evil.txt", voice.NAME + "/x/../../tokens.txt", voice.NAME + "/README.md"])
        files = {voice.VAD: b"vad", voice.PACK: good}; real = httpx.AsyncClient
        monkeypatch.setattr(voice.httpx, "AsyncClient", lambda **k: real(transport=httpx.MockTransport(lambda q: httpx.Response(200, content=files[q.url.path.rsplit("/", 1)[-1]]))))
        monkeypatch.setattr(voice, "VAD_SUM", hashlib.sha256(b"vad").hexdigest())
        v.download(); await v.job; assert "被改过" in v.status()["error"] and not v.ready() and not list(voice.DIR.glob("*.part"))      # 核对不上就不用
        monkeypatch.setattr(voice, "PACK_SUM", hashlib.sha256(good).hexdigest())
        v.download(); await v.job; assert v.ready() and not v.status()["error"] and sorted(p.name for p in voice.DIR.iterdir()) == sorted(voice.FILES)
        monkeypatch.setattr(voice.httpx, "AsyncClient", real)
        e.send(sid, "你好", True); await e.runs[sid].task; assert "念出来" in json.dumps(fake_llm.requests[-1], ensure_ascii=False)
        await turn(e, sid, "好"); assert "念出来" not in json.dumps(fake_llm.requests[-1]["messages"][0], ensure_ascii=False)
    try: run(go, tmp_path)
    finally: import shutil; shutil.rmtree(voice.DIR, ignore_errors=True)


def test_allow_all_web(tmp_path):
    async def go(e, sid):
        asks = lambda ev: [x["detail"]["args"]["url"] for x in ev if x["type"] == "approval"]
        f = lambda u: call("fetch_url", url=u)
        ev, _ = await turn(e, sid, f("http://a.invalid/1"), f("http://b.invalid/2"), "好", choices=[("all",)]); assert asks(ev) == ["http://a.invalid/1"]
        ev, _ = await turn(e, sid, f("http://192.168.1.1/x"), f("http://nas.local/"), f("http://127.0.0.1:9/"), "好", choices=[("deny",)] * 3)
        assert len(asks(ev)) == 3 and not any(x["all_label"] for x in ev if x["type"] == "approval")           # 局域网和本机照旧问
        ev, _ = await turn(e, sid, call("write_file", path="q.txt", content="1"), "好", choices=[("deny",)]); assert any(x["type"] == "approval" for x in ev)
        g = e.store.new_session(tmp_path, "general", "local")["id"]; look = lambda ev: [x["detail"]["guess"] for x in ev if x["type"] == "approval"]
        ev, _ = await turn(e, g, f("http://made-up.invalid/"), "好", choices=[("deny",)]); assert look(ev) == [False]                      # 这里用户的话里就有（测试把步骤写在消息里）
        other = e.store.new_session(tmp_path, "general", "local")["id"]
        ev, _ = await turn(e, other, f("http://a.invalid/1"), "好", choices=[("deny",)]); assert asks(ev)            # 不带到别的对话
    run(go, tmp_path)


def test_search(tmp_path, monkeypatch):
    import httpx
    real, R, seen = httpx.AsyncClient, httpx.Response, []
    def ask(serve, provider="searxng", url="http://search:8888/"):
        monkeypatch.setattr(tools.httpx, "AsyncClient", lambda **k: real(transport=httpx.MockTransport(lambda q: (seen.append(q), serve)[1])))
        monkeypatch.setattr(tools, "get_key", lambda n: "k")
        try: return asyncio.run(tools.search(config.Search(provider=provider, url=url), "油价"))
        except ValueError as x: return str(x)
        finally: monkeypatch.setattr(tools.httpx, "AsyncClient", real)
    hit = {"title": "t", "url": "http://a", "content": None}
    assert ask(R(200, json={"results": [hit]}))["results"][0]["snippet"] == "" and str(seen[-1].url).startswith("http://search:8888/search?q=")
    ask(R(200, json={"results": []}), url="http://search:8888/search"); assert seen[-1].url.path == "/search"
    assert "- json" in ask(R(403)) and "太频繁" in ask(R(429)) and "不是搜索结果" in ask(R(200, text="<html>"))
    x = ask(R(200, json={"results": [], "unresponsive_engines": [["google", "CAPTCHA"]]})); assert "google CAPTCHA" in x and "不要猜网址" in x
    assert "密钥不对" in ask(R(401), "brave") and "没填" not in ask(R(401), "tavily")
    assert "没有服务在听" in asyncio.run(_fail(tools.search(config.Search(provider="searxng", url="http://127.0.0.1:9"), "x")))
    f = tools.web_tools(config.Search(provider="searxng", url="http://s"))[1]; assert "SearXNG" in f.__doc__ and f.__name__ == "web_search"
    page = '''<html><body><div id="urls"><article class="result result-default category-general"><a href="https://www.paultan.org/x" class="url_header" rel="noreferrer"><div class="url_wrapper"><span>paultan</span></div></a><h3><a href="https://www.paultan.org/x" rel="noreferrer"><span class="highlight">RON95</span> 油价 &amp; 更新</a></h3><p class="content">
        本周 <span class="highlight">RON97</span> 每升 …</p></article><article class="result result-images"><h3><a href="javascript:1">坏</a></h3></article>
        <article class="result"><h3><a href="http://b/">乙</a></h3><p class="content empty_element">This site did not provide any description.</p></article></div></body></html>'''
    def closed(q): return R(403) if "format" in q.url.params else R(200, text=page)                  # 默认只开网页格式
    monkeypatch.setattr(tools.httpx, "AsyncClient", lambda **k: real(transport=httpx.MockTransport(closed)))
    assert asyncio.run(tools.search(config.Search(provider="searxng", url="http://search:8888"), "油价"))["results"] == [{"title": "RON95 油价 & 更新", "url": "https://www.paultan.org/x", "snippet": "本周 RON97 每升 …"}, {"title": "乙", "url": "http://b/", "snippet": ""}]
    monkeypatch.setattr(tools.httpx, "AsyncClient", real); assert tools.searxng_page("") == []
    async def go(e, sid): await turn(e, sid, "好"); assert "没有联网搜索" in json.dumps(fake_llm.requests[-1]["messages"][0], ensure_ascii=False)
    run(go, tmp_path)


async def _fail(c):
    try: await c
    except ValueError as x: return str(x)
    raise AssertionError("应该失败")


def test_config_messages():
    def msg(text):
        try: config.parse(text)
        except Exception as e: return config.problems(e)
    base = (Path(config.__file__).parent / "default_config.yaml").read_text()
    assert "settings.yml" in msg(base.replace("  provider: none", "  provider: searxng\n  url: http://search:8888\n  formats:\n    - json"))
    assert "不认识「search.urll」" in msg(base.replace("  provider: none", "  provider: none\n  urll: x")) and "填得不对" in msg(base.replace("provider: none", "provider: google"))


def test_logs_clean(tmp_path, monkeypatch):
    from pda import logs
    bad = ["sk-abcdefghijklmnop1234", "tvly-ABCDEFGHIJKLMN", "abc.def.ghi12345", "s3cr3tvalue9", "MIIEvQIBADAN"]
    dirty = f'Authorization: Bearer {bad[2]} key {bad[0]} {bad[1]} http://127.0.0.1:1/?token={bad[3]}&x=1 {{"api_key": "{bad[3]}"}} -----BEGIN PRIVATE KEY-----\\n{bad[4]}'
    c = logs.clean(dirty); assert not any(x in c for x in bad) and "x=1" in c and "http://127.0.0.1:1/" in c
    assert logs.clean("上下文 32768 token，工具 fetch_url 没成功：404") == "上下文 32768 token，工具 fetch_url 没成功：404"
    monkeypatch.setattr(logs, "DIR", tmp_path); assert logs.tail("engine") == ""
    (tmp_path / "engine.log.1").write_text("旧1\n旧2\n"); (tmp_path / "engine.log").write_text("新\n"); assert logs.tail("engine") == "旧1\n旧2\n新\n" and logs.tail("engine", 8) .endswith("新\n") and "旧1" not in logs.tail("engine", 8)


def test_dirs(tmp_path):
    from fastapi.testclient import TestClient
    from pda.server import create_app
    for n in ("b", "A", ".hid", "X.app"): (tmp_path / n).mkdir()
    (tmp_path / "f.txt").write_text("x")
    with TestClient(create_app("t"), base_url="http://127.0.0.1:1") as c:
        assert c.get("/api/dirs").status_code in (401, 403) and c.get("/api/logs/engine").status_code in (401, 403)
        c.get("/?token=t"); g = lambda p: c.get("/api/dirs", params={"path": p})
        r = g(str(tmp_path)).json(); assert r["dirs"] == ["A", "b"] and r["parent"] == str(tmp_path.parent) and g("/").json()["parent"] is None and g("~").json()["path"] == r["home"]
        assert g("rel").status_code == 400 and g(str(tmp_path / "f.txt")).status_code == 404 and c.get("/api/logs/..").status_code in (400, 404)
        pr = c.post("/api/projects", json={"name": "甲", "workspace": str(tmp_path), "folders": []}).json(); hid = lambda: next(x["hidden"] for x in c.get("/api/projects").json() if x["id"] == pr["id"])
        assert hid() == 0 and c.put(f"/api/projects/{pr['id']}/hidden", json={"hidden": True}).status_code == 200 and hid() == 1
        c.put(f"/api/projects/{pr['id']}", json={"name": "乙", "workspace": str(tmp_path), "folders": []}); assert hid() == 1; c.delete(f"/api/projects/{pr['id']}")
        n = lambda name: c.post("/api/dirs", json={"path": str(tmp_path), "name": name}).status_code
        assert [n("新的"), n("新的"), n("../x"), n("..")] == [200, 409, 400, 400] and (tmp_path / "新的").is_dir()


def test_unreachable(tmp_path):
    root = URL.removesuffix("/v1")
    async def go(e, sid):
        assert set(await e.unreachable()) == {"off1", "off2"}                # 正常的和云端的都不在里面
    run(go, tmp_path, models=[{"id": "local", "name": "a", "model": "openai/fake", "api_base": URL}, {"id": "ol", "name": "b", "model": "ollama_chat/x", "api_base": root},
        {"id": "off1", "name": "c", "model": "openai/x", "api_base": "http://127.0.0.1:9/v1"}, {"id": "off2", "name": "d", "model": "ollama_chat/x", "api_base": "http://127.0.0.1:9"},
        {"id": "cloud", "name": "e", "model": "deepseek/x", "key": "k"}])


def test_model_server_kinds():
    import httpx
    from pda import panels
    assert {panels.server_root(b) for b in ("http://studio:8080", "http://studio:8080/", "http://studio:8080/v1", " http://studio:8080/v1/ ")} == {"http://studio:8080"}
    def probe(base, serve):
        async def go():
            async with httpx.AsyncClient(transport=httpx.MockTransport(serve)) as h: return (await panels.model_server(h, base, "MLX-LM"))[0]
        return asyncio.run(go())
    R = httpx.Response
    mlx = lambda health: lambda q: {"/health": R(health, json={}), "/v1/models": R(200, json={"data": [1, 2]})}.get(q.url.path, R(404))
    assert probe("http://studio:8080/v1", mlx(200)) == {"title": "MLX-LM", "note": "studio:8080", "state": "ok", "tip": "正常运行，2 个模型可用"} == probe("http://studio:8080", mlx(404))
    assert probe("http://studio:8080/v1", mlx(503))["state"] == "wait"
    assert probe("http://x:1", lambda q: R(404)) == {"title": "MLX-LM", "note": "x:1 · 没连上", "state": "bad", "tip": "没连上：地址不存在"}
    assert probe("http://studio.local:11434/v1", lambda q: R(200, json={"models": []}))["state"] == "idle"
    assert "看不懂" in probe("http://x", lambda q: R(200, text="<html>"))["tip"]


def test_market(monkeypatch):
    from pda import panels
    import httpx
    calls = []
    def serve(req):
        u = str(req.url); calls.append(u)
        if "currency-api@latest" in u: return httpx.Response(200, json={"date": "2026-12-29", "usd": {"myr": 4.0, "cny": 8.0, "xau": 1 / 3110.34768}})
        if "currency-api@2026.12.28" in u: return httpx.Response(200, json={"date": "2026-12-28", "usd": {"myr": 5.0, "cny": 8.0, "xau": 1 / 3000}})
        if "BZ=F" in u or "BZ%3DF" in u: return httpx.Response(200, json={"chart": {"result": [{"timestamp": [1798300000, 1798400000], "indicators": {"quote": [{"close": [60, 63]}]}}]}})
        return httpx.Response(404)
    real = httpx.AsyncClient
    monkeypatch.setattr(panels.httpx, "AsyncClient", lambda **k: real(transport=httpx.MockTransport(serve), **k))
    run_ = lambda s, old=None: asyncio.run(panels.market({"symbols": s}, old))
    r = run_("USD/MYR\nCNY/MYR\nXAU/USD\nxau/myr/g\nBRENT\nWTI\nUSD/QQQ"); m = r["metrics"]
    assert [round(x["value"], 4) for x in m] == [4.0, 0.5, 3110.3477, 400.0, 63.0]
    assert round(m[0]["change"]) == -20 and round(m[4]["change"], 6) == 5 and m[3]["unit"] == "MYR/克" and "WTI" in r["warning"] and "QQQ" in r["warning"]
    n = len(calls); run_("USD/MYR", r); assert not any("2026.12.28" in u for u in calls[n:])          # 历史不重复取
    for bad in ("USD", "USD/MYR/g", "a b c/", "<x>/USD"):
        with pytest.raises(ValueError): panels.validate("market", {"symbols": bad})
    with pytest.raises(RuntimeError): run_("WTI")


def test_google_analytics(monkeypatch):
    import httpx
    from pda import panels
    found, errors = panels.scripts(); assert "google_analytics.sites" in found
    f = found["google_analytics.sites"]; g = f.__globals__
    with pytest.raises(RuntimeError, match="密钥文件"): f()
    g["KEY"].write_text("{}")
    with pytest.raises(RuntimeError, match="密钥文件不对"): f()
    g["KEY"].unlink()
    val = lambda *v: {"dimensionValues": [{"value": v[0]}] if len(v) > 1 else [], "metricValues": [{"value": str(v[-1])}]}
    def serve(q):
        u = str(q.url); assert q.headers["authorization"] == "Bearer T"
        if "accountSummaries" in u:
            if "pageToken" in u: return httpx.Response(200, json={"accountSummaries": [{"displayName": "B", "propertySummaries": [{"property": "properties/3", "displayName": "坏的"}]}]})
            return httpx.Response(200, json={"nextPageToken": "n", "accountSummaries": [{"displayName": "A", "propertySummaries": [{"property": "properties/1", "displayName": "小店|官网"}, {"property": "properties/2", "displayName": "空站"}]}, {"displayName": "空账号"}]})
        if "properties/3" in u: return httpx.Response(403, json={"error": {"message": "x"}})
        if "properties/2" in u: return httpx.Response(200, json={})
        if "Realtime" in u: return httpx.Response(200, json={"rows": [val(7)]})
        assert len(json.loads(q.content)["dateRanges"]) == 3
        return httpx.Response(200, json={"rows": [val("d30", 5678), val("today", 12), val("d7", 1234)]})
    real = httpx.Client
    monkeypatch.setitem(g, "_token", lambda: ("T", "a@b.c")); monkeypatch.setattr(httpx, "Client", lambda **k: real(transport=httpx.MockTransport(serve), **k))
    r = f(); assert [m["value"] for m in r["metrics"]] == [7, 12, 1234, 5678] and "坏的：没有权限" in r["warning"]
    rows = r["markdown"].split("\n"); assert rows[2] == "| [小店\\|官网](https://analytics.google.com/analytics/web/#/p1/reports/intelligenthome)（A） | 7 | 12 | 1,234 | 5,678 |" and "空站" in rows[3] and "| – | 0 | 0 | 0 |" in rows[3]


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


def test_model_spelling():
    M = lambda **k: config.Model(**{"id": "a", "name": "A", "model": "openai/x", **k})
    with pytest.raises(ValueError, match="openai/gemma3:e4b"): M(model="gemma3:e4b")
    assert M(model="gemma3:e4b", api_base="http://studio:8080/v1").model == "openai/gemma3:e4b" and M(model="q:8b", api_base="http://studio:11434").model == "ollama_chat/q:8b"
    assert M(model="mlx-community/Qwen2.5-14B-Instruct-4bit", api_base="http://s:22434/v1").model == "openai/mlx-community/Qwen2.5-14B-Instruct-4bit"
    assert M(model="hf.co/a/b:Q4", api_base="http://studio:11434").model == "ollama_chat/hf.co/a/b:Q4" and M(model="deepseek/x", api_base="https://a.com").model == "deepseek/x"
    config.init_home(); old = config.CONFIG.read_text(); config.CONFIG.write_text("models: [")
    c, err = config.load_or_default(); assert c.models and err; e = Engine(); assert e.cfg_error; config.CONFIG.write_text(old); assert config.load_or_default()[1] == ""
    with pytest.raises(ValueError, match="http://"): M(api_base="studio:8080")
    assert M(api_base="http://studio:8080").api_base == "http://studio:8080/v1" and M(api_base="http://studio:8080/x").api_base == "http://studio:8080/x"
    assert M(model="ollama_chat/q", api_base="http://studio:11434").api_base == "http://studio:11434"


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
    good = with_films(); c = config.parse(good)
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
        put = lambda path, text, v="": c.put("/api/fs/write", json={"root": str(d), "path": path, "text": text, "version": v}); v = get("read", path="a.md").json()["version"]
        v2 = put("a.md", "# 改了\n", v).json()["version"]; assert (d / "a.md").read_text("utf-8") == "# 改了\n" and v2 == get("read", path="a.md").json()["version"] != v
        (d / "a.md").write_bytes(b"x\r\ny\r\n"); assert put("a.md", "mine", v2).json() == {"conflict": True} and (d / "a.md").read_bytes() == b"x\r\ny\r\n"      # 别处改过，不盖掉
        put("a.md", "x\nz\n"); assert (d / "a.md").read_bytes() == b"x\r\nz\r\n"; (d / "a.md").write_text("# hi")      # 保留 Windows 换行
        assert [put(x, "y").status_code for x in ("b.bin", "p.svg", "sub", "gone", "../x", "esc/hosts")] == [400] * 6 and put("a.md", "字" * 400_000).status_code == 400
        assert c.post("/api/fs/clear-scratch", json={"text": str(d)}).status_code == 400
        tools.Roots(d).prepare_scratch(); assert c.post("/api/fs/clear-scratch", json={"text": str(d)}).status_code == 200 and not (d / ".tmp").exists()
        assert "订阅地址" in c.post("/api/panels", json={"type": "feed", "title": "a", "config": {"urls": ""}}).json()["detail"]
        td = c.post("/api/panels", json={"type": "todo", "title": "待办"}).json(); fr = lambda: [x["frost"] for x in c.get("/api/panels").json()]; c.put("/api/panel-frost", json={"on": True, "id": td["id"]}); assert sum(fr()) == 1; c.put("/api/panel-frost", json={"on": True}); assert all(fr()); c.put("/api/panel-frost", json={"on": False}); assert not any(fr()) and c.put("/api/panel-frost", json={"on": True, "id": "x"}).status_code == 404; put = lambda v: c.put(f"/api/panels/{td['id']}/color", json={"color": v}).status_code; assert [put(v) for v in ("blue", "#12ab9f", "", "red;x", "#12", "url(x)", "#a1b2c3")] == [200, 200, 200, 400, 400, 400, 200]; assert c.put(f"/api/panels/{td['id']}", json={"type": "todo", "title": "待办"}).json()["color"] == "#a1b2c3"; c.put(f"/api/panels/{td['id']}/todos", json={"todos": [{"id": 1, "text": "买菜"}]})
        assert c.get("/api/panels").json()[0]["data"]["todos"][0]["text"] == "买菜"
        c.put(f"/api/panels/{td['id']}", json={"type": "todo", "title": "改名"}); assert c.get("/api/panels").json()[0]["data"]["todos"]
        assert c.delete(f"/api/panels/{td['id']}").status_code == 200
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


def test_skill_repo(tmp_path):
    """仓库：找技能、修小毛病、挡住越界路径、更新和本地改动、卸载不直接删；装好后助手能读附件、不能改。"""
    import io, tarfile
    from pda import hub
    src = tmp_path / "repo"; a = src / "skills/a-dir"; (a / "scripts").mkdir(parents=True); (a / "guide").mkdir()
    (a / "SKILL.md").write_text("---\nname: hub-one\ndescription: " + "长" * 1100 + "\nallowed-tools: [Bash, Read]\n---\n正文甲")
    (a / "guide/more.md").write_text("附件内容"); (a / "scripts/go.sh").write_text("echo 跑起来了"); (src / "skills/bad").mkdir(); (src / "skills/bad/SKILL.md").write_text("没有开头")
    os.symlink("/etc/hosts", a / "link.txt")
    for bad in ("随便", "a/..", "https://evil.com/a/b", "https://github.com/a/b/tree/main/../x", str(tmp_path / "nope")):
        with pytest.raises(ValueError): hub.parse(bad)
    assert hub.parse("https://github.com/o/r/tree/main/skills/x")["name"] == "o/r@main/skills/x"

    async def go(e, sid):
        h = e.hub; id = h.add(str(src)); await h.jobs[id]
        s, = h.listing()["skills"]; assert s["name"] == "hub-one" and s["state"] == "" and h.view(id, s["path"])["code"] == ["scripts/go.sh"]
        await h.install(id, s["path"]); d = config.HOME / "skills/hub-one"
        assert not (d / "link.txt").exists() and "正文甲" in (d / "SKILL.md").read_text() and h.listing()["skills"][0]["state"] == "installed"
        ev, asked = await turn(e, sid, call("load_skill", skill_name="hub-one"), call("read_file", path=str(d / "guide/more.md")), call("write_file", path=str(d / "SKILL.md"), content="x"), "完", choices=[("once",)] * 3)
        text = json.dumps(results(ev), ensure_ascii=False); assert "正文甲" in text and "附件内容" in text and "只读" in text
        assert "run_skill_script" not in {t["function"]["name"] for t in fake_llm.requests[-1]["tools"]} and str(d.parent) in json.dumps(fake_llm.requests[-1]["messages"], ensure_ascii=False)
        (a / "guide/more.md").write_text("新内容"); h.fetch(id); await h.jobs[id]; assert h.listing()["skills"][0]["state"] == "update"
        (d / "mine.txt").write_text("我加的")
        with pytest.raises(FileExistsError): await h.install(id, s["path"])
        await h.install(id, s["path"], True); assert (d / "guide/more.md").read_text() == "新内容" and any(p.name.startswith("hub-one-") and (p / "mine.txt").exists() for p in hub.GONE.iterdir())
        await h.uninstall("hub-one"); assert not d.exists() and h.listing()["skills"][0]["state"] == ""
        for n in ("..", "../x", "没有"):
            with pytest.raises(KeyError): await h.uninstall(n)

        r = {**hub.parse("o/r"), "fetched": 0, "error": ""}; e.store.put("skill_repos", [r]); buf = io.BytesIO()       # 恶意压缩包
        with tarfile.open(fileobj=buf, mode="w:gz") as t:
            def put(name, data=b"x", **k):
                m = tarfile.TarInfo(name); m.size = len(data); [setattr(m, *kv) for kv in k.items()]; t.addfile(m, io.BytesIO(data))
            put("r-1/evil/SKILL.md", "---\nname: hub-evil\ndescription: 坏的\n---\n".encode()); put("r-1/evil/../../../../out.txt"); put("/abs/evil/x"); put("r-1/evil/ln", b"", type=tarfile.SYMTYPE, linkname="/etc/passwd")
        h.file(r["id"], ".tgz").write_bytes(buf.getvalue()); h.file(r["id"], ".json").write_text(json.dumps(h._index(r)))
        await h.install(r["id"], "evil"); assert [p.name for p in (config.HOME / "skills/hub-evil").rglob("*")] == ["SKILL.md"]
        await h.uninstall("hub-evil"); h.remove(r["id"]); assert not h.file(r["id"], ".tgz").exists() and not list(hub.DIR.glob("tmp-*"))
    run(go, tmp_path)


def test_dialog_sizes():
    from starlette.testclient import TestClient
    from pda.server import create_app
    config.init_home()
    with TestClient(create_app("tok"), base_url="http://127.0.0.1:1") as c:
        assert c.get("/?token=tok").status_code == 200
        put, now = lambda **b: c.put("/api/dialogs", json=b).status_code, lambda: c.get("/api/info").json()["dialogs"]
        assert put(id="dlg", w=900, h=600) == 200 and put(id="pick", w=700) == 200 and now() == {"dlg": {"w": 900, "h": 600}, "pick": {"w": 700}}
        assert put(id="dlg") == 200 and now() == {"pick": {"w": 700}} and put(id="../x", w=300) == 400 and put(id="dlg", w=5) == 400


def test_translations_complete():
    """界面上的中文都要有译文，占位符也要对得上。缺了就运行 python tests/words.py 看差哪些。"""
    import re, words
    from pda import lang
    for f in lang.DIR.glob("*.json"):
        assert words.missing(f.stem) == [], f.stem
        for k, v in json.loads(f.read_text(encoding="utf-8")).items():
            assert k == "_name" or set(re.findall(r"\{(\d+)", k)) == set(re.findall(r"\{(\d+)", v)), k


def test_switch_language():
    from starlette.testclient import TestClient
    from pda.server import create_app
    config.init_home()
    with TestClient(create_app("tok"), base_url="http://127.0.0.1:1") as c:
        assert c.get("/lang.js").status_code == 401 and c.get("/?token=tok").status_code == 200
        assert '<html lang="zh-CN">' in c.get("/").text and c.get("/lang.js").text == "window.DICT = {};\n" and [o["id"] for o in c.get("/api/lang").json()["options"]] == ["zh-CN", "en"]
        for bad in ("../x", "fr", ""): assert c.put("/api/lang", json={"id": bad}).status_code == 400
        assert c.put("/api/lang", json={"id": "en"}).status_code == 200 and '<html lang="en">' in c.get("/").text and '"保存": "Save"' in c.get("/lang.js").text
        c.put("/api/lang", json={"id": "zh-CN"})


def test_release_config(monkeypatch):
    """默认配置：能加载，只连本机，没有带着谁的个人设置。"""
    monkeypatch.syspath_prepend(str(Path(__file__).parents[1] / "pack"))
    import stage
    c = config.parse(stage.generic((Path(config.__file__).parent / "default_config.yaml").read_text("utf-8")))
    assert [a.id for a in c.assistants] == ["general", "code", "writer"] and not c.mcp and c.models[0].api_base == "http://127.0.0.1:11434"
    monkeypatch.setenv("PDA_PACKED", "1"); assert c.workspace_path() == Path.home() / "PDA"


@pytest.mark.skipif(sys.platform != "linux" or bool(tools.sandbox_problem()), reason="需要 Linux 和 bubblewrap")
def test_linux_sandbox(tmp_path, monkeypatch):
    """真的在沙箱里跑：只能写给的文件夹，读不到密钥和对话库，看不到外面的程序，断网有效。"""
    home = Path(tempfile.mkdtemp(dir=Path.home())); monkeypatch.setattr(Path, "home", lambda: home); config.init_home()      # 不能放 /tmp，那里本来就能写
    try:
        ws, ro, other = home / "ws", home / "ro", home / "other"
        for d in (ws, ro, other, home / ".ssh", ws / "locked"): d.mkdir()
        (home / ".ssh/id_x").write_text("TOPSECRET"); (config.HOME / "app.db-wal").write_text("CHATLOG"); (ro / "a").write_text("可读")
        roots = tools.Roots(ws, [{"path": str(ro), "readonly": True}, {"path": str(ws / "locked"), "readonly": True}])
        def sh(cmd, timeout=20, **k): return asyncio.run(tools.shell_tools(roots, config.Shell(timeout=timeout, **k))[0](cmd))
        assert sh("echo hi > a.txt && cat a.txt; pwd")["output"] == f"hi\n{ws}\n" and (ws / "a.txt").exists()
        for bad in (f"echo x > {other}/x", f"echo x > {ro}/x", "echo x > locked/x", "echo x > ~/x", f"rm {ro}/a"): assert sh(bad.replace("~", str(home)))["exit_code"], bad
        assert "可读" in sh(f"cat {ro}/a")["output"] and sh("echo t > /tmp/pda-sb-test && rm /tmp/pda-sb-test")["exit_code"] == 0
        seen = sh(f"cat {home}/.ssh/id_x; ls -A {home}/.ssh; cat {config.HOME}/app.db-wal")["output"]; assert "TOPSECRET" not in seen and "id_x" not in seen.split("No such file")[-1] and "CHATLOG" not in seen
        assert sh(f"ls /proc | grep -x {os.getpid()}")["exit_code"] and sh(f"ls /proc/*/root{other}")["exit_code"] == 0 and sh(f"for r in /proc/*/root; do echo x > $r{other}/y; done 2>/dev/null; ls {other}")["output"] == ""
        assert "error" in sh("sleep 30", timeout=1) and sh("(sleep 40 &) ; echo 完")["output"] == "完\n"
        assert sh("cat /proc/net/dev | wc -l", network=False)["output"].strip() == "3"
        assert sh(f"echo x > {other}/x", sandbox=False)["exit_code"] == 0
        monkeypatch.setattr(tools.shutil, "which", lambda n: None); tools._ready.clear()
        assert "apt install bubblewrap" in sh("echo 不该执行 > no.txt")["error"] and not (ws / "no.txt").exists()
    finally:
        [f.unlink() for f in config.HOME.glob("app.db*")]; tools._ready.clear(); import shutil; shutil.rmtree(home, ignore_errors=True)


@pytest.mark.skipif(sys.platform != "linux" or bool(tools.sandbox_problem()), reason="需要 Linux 和 bubblewrap")
def test_safe_mode(tmp_path, monkeypatch):
    """不联网、不改用户文件的命令不用问；出了这个范围才问，问之前什么都没动过。"""
    from pda import safe
    (tmp_path / "报表.csv").write_text("a,b\n1,2\n"); (tmp_path / ".env").write_text("K=TOPSECRET"); (tmp_path / "旧.txt").write_text("原样")
    out = Path(tempfile.mkdtemp()); (out / "私人").write_text("PRIVATE")
    async def go(e, sid):
        cmd = lambda c: call("run_command", command=c)
        ev, asked = await turn(e, sid, call("write_file", path=".tmp/a.py", content="import pandas as pd; d = pd.read_csv('报表.csv'); d.to_json('.tmp/d.json'); print(d.b.sum())"), cmd('"$DATA_PYTHON" .tmp/a.py && cat .tmp/d.json'), "完")
        assert asked == 0 and '{"a"' in results(ev)[1] and (tmp_path / ".tmp/d.json").exists()
        # 改用户的文件、联网：先试一次没成，再问；拒绝后原样
        for c in ("rm 旧.txt", "echo x > 旧.txt", "mv 旧.txt .tmp/", "ln 旧.txt .tmp/硬 && echo x > .tmp/硬", "ln -s ../旧.txt .tmp/软 && echo x > .tmp/软", "echo x > 新.txt", "echo x > /tmp/pda-x-y",
                  "\"$DATA_PYTHON\" -c 'import socket; socket.create_connection((\"127.0.0.1\", 9))'", "curl http://127.0.0.1:9", "ASK=1 ls", "npm install x --prefix .tmp"):
            ev, asked = await turn(e, sid, cmd(c), "完", choices=[("deny",)]); assert asked == 1, c
        ap = [x["detail"].get("why", "") for x in e.store.events(sid) if x["type"] == "approval"]; assert "安全模式" in ap[0] and not ap[-1]
        assert (tmp_path / "旧.txt").read_text() == "原样" and not (tmp_path / "新.txt").exists() and not Path("/tmp/pda-x-y").exists() and os.listdir(out) == ["私人"]
        # 看不到别的个人文件、密钥、对话记录
        ev, asked = await turn(e, sid, cmd(f"echo x > {out}/x; cat {out}/私人 .env {config.HOME}/config.yaml {config.HOME}/app.db {config.HOME}/app.db-wal 2>&1 | head -c 3000; ls {config.HOME}; ps ax | wc -l; echo"), "完"); r = results(ev)[0]
        assert asked == 0 and "TOPSECRET" not in r and "PRIVATE" not in r and "default_model" not in r and "SQLite" not in r and "app.db\n" not in r
        # 同意后按平常的方式跑；普通的失败不问
        ev, asked = await turn(e, sid, cmd("echo x > 新.txt"), cmd("cat 没有这个文件"), "完", choices=[("once",)]); assert asked == 1 and (tmp_path / "新.txt").exists() and "ASK=1" in json.dumps(fake_llm.requests[-1]["messages"][-1], ensure_ascii=False)
        # 检查没通过，就退回每次都问
        monkeypatch.setitem(safe._state, "why", "拦不住"); ev, asked = await turn(e, sid, cmd("date"), "完", choices=[("once",)]); assert asked == 1
    safe._state.clear(); run(go, tmp_path, shell={"safe": True}); safe._state.clear()


def test_place_plan(tmp_path):
    """只有「把 .tmp 里的成品放成新文件」才不问，其他一律回到原来的流程。"""
    from pda import place
    (tmp_path / ".tmp/d").mkdir(parents=True); (tmp_path / "已有").mkdir(); (tmp_path / "只读").mkdir(); r = tools.Roots(tmp_path, [{"path": str(tmp_path / "只读"), "readonly": True}])
    for f in (".tmp/a.html", ".tmp/b c.md", ".tmp/d/x", ".tmp/k.pem", ".tmp/run.command", "用户.txt", "已有/旧.html"): (tmp_path / f).write_text("1")
    (tmp_path / ".tmp/l").symlink_to("/etc/passwd"); (tmp_path / ".tmp/e").mkdir(); (tmp_path / ".tmp/e/l").symlink_to("/etc/passwd")
    f = lambda c, mine={}: place.plan(r, c, mine); T = tmp_path
    assert f(f"mv {T}/.tmp/a.html {T}/已有/a.html && ls -lh {T}/已有/") == [T / "已有/a.html"] and f("mkdir -p 新/里 && cp -r .tmp/d 新/里/ && ls 新") == [T / "新/里/d"]
    assert f("cd .tmp && mv 'b c.md' ../成品.md") == [T / "成品.md"] and f("cp 用户.txt 副本.txt") == [T / "副本.txt"] and f("ls -la") == [] and f("mkdir -p 只要文件夹") == []
    for c in ("mv .tmp/a.html 用户.txt", "mv -f .tmp/a.html 已有/旧.html", "mv 用户.txt 改名.txt", "rm 用户.txt", "mv .tmp/a.html /tmp/x", "mv .tmp/a.html ../x", "mv .tmp/a.html 只读/x", "mv .tmp/a.html 没有/", "mv .tmp/a.html $HOME/x", "mv .tmp/* 已有/", "cp .tmp/a.html x; rm x",
              "ls > x", "ls | sh", "ls & rm x", "mv .tmp/a.html .git/hooks/x", "mv .tmp/a.html .zshrc", "cp .tmp/l x", "cp -r .tmp/e x", "mv .tmp/k.pem x", "mv .tmp/run.command x.command", "mv .tmp/a.html CLAUDE.md", "mv .tmp/a.html package.json", "mv .tmp/a.html x && mv .tmp/d x", "cp /etc/passwd x", "mv --backup .tmp/a.html x", "mv .tmp/a.html x -f", "ls /etc", "touch x", "mv .tmp 已有/", "python3 .tmp/a.py", "mv '.tmp/a.html", "mv .tmp/a.html"): assert f(c) is None, c
    q = T / "已有/旧.html"; assert f("mv .tmp/a.html 已有/旧.html", {q: place.stamp(q)}) == [q]; s = place.stamp(q); q.write_text("用户改过"); assert f("mv .tmp/a.html 已有/旧.html", {q: s}) is None


@pytest.mark.skipif(sys.platform != "linux" or bool(tools.sandbox_problem()), reason="需要 Linux 和 bubblewrap")
def test_place_and_wide(tmp_path):
    from pda import safe
    (tmp_path / "旧.txt").write_text("原样"); (tmp_path / ".git/hooks").mkdir(parents=True); (tmp_path / ".env").write_text("K=TOPSECRET"); out = Path(tempfile.mkdtemp())
    async def go(e, sid):
        cmd = lambda c: call("run_command", command=c); w = lambda t: call("write_file", path=".tmp/s.html", content=t)
        ev, asked = await turn(e, sid, w("一"), cmd("mkdir -p 站 && mv .tmp/s.html 站/i.html && ls 站"), w("二"), cmd("mv .tmp/s.html 站/i.html"), "完"); assert asked == 0 and (tmp_path / "站/i.html").read_text() == "二"
        (tmp_path / "站/i.html").write_text("用户改的"); ev, asked = await turn(e, sid, w("三"), cmd("mv .tmp/s.html 站/i.html"), "完", choices=[("deny",)]); assert asked == 1 and (tmp_path / "站/i.html").read_text() == "用户改的"
        ap = [x for x in e.store.events(sid) if x["type"] == "approval"][-1]; assert ap["all_label"] == "本对话改文件的命令都不问" and ap["detail"]["scripts"][0]["data"]
        # 选了「都不问」：文件夹里随便改，出了范围照旧问
        ev, asked = await turn(e, sid, cmd("echo 新 > 旧.txt"), cmd("rm 旧.txt && echo ok"), "完", choices=[("all",)]); assert asked == 1 and not (tmp_path / "旧.txt").exists()
        # 出了范围：做不成，把原因交给模型，不打扰用户；明说要联网或加了 ASK=1 的才问
        for c in ("touch /etc/pda-x", "echo x > .git/hooks/pre-commit", "\"$DATA_PYTHON\" -c 'import socket; socket.create_connection((\"127.0.0.1\", 9))'"):
            ev, asked = await turn(e, sid, cmd(c), "完"); back = json.dumps(fake_llm.requests[-1]["messages"][-1], ensure_ascii=False); assert asked == 0 and "ASK=1" in back and not [x for x in ev if x["type"] == "tool_done"][0]["ok"], c
        for c in ("curl http://127.0.0.1:9", "ASK=1 touch /etc/pda-x"):
            ev, asked = await turn(e, sid, cmd(c), "完", choices=[("deny",)]); assert asked == 1, c
        ev, asked = await turn(e, sid, call("write_file", path="旧2.txt", content="1"), cmd("python3 -c 'import 没有这个模块'"), "完"); assert asked == 0 and "DATA_PYTHON" in json.dumps(fake_llm.requests[-1]["messages"][-1], ensure_ascii=False)
        # 重启后还算数；可以随时收回
        e.allowed.clear(); assert "cmd:files" in e.grants(sid) and e.status(sid)["grants"] == ["cmd:files"]; ev, asked = await turn(e, sid, cmd("echo 1 > 新3.txt"), "完"); assert asked == 0
        e.grant(sid, "cmd:files", off=True); e.allowed.clear(); ev, asked = await turn(e, sid, cmd("echo 2 > 新3.txt"), "完", choices=[("deny",)]); assert asked == 1; e.grant(sid, "cmd:files")
        ev, asked = await turn(e, sid, cmd(f"cat .env; echo x > {out}/x; true"), "完"); assert asked == 0 and "TOPSECRET" not in results(ev)[0] and not os.listdir(out) and not os.listdir(tmp_path / ".git/hooks")
        s2 = e.store.new_session(tmp_path, "general", "local")["id"]; ev, asked = await turn(e, s2, cmd("echo x > z.txt"), "完", choices=[("deny",)]); assert asked == 1      # 只对那个对话有效
    safe._state.clear(); run(go, tmp_path, shell={"safe": True}); safe._state.clear()


def test_safe_profile_mac(tmp_path):
    from pda import safe
    r = tools.Roots(tmp_path); p = safe.mac_profile(r, Path("/private/x"), [tmp_path / ".env"]).split("\n"); at = lambda t: next(i for i, l in enumerate(p) if l.startswith(t))
    assert at("(deny mach-lookup)") < at("(allow mach-lookup") and at("(deny file-write*)") < at(f'(allow file-write* (subpath "{tmp_path}/.tmp")') < at(f'(deny file-write* (literal "{tmp_path}/.tmp")')
    assert ".env" in p[-1] and ".env" in p[-2] and "(deny network*)" in "".join(p) and all(l.count("(") == l.count(")") for l in p)
    r = tools.Roots(tmp_path, [{"path": str(tmp_path / "ro"), "readonly": True}]); p = safe.mac_profile(r, Path("/private/x"), [tmp_path / ".env"], True).split("\n")
    assert at("(deny file-write*)") < at(f'(allow file-write* (subpath "{tmp_path}"))') < at(f'(deny file-write* (subpath "{tmp_path}/ro"))') < at(f'(deny file-write* (subpath "{tmp_path}/.git")') < at(f'(allow file-write* (subpath "{tmp_path}/.tmp")') and ".env" in p[-1] and '(regex #"/\\.git(/|$)")' in "".join(p)


def test_drop_samples(tmp_path, monkeypatch):
    from pda import engine
    keys = {}; monkeypatch.setattr(config, "get_key", lambda n, strict=False: keys.get(n))
    async def go(e, sid):
        raw = (Path(config.__file__).parent / "default_config.yaml").read_text("utf-8")
        block = "".join(f"  - id: {i}\n    name: {n}\n    model: {m}\n    key: {k}\n    context: {c}\n" for i, n, m, k, c in engine.SAMPLES); old = raw.replace("  # 其他模型在", block + "  # 其他模型在", 1)
        def again(text): config.CONFIG.write_text(text, "utf-8"); e.cfg = config.load(); e.store.put("samples_dropped", None); e.drop_samples(); return [m.id for m in e.cfg.models]
        assert again(old) == ["local"] and config.CONFIG.read_text("utf-8") == raw and config.CONFIG.with_suffix(".yaml.bak").read_text("utf-8") == old
        keys["gemini"] = "x"; assert again(old.replace("Claude Sonnet", "我的 Claude")) == ["local", "claude", "gemini"]
        e.store.put("last_model", "deepseek::deepseek-x"); assert "deepseek" in again(old); e.store.put("last_model", None)
        config.CONFIG.write_text(old, "utf-8"); e.cfg = config.load(); e.drop_samples(); assert len(e.cfg.models) == 4      # 只清一次
        def boom(n, strict=False): raise OSError("锁着")
        monkeypatch.setattr(config, "get_key", boom); assert len(again(old)) == 4 and not e.store.get("samples_dropped")
        config.CONFIG.with_suffix(".yaml.bak").unlink()
    run(go, tmp_path)


def test_tools_on_demand(tmp_path):
    """先只带简短清单；模型要了才带完整的，之后一直带着。"""
    (tmp_path / "a.txt").write_text("内容在此")
    async def go(e, sid):
        names = lambda r: [t["function"]["name"] for t in r.get("tools", [])]
        size = lambda r: len(json.dumps(r, ensure_ascii=False))
        ev, _ = await turn(e, sid, "你好呀"); r = fake_llm.requests[-1]; assert names(r) == ["open_tools"] and "读写文件" in json.dumps(r, ensure_ascii=False) and not any(x["type"] == "kit" for x in ev); small = size(r)
        n = len(fake_llm.requests); ev, _ = await turn(e, sid, call("open_tools", names=["basic"]), call("read_file", path="a.txt"), "完")
        got = fake_llm.requests[n:]; assert names(got[0]) == ["open_tools"] and "read_file" in names(got[1]) and "open_tools" not in names(got[1]) and "内容在此" in results(ev)[0]
        assert [x["type"] for x in ev if x["type"] in ("kit", "tool")] == ["kit", "tool"] and ev[-1]["steps"] == 1 and size(got[1]) > small * 2
        await turn(e, sid, "再聊"); assert "read_file" in names(fake_llm.requests[-1])                              # 之后一直带着
        # 没先要就直接用：替它带上，让它再来一次
        s = e.store.new_session(tmp_path, "general", "local")["id"]; ev, _ = await turn(e, s, call("read_file", path="a.txt"), call("read_file", path="a.txt"), "完"); assert "内容在此" in results(ev)[-1] and ev[-1]["status"] == "ok"
        # 名字写错会告诉它；以前就用过工具的旧对话直接带全；关掉工具就什么都不带；定时任务带全
        s = e.store.new_session(tmp_path, "general", "local")["id"]; await turn(e, s, call("open_tools", names=["x"]), "完"); assert "basic" in json.dumps(fake_llm.requests[-1]["messages"][-1], ensure_ascii=False) and names(fake_llm.requests[-1]) == ["open_tools"]
        s = e.store.new_session(tmp_path, "general", "local")["id"]; e.store.add_event(s, {"type": "tool", "id": "1", "name": "read_file", "args": {}}); await turn(e, s, "嗨"); assert "read_file" in names(fake_llm.requests[-1])
        s = e.store.new_session(tmp_path, "general", "local", tools=[])["id"]; await turn(e, s, "嗨"); assert not names(fake_llm.requests[-1])
        s = e.store.new_session(tmp_path, "general", "local", task="t")["id"]; await turn(e, s, "嗨"); assert "read_file" in names(fake_llm.requests[-1])
    run(go, tmp_path, tools_on_demand=True)


def test_slash_pick(tmp_path):
    async def go(e, sid):
        d = config.HOME / "skills/week-report"; d.mkdir(parents=True, exist_ok=True); (d / "SKILL.md").write_text("---\nname: week-report\ndescription: d\n---\n步骤在此")
        assert e.picked("/week-report 做一下") == {"week-report": "skills"} and e.picked("用 /week-report，谢谢") and not e.picked("看 /Users/week-report/a 和 a/week-report /nope /week-report/x")
        last = lambda: fake_llm.requests[-1]; names = lambda: [t["function"]["name"] for t in last().get("tools", [])]
        n = len(fake_llm.requests); ev, _ = await turn(e, sid, "好"); assert names() == ["open_tools"]
        e.send(sid, "/week-report 做周报"); await e.runs[sid].task
        me = json.dumps(last()["messages"][-1], ensure_ascii=False); assert "load_skill" in names() and "点名" in me and "week-report" in me
        assert [x["text"] for x in e.store.events(sid) if x["type"] == "user"][-1] == "/week-report 做周报"      # 界面上还是原话
        await turn(e, sid, "继续"); assert "load_skill" in names() and "点名" not in json.dumps(last()["messages"][-1], ensure_ascii=False)
        # 没勾选工具的对话，点了名也能用；关掉的不行
        s = e.store.new_session(tmp_path, "general", "local", tools=[])["id"]; e.send(s, "/week-report"); await e.runs[s].task; assert "load_skill" in names() and "run_command" not in names()
        e.switch("skill:week-report", False); assert not e.picked("/week-report 做"); e.switch("skill:week-report", True)
        import shutil; shutil.rmtree(d)
    run(go, tmp_path, tools_on_demand=True)


def test_no_tools(tmp_path):
    """工具全关掉时，说明也只剩几句。"""
    async def go(e, sid):
        e.store.setup(sid, tools=[]); await turn(e, sid, "你好"); r = fake_llm.requests[-1]; sys_ = str(next(m["content"] for m in r["messages"] if m["role"] == "system"))
        assert not r.get("tools") and len(sys_) < 280 and str(tmp_path) not in sys_
        e.store.q("UPDATE sessions SET assistant='chat', tools=NULL WHERE id=?", sid); await turn(e, sid, "接着聊"); assert "read_file" in str(fake_llm.requests[-1]["tools"])      # 助手已经没有了，用默认的
    run(go, tmp_path)


def test_doctypes():
    """两种 Mac 应用登记的文件类型要一样。"""
    r = Path(config.__file__).parents[1] / "pack"; a = json.loads((r / "doctypes.json").read_text("utf-8")); b = yaml.safe_load((r / "builder.yml").read_text("utf-8"))["mac"]["extendInfo"]
    assert all(b[k] == v for k, v in a.items()) and all(t["LSHandlerRank"] == "Alternate" for t in a["CFBundleDocumentTypes"])
    import plistlib; assert plistlib.loads(plistlib.dumps(a)) == a


ORG = {"name": "小公司", "chief": {"duty": "管事", "tools": ["files"]}, "teams": [
    {"name": "调研组", "duty": "查", "members": [{"name": "甲", "duty": "找资料", "tools": ["files", "shell"]}, {"name": "乙", "tools": ["files"]}]},
    {"name": "分析组", "lead": {"duty": "分", "tools": []}, "members": [{"name": "丙", "tools": ["files"]}]},
    {"name": "内勤", "members": [{"name": "丁", "tools": ["files"], "local": True, "model": "cloud"}]}]}


def script(*steps):
    return "做 [[" + json.dumps(list(steps), ensure_ascii=False)[1:-1] + "]]"


def test_org(tmp_path):
    from pda import org
    (tmp_path / "a.txt").write_text("甲看到的"); (tmp_path / "b.txt").write_text("旧")
    async def go(e, sid):
        org.save("co", org.Org.model_validate(ORG)); assert e.who("org:co").name == "小公司" and e.who("org:co/调研组/甲") and not e.who("org:co/没有/人") and not e.who("org:../x")
        with pytest.raises(ValueError): org.Org.model_validate({"name": "x", "teams": [{"name": "a", "members": [{"name": "b"}, {"name": "b"}]}]})
        J = lambda to, *steps, **k: {"to": to, "task": script(*steps), **k}
        s = e.store.new_session(tmp_path, "org:co", "local")["id"]; q = asyncio.Queue(); e.listeners[s] = {q}
        ev, asked = await turn(e, s, call("assign", jobs=[J("调研组/甲", call("read_file", path="a.txt"), "甲的结论"), J("乙", "乙的结论"), J("没有的人", "x")]), "总结")
        crew = [x for x in ev if x["type"] == "crew"]; done = {x["id"]: x for x in ev if x["type"] == "crew_done"}
        assert [c["who"] for c in crew] == ["调研组/甲", "调研组/乙"] and [done[c["id"]]["answer"] for c in crew] == ["甲的结论", "乙的结论"] and ev[-1]["status"] == "ok" and not any(x["type"] == "tool" for x in ev)
        back = json.dumps(fake_llm.requests[-1]["messages"][-1], ensure_ascii=False); assert "甲的结论" in back and "没有这个人" in back
        kid = e.store.session(crew[0]["sid"]); assert kid["parent"] == s and kid["assistant"] == "org:co/调研组/甲"
        assert any(x["type"] == "crew_now" and x["name"] == "read_file" for x in [q.get_nowait() for _ in range(q.qsize())])
        u = e.store.usage(s); assert u["got"] == 100 and ev[-1]["got"] == 100 and e.store.usage(kid["id"])["got"] == 40       # 手下用的也算进来
        # 他只看到自己的任务；总管的名单里有所有人
        kreq = next(r for r in fake_llm.requests if "找资料" in json.dumps(r, ensure_ascii=False) and "调研组" in json.dumps(r["messages"][0], ensure_ascii=False) and "总管，用户只跟你说话" not in json.dumps(r, ensure_ascii=False)); assert "assign" not in str(kreq["tools"]) and "run_command" in str(kreq["tools"])
        # 接着改：同一个子对话，记得之前的过程
        ev, _ = await turn(e, s, call("assign", jobs=[J("甲", "改好了", id=crew[0]["id"])]), "完"); c = [x for x in ev if x["type"] == "crew"][0]; assert c["again"] and c["sid"] == kid["id"]
        # 有组长的团队：组长再派给组员，进度带着层级传上来
        ev, _ = await turn(e, s, call("assign", jobs=[J("分析组", call("assign", jobs=[J("丙", "丙的结论")]), "组长的结论")]), "完")
        a, b = [x for x in ev if x["type"] == "crew"]; assert a["who"] == "分析组" and b["who"] == "分析组/丙" and b["by"] == a["id"] and [x["answer"] for x in ev if x["type"] == "crew_done"] == ["丙的结论", "组长的结论"]
        # 只准本地模型的，选了云端就不开工
        ev, _ = await turn(e, s, call("assign", jobs=[J("丁", "看原文")]), "完"); assert not any(x["type"] == "crew" for x in ev) and "只能用本地模型" in json.dumps(fake_llm.requests[-1]["messages"][-1], ensure_ascii=False)
        # 要确认的在总管这里能看到、能答；改动也能在这里撤销；「都不问」对手下也算
        e.send(s, script(call("assign", jobs=[J("甲", call("write_file", path="b.txt", content="新"), call("write_file", path="b.txt", content="更新"), "写了")]), "完")); r = e.runs[s]
        for _ in range(400):
            await asyncio.sleep(.01)
            if e.asking(s): break
        assert e.state(s) == "waiting"; ap = [x for x in e.store.events(s) if x["type"] == "approval"][-1]; assert ap["who"] == "调研组/甲" and ap["sid"] != s and e.decide(ap["sid"], ap["id"], "session"); await r.task
        ev = e.store.events(s); assert (tmp_path / "b.txt").read_text() == "更新" and sum(x["type"] == "approval" for x in ev) == 1
        ch = [x for x in ev if x["type"] == "change"]; assert len(ch) == 2; e.revert(ch[1]["id"]); assert (tmp_path / "b.txt").read_text() == "新" and e.store.events(s)[-1]["type"] == "reverted"
        # 停掉总管，手下一起停
        e.grant(s, "write", off=True); e.send(s, script(call("assign", jobs=[J("甲", call("write_file", path="c.txt", content="1"), "完")]), "完")); r = e.runs[s]
        for _ in range(400):
            await asyncio.sleep(.01)
            if e.asking(s): break
        k = [x for x in e.store.events(s) if x["type"] == "crew"][-1]["sid"]; e.stop(s); await e.settle(s); assert not e.runs and {x["status"] for x in e.store.events(s) if x["type"] in ("done", "crew_done")[:2]} >= {"stopped"} and [x["type"] for x in e.store.events(k)][-1] == "done"
        # 删掉总管的对话，手下的也没了；架构删了是挪走
        n = len(e.store.sessions("WHERE parent=?", s)); assert n >= 5; await e.delete(s); assert not e.store.sessions("WHERE parent IS NOT NULL")
        org.remove("co"); assert not e.who("org:co") and list((config.HOME / "removed-orgs").glob("co-*.yaml"))
    run(go, tmp_path, models=[{"id": "local", "name": "x", "model": "openai/fake", "api_base": URL}, {"id": "cloud", "name": "云", "model": "openai/fake", "api_base": "https://example.com/v1", "key": "k"}])


def test_talk_while_working(tmp_path):
    """手下干活时能跟总管说话：他马上回，手下继续；做完自动叫他接着收尾。普通对话忙时先排队。"""
    from pda import org
    (tmp_path / "b.txt").write_text("旧")
    async def until(f):
        for _ in range(500):
            if f(): return
            await asyncio.sleep(.01)
        assert f()
    async def go(e, sid):
        org.save("co", org.Org.model_validate(ORG)); s = e.store.new_session(tmp_path, "org:co", "local")["id"]
        J = lambda to, *steps, **k: {"to": to, "task": script(*steps), **k}; ev = lambda *t: [x for x in e.store.events(s) if x["type"] in t]
        slow = lambda: J("甲", call("write_file", path="b.txt", content="新"), "甲做完了")
        # 甲卡在等确认；这时插话，总管回话后这次回复结束，甲还在
        e.send(s, script(call("assign", jobs=[slow()]), "正在做，甲在写 b.txt")); await until(lambda: e.asking(s)); e.say(s, "啥状态？")
        await until(lambda: s not in e.runs); back = json.dumps(fake_llm.requests[-1]["messages"][-1], ensure_ascii=False)
        assert "啥状态" in back and "still_working" in back and "write_file" in back and ev("aside")[0]["text"] == "啥状态？" and ev("done")[-1]["crew"] == 1 and ev("assistant")[-1]["text"].startswith("正在做")
        lv = {x["who"]: x for x in e.busy_people(s)}; assert e.busy_people("别的对话") == []; assert lv["org:co"]["state"] == "team" and lv["org:co/调研组/甲"]["state"] == "waiting" and "b.txt" in lv["org:co/调研组/甲"]["doing"]
        st = e.status(s); assert st["free"] and st["crew"] == 1 and e.state(s) == "waiting" and len(e.asking(s)) == 1
        with pytest.raises(RuntimeError): await e.redo(s, 1, "x")
        # 他空着，可以直接再聊一轮；同意后甲做完，自动接着收尾，不冒充用户说的话
        e.say(s, script("在的")); await until(lambda: s not in e.runs)
        n = len(ev("user")); ap = ev("approval")[-1]; e.decide(ap["sid"], ap["id"], "once"); await until(lambda: ev("back") and not e.runs)
        last = json.dumps(fake_llm.requests[-1]["messages"], ensure_ascii=False); assert "甲做完了" in last and "系统消息" in last and len(ev("user")) == n and ev("back")[-1]["who"] == "调研组/甲" and e.state(s) == "idle" and ev("done")[-1]["crew"] == 0
        lv = {x["who"]: x for x in e.busy_people(s)}; assert lv["org:co"]["state"] == lv["org:co/调研组/甲"]["state"] == "ok" and lv["org:co/调研组/甲"]["ago"] < 5 and len(lv) == 2
        # 回话之后接着等（空的 jobs），在同一次回复里拿到结果
        (tmp_path / "b.txt").write_text("旧"); k = len(ev("back")); e.grant(s, "write", off=True); e.send(s, script(call("assign", jobs=[slow()]), call("assign", jobs=[]), "都好了")); await until(lambda: e.asking(s)); e.say(s, "快点"); await until(lambda: len(ev("aside")) == 2)
        ap = ev("approval")[-1]; e.decide(ap["sid"], ap["id"], "once"); await until(lambda: not e.runs); assert ev("assistant")[-1]["text"] == "都好了" and len(ev("back")) == k and "甲做完了" in json.dumps(fake_llm.requests[-1]["messages"][-1], ensure_ascii=False)
        # 空着时按停止：手下停掉，也不再叫总管
        (tmp_path / "b.txt").write_text("旧"); e.send(s, script(call("assign", jobs=[slow()]), "好")); await until(lambda: e.asking(s)); e.say(s, "?"); await until(lambda: s not in e.runs); e.stop(s); await e.settle(s); await asyncio.sleep(.05)
        assert e.state(s) == "idle" and not e.runs and len(ev("back")) == k and ev("crew_done")[-1]["status"] == "stopped"
        # 普通对话：忙时说的话排队，做完接着做；停掉的话不自动发
        e.send(sid, script(call("write_file", path="b.txt", content="1"), "好")); await until(lambda: e.asking(sid)); e.say(sid, "还有"); e.say(sid, "这个"); assert e.status(sid)["queue"] == ["还有", "这个"]
        e.decide(sid, e.asking(sid)[0], "deny"); await until(lambda: not e.runs); assert [x["text"] for x in e.store.events(sid) if x["type"] == "user"][-1] == "还有\n这个"
        n = len(e.store.events(sid)); e.send(sid, script(call("write_file", path="b.txt", content="1"), "好")); await until(lambda: e.asking(sid)); e.say(sid, "别发"); e.stop(sid); await e.settle(sid); await asyncio.sleep(.05); assert not e.runs and "别发" not in str(e.store.events(sid))
    run(go, tmp_path)


def test_usage(tmp_path):
    async def go(e, sid):
        await turn(e, sid, call("read_file", path="没有"), "完"); u = e.store.usage(sid)
        assert u["got"] == 40 and u["cached"] == 800 and u["sent"] > 2000 and u["last"] < u["sent"] and u["size"] and abs(sum(u["parts"].values()) - u["last"]) < 3 and e.store.events(sid)[-1]["sent"] == u["sent"] and e.status(sid)["usage"] == u
        await turn(e, sid, "再来"); assert e.store.usage(sid)["got"] == 60
    run(go, tmp_path)


def test_nvidia(tmp_path, monkeypatch):
    from pda import panels
    f = tmp_path / "nvidia-smi"; f.write_text("#!/bin/sh\necho '37, 8192, 24576'\n"); f.chmod(0o755); monkeypatch.setenv("PATH", f"{tmp_path}:{os.environ['PATH']}")
    if sys.platform == "darwin": return
    import inspect; fn = next(v for k, v in vars(panels).items() if inspect.isfunction(v) and '"gpu"' in inspect.getsource(v) and "nvidia" in inspect.getsource(v))
    r = fn(["gpu"])[0]
    assert {"label": "GPU", "value": 37, "unit": "% · 8.0 / 24 GB", "bar": 37.0} in r


def test_stray_install(tmp_path):
    """装包只能装进 .tmp；本来就是项目的文件夹、用户要建项目时不拦。"""
    r = tools.Roots(tmp_path); (tmp_path / "sub").mkdir(); f = lambda c: bool(tools.stray_install(r, c))
    for c in ("npm install pptxgenjs", "npm i -g pptxgenjs", "npm init -y && npm install x", "NODE_ENV=x npm --silent install x", f"cd {tmp_path} && npm i x", "cd .tmp && ls; cd .. && npm i x", "yarn add x", "pnpm add x", "python3 -m venv .venv", "$DATA_PYTHON -m venv env", "uv venv", "virtualenv v"): assert f(c), c
    for c in ("cd .tmp && npm install x", "npm --prefix .tmp install x", "npm list -g", "npm run build", "npx foo", "cd sub && npm init -y", "PROJECT=1 npm init -y", "python3 -m venv .tmp/v", "echo 'npm install x'", "grep -r npm install.md", "git commit -m 'npm install'"): assert not f(c), c
    (tmp_path / "package.json").write_text("{}"); assert not f("npm install x"); (tmp_path / "package.json").unlink()
    async def go(e, sid):
        ev, asked = await turn(e, sid, call("run_command", command="npm install pptxgenjs"), call("run_command", command="mkdir node_modules"), "完", choices=[("once",)])
        a, b = results(ev); assert asked == 1 and "没有执行" in a and (tmp_path / ".tmp/.gitignore").exists()
        assert "留下了 node_modules" in json.dumps(fake_llm.requests[-1]["messages"], ensure_ascii=False)
    run(go, tmp_path)


def test_edit_sources_text():
    """改配置只动相关的行，注释、别的模型都原样。"""
    from pda import sources as so
    raw = (Path(config.__file__).parent / "default_config.yaml").read_text("utf-8").replace("  # MLX-LM", "  - id: deepseek\n    name: DeepSeek\n    model: deepseek/deepseek-chat\n    key: deepseek\n  # MLX-LM", 1)
    new = so.add(raw, {"id": "x-1", "name": "我的: 接口 #1", "model": "openai/deepseek-ai/V3", "api_base": "https://a.com/v1", "key": "x-1", "context": 64000})
    c = so.check(raw, new, "x-1"); m = c.models[-1]; assert (m.name, m.model, m.key, m.context) == ("我的: 接口 #1", "openai/deepseek-ai/V3", "x-1", 64000)
    assert so.remove(new, "x-1") == raw
    e = so.edit(raw, "local", {"name": "新名", "model": "ollama_chat/q", "context": 8192, "key": "k1"}); m = so.check(raw, e, "local").models[0]
    assert (m.name, m.model, m.context, m.key) == ("新名", "ollama_chat/q", 8192, "k1") and "# 同时会作为 Ollama 的 num_ctx" in e
    e = so.edit(raw, "deepseek", {"key": None, "api_base": "http://h/v1"}); m = so.check(raw, e, "deepseek").models[1]; assert m.key is None and m.api_base == "http://h/v1"
    r = so.remove(raw, "local"); assert config.parse(r).default_model == "deepseek" and "local" not in [m.id for m in config.parse(r).models]
    late = raw.replace("default_model: local\n", "") + "\ndefault_model: local\n"; assert config.parse(so.remove(late, "local")).default_model == "deepseek"
    for odd in ("default_model: a\ndefault_assistant: g\nmodels: [{id: a, name: a, model: openai/x}]\nassistants: [{id: g, name: g, instruction: ''}]\n",):
        with pytest.raises(ValueError): so.add(odd, {"id": "z", "name": "z", "model": "openai/z"})
    tight = "models:\n- id: a\n  name: a\n  model: openai/x   # 说明\n  options: {extra: {k: 1}}\ndefault_model: a\ndefault_assistant: g\nassistants:\n- {id: g, name: g, instruction: ''}\n"
    t = so.add(tight, {"id": "b", "name": "b", "model": "openai/z"}); assert [m.id for m in so.check(tight, t, "b").models] == ["a", "b"] and "# 说明" in t


def test_source_api(monkeypatch):
    import httpx
    from starlette.testclient import TestClient
    from pda import discover
    from pda.server import create_app
    keys = {}; monkeypatch.setattr(config, "set_key", lambda n, v: keys.__setitem__(n, v) if v else keys.pop(n, None)); monkeypatch.setattr(config, "get_key", lambda n: keys.get(n)); monkeypatch.setattr(discover, "get_key", lambda n: keys.get(n))
    seen = []; real = discover.discover
    async def spy(m, secret=None): seen.append((m.api_base, secret)); return [{"name": "m1", "label": "m1", "tools": None, "context": None}]
    config.init_home(); raw = (Path(config.__file__).parent / "default_config.yaml").read_text("utf-8"); config.CONFIG.write_text(raw)
    with TestClient(create_app("tok"), base_url="http://127.0.0.1:1") as c:
        c.get("/?token=tok"); monkeypatch.setattr(discover, "discover", spy)
        new = {"name": "My API", "kind": "openai", "api_base": "api.x.com/v1/chat/completions", "key": " sk-one ", "model": "org/m1", "context": 64000, "use": True}
        id = c.post("/api/models", json=new).json()["id"]; text = config.CONFIG.read_text(); assert id == "my-api" and keys == {"my-api": "sk-one"} and "sk-one" not in text and "http://api.x.com/v1\n" in text and c.get("/api/info").json()["default_model"] == id
        g = c.get(f"/api/models/{id}").json(); assert g["has_key"] and g["model"] == "org/m1" and "sk-one" not in json.dumps(g)
        # 旧密钥只发给原来的地址
        c.post("/api/probe-models", json={**new, "key": "", "id": id, "api_base": "http://api.x.com/v1"}); c.post("/api/probe-models", json={**new, "key": "", "id": id, "api_base": "http://evil.com/v1"}); assert seen == [("http://api.x.com/v1", "sk-one"), ("http://evil.com/v1", "")]
        r = c.put(f"/api/models/{id}", json={**new, "key": "", "api_base": "http://evil.com/v1"}); assert r.status_code == 400 and "重新填" in r.json()["detail"]
        assert c.put(f"/api/models/{id}", json={**new, "key": "sk-two", "api_base": "https://y.com/v1", "name": "改名"}).status_code == 200 and keys == {"my-api": "sk-two"} and "https://y.com/v1" in config.CONFIG.read_text()
        assert c.post("/api/models", json={**new, "key": ""}).json()["id"] == "my-api-2" and c.post("/api/models", json={**new, "name": " "}).status_code == 400 and c.post("/api/models", json={**new, "kind": "bash"}).status_code == 400
        assert c.delete("/api/models/my-api-2").status_code == 200 and c.delete(f"/api/models/{id}").status_code == 200 and not keys and config.CONFIG.read_text() == raw and c.delete("/api/models/no").status_code == 404
        assert c.get("/api/info").json()["default_model"] == "local"


def test_stop_one_and_resume(tmp_path):
    """停掉一个人，总管马上知道、其他人继续；程序重启后，总管自动接着安排。"""
    from pda import org
    (tmp_path / "b.txt").write_text("旧"); (tmp_path / "a.txt").write_text("甲的")
    async def until(f):
        for _ in range(600):
            if f(): return
            await asyncio.sleep(.01)
        assert f()
    text = lambda x: json.dumps(x, ensure_ascii=False)
    async def go(e, sid):
        org.save("co", org.Org.model_validate(ORG)); s = e.store.new_session(tmp_path, "org:co", "local")["id"]
        J = lambda to, *steps, **k: {"to": to, "task": script(*steps), **k}; ev = lambda *t: [x for x in e.store.events(s) if x["type"] in t]; going = lambda: e.store.get("going", {})
        ask = lambda to, f: J(to, call("write_file", path=f, content="新"), to + "做完了"); kid = lambda who: [x for x in ev("crew") if x["who"].endswith(who)][-1]
        # 甲在等确认，乙在排队（本地模型一次一个）；停掉排队的乙，总管马上收到，甲不受影响
        e.send(s, script(call("assign", jobs=[ask("甲", "b.txt"), J("乙", "乙好了")]), call("assign", jobs=[]), "收尾")); await until(lambda: e.asking(s)); assert e.runs[s].waiting and s in going() and kid("乙")["sid"] not in e.runs
        n = len(fake_llm.requests); e.halt(kid("乙")["sid"]); await until(lambda: len(fake_llm.requests) > n); back = text(fake_llm.requests[-1]["messages"][-1])
        assert "用户手动停掉" in back and "still_working" in back and "不要原样再派" in back and e.asking(s) and ev("crew_done")[-1]["status"] == "stopped"
        ap = ev("approval")[-1]; e.decide(ap["sid"], ap["id"], "once"); await until(lambda: not e.runs); assert ev("assistant")[-1]["text"] == "收尾" and "甲做完了" in text(fake_llm.requests[-1]["messages"][-1]) and s not in going()
        # 总管已经回过话、空着：停掉唯一在干活的人，自动叫他重新安排
        (tmp_path / "b.txt").write_text("旧"); e.send(s, script(call("assign", jobs=[ask("甲", "b.txt")]), "好")); await until(lambda: e.asking(s)); e.say(s, "?"); await until(lambda: s not in e.runs)
        e.halt(kid("甲")["sid"]); await until(lambda: ev("back") and not e.runs); assert ev("back")[-1]["stopped"] == "调研组/甲" and not e.halted and (tmp_path / "b.txt").read_text() == "旧" and s not in going()
        # 语音里打断：总管在等人时什么都不停；正在说话时只停他自己，手下做完再叫他
        (tmp_path / "b.txt").write_text("旧"); e.send(s, script(call("assign", jobs=[ask("甲", "b.txt")]), "好")); await until(lambda: e.asking(s)); assert await e.hush(s) and s in e.runs
        e.say(s, script(call("read_file", path="a.txt"), "x")); await until(lambda: s not in e.runs); e.send(s, script(call("write_file", path="a.txt", content="1"), "x")); await until(lambda: len(e.asking(s)) == 2)
        assert not await e.hush(s) and s not in e.runs and len(e.asking(s)) == 1 and ev("done")[-1]["crew"] == 1; n = len(ev("back")); ap = [x for x in ev("approval") if x.get("sid")][-1]; e.decide(ap["sid"], ap["id"], "once"); await until(lambda: len(ev("back")) == n + 1 and not e.runs)
        assert (tmp_path / "b.txt").read_text() == "新" and (tmp_path / "a.txt").read_text() == "甲的"; (tmp_path / "b.txt").write_text("旧")
        # 停总管就是真的停，重启后不会再做
        e.send(s, script(call("assign", jobs=[ask("甲", "b.txt")]), "好")); await until(lambda: e.asking(s)); e.halt(s); await e.settle(s); assert s not in going()
        # 做到一半退出：甲卡在确认，丙在组长那里卡住，用户还排着一句话
        e.send(s, script(call("assign", jobs=[ask("甲", "b.txt"), J("分析组", call("assign", jobs=[J("丙", "丙好了")]), "组长好了")]), "好")); await until(lambda: e.asking(s)); await until(lambda: any(x["who"] == "分析组/丙" for x in ev("crew")[-2:])); lead = kid("分析组")
        e.runs[s].inbox.append("记得写测试"); e.keep(s, e.store.session(s)); old = len(ev("crew_done")); await e.close(); assert s in going() and len(ev("crew_done")) == old and ev("done")[-1]["status"] == "stopped"
        e2 = Engine(); n = len(fake_llm.requests)
        try:
            e2.resume(); assert going()[s]["tries"] == 1; await until(lambda: not e2.runs)
            r = fake_llm.requests[n]["messages"]; last = text(r[-1]); assert "程序刚才重启" in last and "调研组/甲" in last and "write_file b.txt" in last and "分析组/丙" in last and "记得写测试" in last and kid("甲")["id"] in last
            ids = {c["id"] for m in r for c in m.get("tool_calls") or []}; assert ids == {m["tool_call_id"] for m in r if m["role"] == "tool"}      # 断掉的调用不能留半截，否则模型服务会拒绝
            assert ev("resume")[0]["n"] == 2 and ev("aside")[-1]["text"] == "记得写测试" and {x["id"] for x in ev("crew")} == {x["id"] for x in ev("crew_done")} and {x["id"] for x in ev("approval")} == {x["id"] for x in ev("approval_done")} and s not in going() and e2.state(s) == "idle"
            # 总管只说「好的」、一件都没派：再提醒他一次，只提醒一次
            assert len(ev("resume")) == 2 and ev("resume")[-1]["n"] == 2 and "你没有安排" in text(fake_llm.requests[-1]["messages"][-1])
            # 上次重启后还没派完又断了：清单还在；派过的就划掉
            owed = [{"to": "调研组/甲", "id": kid("甲")["id"], "task": "x", "got_to": ""}, {"to": "分析组", "id": lead["id"], "task": "y", "got_to": "", "team": [{"to": "分析组/丙", "id": "zz"}], "team_done": []}]
            e2.store.put("going", {s: {"tries": 0, "at": time.time(), "inbox": [], "owed": owed, "told": True}}); m = len(fake_llm.requests); e2.resume(); assert e2.wreck[lead["sid"]]["cut"][0]["id"] == "zz" and len(going()[s]["owed"]) == 2; await until(lambda: not e2.runs); assert kid("甲")["id"] in text(fake_llm.requests[m]["messages"][-1])
            e2.store.put("going", {s: {"tries": 0, "at": time.time(), "inbox": [], "owed": owed}}); k = len(ev("resume")); e2.send(s, script(call("assign", jobs=[J("甲", "好了", id=kid("甲")["id"]), J("分析组", "好了")]), "都好了")); await until(lambda: not e2.runs); assert len(ev("resume")) == k and not going()
            # 用同样的 id 叫组长接着做，他会知道手下断在哪
            e2.send(s, script(call("assign", jobs=[J("分析组", "知道了", id=lead["id"])]), "好")); await until(lambda: not e2.runs); assert any("你手下断掉的活" in text(q) and "分析组/丙" in text(q) for q in fake_llm.requests[n + 1:]) and not e2.wreck.get(lead["sid"])
            # 连着两次一启动就断的、放了一天以上的，不再自动做
            for was in ({"tries": 2, "at": time.time(), "inbox": []}, {"tries": 0, "at": time.time() - 90000, "inbox": []}):
                e2.store.put("going", {s: was}); e2.resume(); assert not e2.runs and "没有自动接着做" in ev("notice")[-1]["text"] and not going()
        finally: await e2.close()
    run(go, tmp_path)


def test_customize_page(tmp_path):
    """CUSTOMIZE 里的例子要能直接用。"""
    import re, yaml
    from pathlib import Path
    from pda import config, org, panels, tools
    root = Path(__file__).parent.parent
    async def go(e, sid):
        for page in ("CUSTOMIZE.md", "CUSTOMIZE.en.md"):
            t = (root / page).read_text("utf-8"); blocks = re.findall(r"```(yaml|markdown|python)\n(.*?)```", t, re.S); assert len(blocks) == 5
            bot, skill, tool, panel, team = [b for _, b in blocks]
            cfg = yaml.safe_load((root / "pda/default_config.yaml").read_text("utf-8")); cfg["assistants"] += yaml.safe_load(bot); assert config.Config.model_validate(cfg).assistants[-1].id == "contracts"
            for rel, body in (("skills/weekly-report/SKILL.md", skill), ("tools/mine.py", tool), ("panels/mine.py", panel), ("orgs/launch.yaml", team)):
                p = config.HOME / rel; p.parent.mkdir(parents=True, exist_ok=True); p.write_text(body, "utf-8")
            bad = []; assert "weekly-report" in e.skill_names(bad.append) and "weekly-report" not in str(bad)
            fs, errors = tools.custom_tools(); f = next(x for x in fs if x.__name__ == "workdays_left"); assert not errors and f(2000, 1, 1) == {"days": 0}
            r = await panels.script({"script": "mine.today"}, None); assert "metrics" in r and "markdown" in r
            assert org.load("launch") and "launch" in org.everything()[0]
            for f in re.findall(r"`((?:pda|desktop|assets|pack)/[\w./-]+|make-app\.command)`", t): assert (root / f).exists(), f
            for a in re.findall(r"\]\(#([^)]+)\)", t): assert a in {re.sub(r"[^\w\s-]", "", h.lower()).replace(" ", "-") for h in re.findall(r"^## (.+)$", t, re.M)}, a
        for d in ("tools/mine.py", "panels/mine.py", "orgs/launch.yaml", "skills/weekly-report/SKILL.md"): (config.HOME / d).unlink()
        (config.HOME / "skills/weekly-report").rmdir()
    run(go, tmp_path)


def test_first_language(monkeypatch):
    """全新安装跟随系统语言，已经在用的不动。"""
    from pda import lang
    monkeypatch.setattr(sys, "platform", "linux"); [monkeypatch.delenv(k, raising=False) for k in ("LC_ALL", "LC_MESSAGES")]
    for v, want in (("en_US.UTF-8", "en"), ("zh_TW.UTF-8", "zh-CN"), ("de_DE.UTF-8", "en"), ("C.UTF-8", "zh-CN"), ("", "zh-CN")):
        monkeypatch.setenv("LANG", v); assert lang.system() == want
    monkeypatch.setattr(sys, "platform", "darwin"); import subprocess
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: type("R", (), {"stdout": '(\n    "zh-Hans-MY",\n    "en-MY"\n)\n'})()); assert lang.system() == "zh-CN"
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: type("R", (), {"stdout": '(\n    "en-MY",\n    "zh-Hans"\n)\n'})()); assert lang.system() == "en"
    old = lang.FILE.read_text() if lang.FILE.exists() else None
    lang.FILE.write_text("zh-CN"); lang.first(); assert lang.current() == "zh-CN"
    lang.FILE.unlink(); lang.first(); assert lang.current() == "en"; lang.FILE.write_text(old or "zh-CN")


def test_website_built():
    """docs/ 是用最新的模板生成的，两种语言互相指得到。"""
    import importlib.util, xml.etree.ElementTree as X
    root = Path(__file__).parents[1]; sp = importlib.util.spec_from_file_location("site_build", root / "site/build.py"); m = importlib.util.module_from_spec(sp); sp.loader.exec_module(m)
    for name, text in m.build().items():
        assert (root / "docs" / name).read_text("utf-8") == text, f"{name} 过期了，运行 python site/build.py"
        if name.endswith(".html"):
            assert "data-en" not in text and "<!--" not in text and text.count('rel="alternate"') == 3 and text.count('rel="canonical"') == 1
    X.fromstring((root / "docs/sitemap.xml").read_text("utf-8"))


PNG = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="


def test_images(tmp_path):
    from pda import images
    async def go(e, sid):
        pics = lambda req: [p["image_url"]["url"] for m in req["messages"] if isinstance(m["content"], list) for p in m["content"] if p["type"] == "image_url"]
        names = images.save(sid, [PNG]); assert images.find(sid, names[0]) and not images.find(sid, "../x") and not images.find("../" + sid, names[0])
        for bad in ("data:image/svg+xml;base64,PHN2Zz4=", "data:image/png;base64,aGk=", "https://a.com/x.png"):
            with pytest.raises(ValueError): images.save(sid, [bad])
        async def say(text, imgs=None):
            e.send(sid, text, images=imgs); await e.runs[sid].task; return fake_llm.requests[-1]
        assert pics(await say("", names)) == [PNG] and e.store.session(sid)["title"] == "图片"
        u = next(x for x in e.store.events(sid) if x["type"] == "user"); assert u["images"] == names
        assert pics(await say("接着说")) == [PNG]                       # 之后的消息还看得到
        await e.redo(sid, u["seq"], "换个说法"); await e.runs[sid].task      # 改文字重来，图片还在，后面的历史没了
        assert pics(fake_llm.requests[-1]) == [PNG] and len([m for m in fake_llm.requests[-1]["messages"] if m["role"] == "user"]) == 1
        e.blind.add("openai/fake"); r = await say("再说一句"); assert not pics(r) and images.BLIND in json.dumps(r, ensure_ascii=False)
        assert pics(await say("再试一张", names))                         # 新贴的还是会试
        e.blind.clear()
        for _ in range(images.KEEP): r = await say("又一张", names)
        assert len(pics(r)) == images.KEEP and images.GONE in json.dumps(r, ensure_ascii=False)
        assert e.store.usage(sid)["parts"]["history"] < 20_000            # 不把图片编码算成字数
        e.store.q("UPDATE sessions SET model=? WHERE id=?", "local::fake-big", sid); await say("还在吗")      # 换成看不了图的：报一次错，之后不再带旧图
        assert "看不了图片" in [x for x in e.store.events(sid) if x["type"] == "error"][-1]["text"]; r = await say("现在呢"); assert not pics(r) and e.store.events(sid)[-1]["type"] != "error"
        show = lambda n: config.Model(id="x", name="x", model="ollama_chat/" + n, api_base=URL[:-3]); assert await images.sees(show("gemma:2b")) is False and await images.sees(show("vl")) is True
        assert await images.sees(config.Model(id="x", name="x", model="openai/x", api_base=URL)) is None
        await e.delete(sid); assert not images.folder(sid).exists()
    run(go, tmp_path)


def test_find_sessions(tmp_path):
    from pda.store import Store
    s = Store(tmp_path / "t.db"); new = lambda t: s.new_session("/w", "a", "m", title=t)["id"]
    a, b, c, kid = new("周报模板"), new("别的"), new("空的"), new("周报 子任务"); s.q("UPDATE sessions SET parent=? WHERE id=?", a, kid)
    s.add_event(b, {"type": "user", "text": "帮我写 Weekly 周报，路径 C:\\\\tmp 完成 100%"}); s.add_event(b, {"type": "assistant", "text": "好的，下面是\n初稿"}); s.add_event(c, {"type": "tool", "name": "x", "text": "周报"})
    ids = lambda q: [x["id"] for x in s.find(q)]
    assert ids("周报") == [a, b] and set(ids("")) == {a, b, c}                    # 标题的在前；工具结果和子对话不算
    r = s.find("weekly 初稿")[0]; assert r["id"] == b and r["text"] and r["word"] in ("weekly", "初稿")      # 词可以分散在不同消息里
    assert ids("别的 初稿") == [b] and ids("100%") == [b] and ids("10_%") == [] and ids("C:\\\\tmp") == [b] and ids("assistant") == [] and ids("没有的") == []


def test_double_tap():
    import importlib.util
    spec = importlib.util.spec_from_file_location("hotkey", Path(__file__).parent.parent / "desktop/hotkey.py"); hk = importlib.util.module_from_spec(spec); spec.loader.exec_module(hk)
    C, S = hk.FLAGS["control"], 0x20000
    def hits(*steps):                     # (这样按着多少秒, 修饰键, 其间按了几次别的键)
        d, t, n, out = hk.Double(C), 0, 0, 0
        for secs, flags, keys in steps:
            n += keys
            for _ in range(round(secs / .02)): t += .02; out += d.feed(t, flags | 0x10000, n)      # 大写锁定开着也不影响
        return out
    tap, gap = (.1, C, 0), (.14, 0, 0)
    assert hits(tap, gap, tap, gap) == 1 and hits(tap, gap) == 0 and hits(tap, gap, tap, gap, tap, gap) == 1 and hits(*[tap, gap] * 4) == 2
    assert hits(tap, (.6, 0, 0), tap, gap) == 0 and hits((.5, C, 0), gap, tap, gap) == 0             # 隔太久、按住不放
    assert hits((.1, C, 1), gap, (.1, C, 1), gap) == 0 and hits(tap, (.14, 0, 1), tap, gap) == 0      # Ctrl+C 两次；中间打了字
    assert hits((.1, C | S, 0), gap, tap, gap) == 0


def test_mcp_edit():
    from pda import mcps
    base = (Path(config.__file__).parent / "default_config.yaml").read_text("utf-8"); use = lambda t, i: config.parse(t).get_assistant(i).tools
    a = mcps.apply(base, "notes", {"command": "npx", "args": ["-y", "a b"], "env": {"K": "{key:mcp-notes-K}", "多行": "x: #1"}}, ["general"], {"notes_get": "auto", "notes_set": "ask"}); c = config.parse(a)
    assert c.mcp["notes"].args == ["-y", "a b"] and c.mcp["notes"].env["多行"] == "x: #1" and "mcp:notes" in use(a, "general") and "mcp:notes" not in use(a, "code")
    assert c.permission("notes_get") == "auto" and c.permission("notes_set") == "ask" and "notes_set" not in a and "mcp-notes-K" in config.key_names(c)
    b = mcps.apply(a, "web2", {"url": "https://a.com/mcp", "sse": True}, ["code", "general"]); assert config.parse(b).mcp["web2"].sse and list(config.parse(b).mcp) == ["notes", "web2"]
    b = mcps.apply(b, "notes", {"url": "http://x/mcp"}, ["code"], {"notes_get": "ask"}); c = config.parse(b); assert c.mcp["notes"].url and not c.mcp["notes"].command and use(b, "code")[-1] == "mcp:notes" and "mcp:notes" not in use(b, "general") and c.permission("notes_get") == "ask"
    z = mcps.apply(mcps.apply(b, "notes", None), "web2", None); assert config.parse(z) == config.parse(base) and all(l in z for l in base.splitlines() if l.strip().startswith("#"))      # 全删掉后和原来一样，注释都在
    plain = yaml.safe_dump({**yaml.safe_load(base), "mcp": None}, allow_unicode=True, sort_keys=False).replace("mcp: null", "mcp:"); plain = plain.replace("mcp:\n", "")      # 没有 mcp 这一项，tools 一行一个
    y = mcps.apply(plain, "n", {"url": "http://x/mcp"}, ["writer"], {"n_a": "auto"}); assert use(y, "writer")[-1] == "mcp:n" and config.parse(mcps.apply(y, "n", None)) == config.parse(plain)
    with pytest.raises(ValueError): mcps.apply(base.replace("mcp: {}", "mcp: {a: {url: 'http://x'}}"), "b", {"url": "http://x"})
    cfg = config.parse(b)
    for bad in ("read", "web_x", "1a", "notes", "notes_2", "名字", "a b"):
        with pytest.raises(ValueError): mcps.check_name(cfg, bad)


def test_mcp_form(tmp_path, monkeypatch):
    from pda import mcps
    from pda.server import McpForm
    keys = {}; monkeypatch.setattr(config, "get_key", lambda n, strict=False: keys.get(n))
    py, srv = sys.executable, str(Path(__file__).parent / "mcp_server.py")
    async def go(e, sid):
        spec, sec = mcps.build(McpForm(command=f"{py} '{srv}'", vars=[{"name": "API_KEY", "value": "abc", "secret": True}, {"name": "MODE", "value": "x"}]), "demo", None)
        assert spec.env == {"API_KEY": "{key:mcp-demo-API_KEY}", "MODE": "x"} and sec == {"mcp-demo-API_KEY": "abc"}
        with pytest.raises(RuntimeError, match="还没填密钥"): config.resolve_mcp("demo", spec)
        real = config.resolve_mcp("demo", spec, sec); assert real.env["API_KEY"] == "abc" and spec.env["API_KEY"] != "abc"
        got = await e.mcp_try("demo", real); assert [t["name"] for t in got] == ["get_guide", "start_generation"] and got[0]["mode"] == "ask" and got[0]["tokens"] > 5 and not e.toolsets
        for cmd, why in (("npx-no-such", "没找到命令"), (f"{py} -c 'import sys; sys.exit(\"缺少参数\")'", "缺少参数")):
            with pytest.raises(RuntimeError, match=why): await e.mcp_try("demo", mcps.build(McpForm(command=cmd), "demo", None)[0])
        keys.update(sec); e.cfg.mcp["demo"] = spec; v = mcps.show(e.cfg, "demo")["vars"]; assert v[0] == {"name": "API_KEY", "value": "", "secret": True, "saved": True} and v[1]["value"] == "x"
        again = lambda **k: mcps.build(McpForm(kind="url", vars=[{"name": "Auth", "secret": True}], **k), "u", config.Mcp(url="https://a.com/mcp", headers={"Auth": "{key:mcp-u-Auth}"}))
        assert again(url="https://a.com/v2")[0].headers["Auth"] == "{key:mcp-u-Auth}"
        with pytest.raises(ValueError, match="地址改了"): again(url="https://b.com/mcp")
    run(go, tmp_path)
