"""在界面里添加、修改、删除 MCP 服务：改 config.yaml 里的 mcp、助手的 tools 和 permissions，只动相关的几行。"""
import json, re, shlex
from pathlib import Path

import httpx
import yaml

from . import config
from .sources import _last, _put, _root, _scalar

HARD = "配置文件里这一块的写法比较特别，没法自动改。请到「设置 → 配置文件」里手动改"
NAME = re.compile(r"[A-Za-z][A-Za-z0-9_-]{0,30}")
OWN = {"list", "read", "search", "write", "edit", "run", "web", "fetch", "load", "open"}      # 自带工具名的开头，撞上会套用它们的权限


def _cut(text, a, b):
    lines = text.splitlines()
    del lines[a:b + 1]
    return "\n".join(lines) + "\n"


def _dump(data, col) -> list[str]:
    return [" " * col + x for x in yaml.safe_dump(data, allow_unicode=True, sort_keys=False, default_flow_style=False, width=10 ** 6).splitlines()]


def _pairs(text, top):
    """顶层某一项下面的键值；没写、写成 {} 或空着时返回空。"""
    node = _root(text).get(top)
    if node is None or isinstance(node, yaml.ScalarNode) and not node.value:
        return []
    if not isinstance(node, yaml.MappingNode) or node.value and node.flow_style:
        raise ValueError(HARD)
    return node.value


def _set(text, top, name, value, first=False) -> str:
    """value 为 None 时删掉。first：加在最前面。"""
    pairs = _pairs(text, top)
    old = next(((k, v) for k, v in pairs if k.value == name), None)
    if old:
        at, col = old[0].start_mark.line, old[0].start_mark.column
        text = _cut(text, at, _last(old[1]))
        if value is not None:
            return _put(text, at, _dump({name: value}, col))
        if len(pairs) == 1:
            k = next(k for k, v in yaml.compose(text).value if k.value == top)
            i = k.end_mark.index + 1
            return text[:i] + " {}" + text[i:]
        return text
    if value is None:
        return text
    if pairs:
        return _put(text, pairs[0][0].start_mark.line if first else _last(pairs[-1][1]) + 1, _dump({name: value}, pairs[0][0].start_mark.column))
    if top not in _root(text):
        return text.rstrip("\n") + f"\n\n{top}:\n" + "\n".join(_dump({name: value}, 2)) + "\n"
    k, v = next((k, v) for k, v in yaml.compose(text).value if k.value == top)
    if isinstance(v, yaml.MappingNode):
        text = text[:v.start_mark.index].rstrip(" ") + text[v.end_mark.index:]
    return _put(text, k.start_mark.line + 1, _dump({name: value}, 2))


def _use(text, assistant, tool, on) -> str:
    seq = _root(text).get("assistants")
    if not isinstance(seq, yaml.SequenceNode):
        raise ValueError(HARD)
    a = next((a for a in seq.value if any(k.value == "id" and str(v.value) == assistant for k, v in a.value)), None)
    if a is None:
        return text
    node = next((v for k, v in a.value if k.value == "tools"), None)
    if node is None:
        return _put(text, _last(a) + 1, [f"{' ' * a.start_mark.column}tools: [{json.dumps(tool)}]"]) if on else text
    if not isinstance(node, yaml.SequenceNode):
        raise ValueError(HARD)
    now = [x.value for x in node.value]
    if (tool in now) == on:
        return text
    if node.flow_style:
        new = [*now, tool] if on else [x for x in now if x != tool]
        return text[:node.start_mark.index] + "[" + ", ".join(json.dumps(x, ensure_ascii=False) if ":" in x else _scalar(x) for x in new) + "]" + text[node.end_mark.index:]
    if on:
        return _put(text, _last(node) + 1, [f"{' ' * node.start_mark.column}- {json.dumps(tool)}"])
    if len(now) == 1:
        raise ValueError(HARD)
    return _cut(text, *(next((x.start_mark.line, x.end_mark.line) for x in node.value if x.value == tool)))


def apply(text, name, spec: dict | None, assistants=(), perms: dict | None = None) -> str:
    """spec 为 None 是删除。perms：工具全名 → auto / ask，只写和现在不一样的。"""
    before = config.parse(text)
    for a in before.assistants:
        text = _use(text, a.id, "mcp:" + name, spec is not None and a.id in assistants)
    text = _set(text, "mcp", name, spec)
    if spec is None:
        others = [o for o in before.mcp if o != name]
        for k in before.permissions:
            if k.startswith(name + "_") and not any(o.startswith(name + "_") and k.startswith(o + "_") for o in others):
                text = _set(text, "permissions", k, None)
    for k, v in (perms or {}).items():
        if config.parse(text).permission(k) != v:
            text = _set(text, "permissions", k, None)
            text = _set(text, "permissions", k, v, first=True)      # 第一条匹配的生效
    after = config.parse(text)
    if _rest(before, name) != _rest(after, name) or (name in after.mcp) != (spec is not None):
        raise ValueError(HARD)
    return text


def _rest(c: config.Config, name):
    """除了这个服务以外的全部配置：改完必须和原来一样。"""
    d = c.model_dump()
    d["mcp"].pop(name, None)
    for a in d["assistants"]:
        a["tools"] = [t for t in a["tools"] if t != "mcp:" + name]
    d["permissions"] = [(k, v) for k, v in d["permissions"].items() if not k.startswith(name + "_")]
    return d


def check_name(cfg: config.Config, name):
    if not NAME.fullmatch(name):
        raise ValueError("名字用英文字母开头，只能有字母、数字、- 和 _，最多 31 个字")
    if name in cfg.mcp:
        raise ValueError(f"已经有叫「{name}」的工具服务了")
    if name.split("_")[0].lower() in OWN:
        raise ValueError("这个名字和自带的工具太像，换一个，比如在前面加上服务商的名字")
    if clash := next((o for o in cfg.mcp if o.startswith(name + "_") or name.startswith(o + "_")), None):
        raise ValueError(f"和已有的「{clash}」太像，分不清工具是谁的，换一个名字")


def build(b, name, old: config.Mcp | None) -> tuple[config.Mcp, dict[str, str]]:
    """表单 → 配置里的一项，加上要存进钥匙串的密钥。"""
    if b.kind == "desktop":
        return config.Mcp(import_from="claude_desktop"), {}
    secrets, url = {}, b.url.strip()
    was = {} if not old else old.headers if b.kind == "url" else old.env
    moved = old and b.kind == "url" and config.site(old.url or "") != config.site(url)
    def rows():
        out = {}
        for r in b.vars:
            k, v = r.name.strip(), r.value.strip()
            if not k:
                if v:
                    raise ValueError("有一行只填了值，没填名字")
                continue
            if "\n" in k + v or "\r" in k + v:
                raise ValueError(f"「{k}」里不能有换行")
            if not r.secret:
                out[k] = v
            elif v:
                ref = f"mcp-{name}-" + re.sub(r"[^\w-]", "-", k)
                secrets[ref] = v; out[k] = "{key:%s}" % ref
            elif config.KEYREF.search(was.get(k, "")):
                if moved:
                    raise ValueError("地址改了，请重新填一次密钥，免得把旧密钥发到新地址")
                out[k] = was[k]
            else:
                raise ValueError(f"「{k}」还没填")
        return out
    if b.kind == "url":
        if not re.match(r"https?://[^/\s]+", url):
            raise ValueError("地址要以 http:// 或 https:// 开头")
        return config.Mcp(url=url, sse=b.sse, headers=rows()), secrets
    try:
        words = shlex.split(b.command)
    except ValueError:
        raise ValueError("启动命令里的引号没有成对")
    if not words:
        raise ValueError("请填启动命令")
    return config.Mcp(command=words[0], args=words[1:], env=rows()), secrets


def show(cfg: config.Config, name) -> dict:
    """配置里的一项 → 表单。密钥只说有没有。"""
    s = cfg.mcp[name]
    rows = s.headers if s.url else s.env
    def row(k, v):
        ref = config.KEYREF.fullmatch(v)
        return {"name": k, "value": "" if ref else v, "secret": bool(ref), "saved": bool(ref and config.get_key(ref[1]))}
    return {"name": name, "kind": "desktop" if s.import_from else "url" if s.url else "command", "command": shlex.join([s.command, *s.args]) if s.command else "", "url": s.url or "", "sse": s.sse,
            "vars": [row(k, v) for k, v in rows.items()], "assistants": [a.id for a in cfg.assistants if "mcp:" + name in a.tools]}


def desktop_names(cfg: config.Config) -> list[str]:
    try:
        names = json.loads(config.DESKTOP.read_text("utf-8")).get("mcpServers", {})
    except (OSError, ValueError, AttributeError):
        return []
    have = {n.lower() for n in cfg.mcp}
    return [n for n in names if NAME.fullmatch(n) and n.lower() not in have]


def why(x: BaseException, spec: config.Mcp, said="") -> str:
    """连不上的原因，说人话。said 是那个程序自己打印的最后几行。"""
    while isinstance(x, BaseExceptionGroup):
        x = x.exceptions[0]
    s, chain = str(x), x
    while chain:
        if isinstance(chain, FileNotFoundError) and spec.command:
            need = {"npx": "Node.js", "node": "Node.js", "uvx": "uv", "uv": "uv", "docker": "Docker"}.get(Path(spec.command).name)
            return f"没找到命令 {spec.command}，要先装 {need}" if need else f"没找到命令 {spec.command}，检查拼写，或者写完整路径"
        chain = chain.__cause__ or chain.__context__
    if isinstance(x, TimeoutError):
        s = "等太久没有反应"
    s = re.sub(r"(Failed to create MCP session: )+", "", s)
    if spec.command and s == "Connection closed":
        s = "程序一启动就退出了"
    said = "\n".join(list(dict.fromkeys(said.strip().splitlines()))[-6:])[-700:]      # 连不上会自动再试一次，同样的话会出现两遍
    return (s[:300] or type(x).__name__) + (f"\n{said}" if said else "")


async def probe(spec: config.Mcp) -> str:
    """网址连不上时自己再问一次，看状态码。那边的库只说「出错了」。"""
    if not spec.url:
        return ""
    hello = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "pda", "version": "1"}}}
    how = {"method": "GET"} if spec.sse else {"method": "POST", "json": hello}
    try:
        async with httpx.AsyncClient(timeout=10) as c, c.stream(url=spec.url, headers={"accept": "text/event-stream" if spec.sse else "application/json, text/event-stream", **spec.headers}, **how) as r:
            code = r.status_code
    except httpx.ConnectError:
        return "连不上这个地址，检查有没有写错、服务有没有开"
    except httpx.TimeoutException:
        return "等太久没有反应"
    except httpx.HTTPError:
        return ""
    if code in (401, 403):
        return "对方不让连（401 / 403）：密钥不对，或者它要网页登录授权，这种现在还不支持"
    if code in (404, 405):
        return "地址能连上，但不是 MCP 接口。检查一下路径，多半以 /mcp 结尾；以 /sse 结尾的要勾上「老式的 SSE 接口」"
    return f"对方返回了错误（HTTP {code}）" if code >= 300 else ""
