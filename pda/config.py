"""配置、密钥和数据目录。"""
import fnmatch, json, os, re
from pathlib import Path
from urllib.parse import urlparse
from typing import Any, Literal, Optional

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

HOME = Path(os.environ.get("PDA_HOME", Path.home() / ".pda")).expanduser()
REPO = Path(__file__).resolve().parents[1]
CONFIG = HOME / "config.yaml"
KEYREF = re.compile(r"\{key:([\w-]+)\}")             # 配置里引用钥匙串：{key:名字}
DESKTOP = Path.home() / "Library/Application Support/Claude/claude_desktop_config.json"
TOOL_GROUPS = {"files", "shell", "web", "skills", "custom"}


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


def known_kind(model: str) -> bool:
    """开头是不是 LiteLLM 认识的类型。mlx-community/… 这种是模型名自己带的斜杠，不算。"""
    kind, slash, _ = model.partition("/")
    if not slash or kind in ("openai", "ollama", "ollama_chat"):
        return bool(slash)
    import litellm
    return kind in {getattr(p, "value", p) for p in litellm.provider_list}


class Model(Strict):
    id: str = Field(pattern=r"^[\w.-]+$")
    name: str
    model: str
    api_base: Optional[str] = None
    key: Optional[str] = None
    context: int = Field(32768, ge=4096)
    options: dict[str, Any] = {}

    @model_validator(mode="after")
    def spelling(self):
        if self.api_base and not known_kind(self.model):       # 漏写类型：11434 是 Ollama 的端口，其余按 OpenAI 兼容接口
            self.model = ("ollama_chat/" if ":11434" in self.api_base else "openai/") + self.model
        kind, _, name = self.model.partition("/")
        if not kind or not name:
            raise ValueError(f"「{self.name}」的 model 要写成 类型/模型名。Ollama 写 ollama_chat/{self.model}，MLX-LM 等 OpenAI 兼容接口写 openai/{self.model}")
        if self.api_base:
            u = urlparse(self.api_base)
            if u.scheme not in ("http", "https") or not u.hostname:
                raise ValueError(f"「{self.name}」的 api_base 要以 http:// 开头，例如 http://studio:8080/v1")
            if kind == "openai" and u.path in ("", "/"):
                self.api_base = self.api_base.rstrip("/") + "/v1"      # 漏写 /v1 时补上
        return self


class Assistant(Strict):
    id: str
    name: str
    instruction: str
    tools: list[str] = []
    model: Optional[str] = None


class Mcp(Strict):
    import_from: Optional[Literal["claude_desktop"]] = None
    command: Optional[str] = None
    args: list[str] = []
    env: dict[str, str] = {}
    url: Optional[str] = None
    sse: bool = False                 # 老式的 SSE 接口
    headers: dict[str, str] = {}

    @model_validator(mode="after")
    def one_source(self):
        if sum(map(bool, (self.import_from, self.command, self.url))) != 1:
            raise ValueError("import_from、command、url 必须且只能写一个")
        return self


class Shell(Strict):
    timeout: int = Field(300, ge=1)
    sandbox: bool = True
    network: bool = True
    safe: bool = True          # 不联网、不改用户文件的命令直接执行，见 safe.py


class Search(Strict):
    provider: Literal["none", "tavily", "brave", "searxng"] = "none"
    url: Optional[str] = None


class Task(Strict):
    name: str
    at: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    days: list[int] = [1, 2, 3, 4, 5, 6, 7]
    prompt: str
    assistant: Optional[str] = None
    model: Optional[str] = None
    workspace: Optional[str] = None


class Config(Strict):
    workspace: Optional[str] = None
    default_model: str
    default_assistant: str
    models: list[Model]
    assistants: list[Assistant]
    mcp: dict[str, Mcp] = {}
    permissions: dict[str, Literal["auto", "ask", "deny"]] = {}
    shell: Shell = Shell()
    search: Search = Search()
    tasks: list[Task] = []
    max_steps: int = Field(60, ge=1)
    tools_on_demand: Literal["auto", True, False] = "auto"      # 先只带一段简短清单，模型要用时再带完整工具；auto 只对云端模型这样

    @model_validator(mode="after")
    def refs(self):
        models = [m.id for m in self.models]
        assistants = [a.id for a in self.assistants]
        for label, ids in (("模型", models), ("助手", assistants), ("定时任务", [t.name for t in self.tasks])):
            if len(ids) != len(set(ids)):
                raise ValueError(f"{label}有重复的名字")
        for m in [self.default_model, *(a.model for a in self.assistants), *(t.model for t in self.tasks)]:
            if m and not self.get_model(m):
                raise ValueError(f"没有这个模型：{m}")
        for a in [self.default_assistant, *(t.assistant for t in self.tasks)]:
            if a and a not in assistants:
                raise ValueError(f"没有这个助手：{a}")
        for a in self.assistants:
            for t in a.tools:
                if t not in TOOL_GROUPS and not (t.startswith("mcp:") and t[4:] in self.mcp):
                    raise ValueError(f"助手「{a.name}」用了未知的工具组：{t}")
        return self

    def workspace_path(self) -> Path:
        p = Path(self.workspace).expanduser() if self.workspace else (Path.home() / "PDA" if os.environ.get("PDA_PACKED") else REPO / "workspace")      # 安装包里不能放文件
        p.mkdir(parents=True, exist_ok=True)
        return p

    def get_model(self, id):
        """id 是配置里的模型；「来源::模型名」表示用同一来源检测到的另一个模型。"""
        source, _, name = (id or "").partition("::")
        m = next((m for m in self.models if m.id == source), None)
        if m and name:
            return m.model_copy(update={"id": id, "name": name, "model": m.model.split("/", 1)[0] + "/" + name})
        return m

    def get_assistant(self, id):
        return next((a for a in self.assistants if a.id == id), None)

    def known_tools(self, groups) -> list[str]:
        return [g for g in groups if g in TOOL_GROUPS or (g.startswith("mcp:") and g[4:] in self.mcp)]

    def permission(self, tool: str) -> str:
        for pattern, value in self.permissions.items():
            if fnmatch.fnmatchcase(tool, pattern):
                return value
        return "ask"


def parse(text: str) -> Config:
    data = yaml.safe_load(text)
    if not isinstance(data, dict):
        raise ValueError("配置是空的或格式不对")
    return Config.model_validate(data)


def init_home():
    for d in (HOME, HOME / "skills", HOME / "tools", HOME / "panels"):
        d.mkdir(parents=True, exist_ok=True)
    if not CONFIG.exists():
        from . import lang
        lang.first()
        CONFIG.write_text((Path(__file__).parent / "default_config.yaml").read_text("utf-8"), "utf-8")


def load() -> Config:
    return parse(CONFIG.read_text("utf-8"))


def load_or_default() -> tuple[Config, str]:
    """启动时用：配置写错了也要能打开界面去改，先用默认配置顶上。返回 (配置, 出错说明)。"""
    try:
        return load(), ""
    except Exception as e:
        return parse((Path(__file__).parent / "default_config.yaml").read_text("utf-8")), problems(e)


def problems(e: Exception) -> str:
    if isinstance(e, ValidationError):
        def line(i):
            where = ".".join(map(str, i["loc"]))
            if i["type"] == "value_error":
                return i["msg"].removeprefix("Value error, ")
            if i["type"] == "extra_forbidden":
                return f"PDA 不认识「{where}」这一项，把它删掉" + ("。formats 要加在 SearXNG 自己的 settings.yml 里，不是这里" if where == "search.formats" else "，或检查有没有拼错、缩进对不对")
            if i["type"] == "missing":
                return f"缺少「{where}」"
            return f"「{where}」填得不对：{i['msg']}"
        return "\n".join(line(i) for i in e.errors())
    return str(e)


def save(text: str) -> Config:
    cfg = parse(text)
    tmp = CONFIG.with_suffix(".tmp")
    tmp.write_text(text, "utf-8")
    tmp.replace(CONFIG)
    return cfg


# ---- 密钥：系统钥匙串优先，环境变量 <名字>_API_KEY 兜底 ----
def get_key(name: Optional[str], strict=False) -> Optional[str]:
    if not name:
        return None
    try:
        import keyring
        value = keyring.get_password("PDA", name)
        if value:
            return value
    except Exception:
        if strict:                 # 要分清「没有」和「读不到」时用
            raise
    return os.environ.get(name.upper().replace("-", "_") + "_API_KEY")


def set_key(name: str, value: str):
    import keyring
    if value:
        keyring.set_password("PDA", name, value)
    elif keyring.get_password("PDA", name):
        keyring.delete_password("PDA", name)


def key_names(cfg: Config) -> list[str]:
    names = {m.key for m in cfg.models if m.key}
    if cfg.search.provider in ("tavily", "brave"):
        names.add(cfg.search.provider)
    for s in cfg.mcp.values():
        names.update(KEYREF.findall(s.model_dump_json()))
    return sorted(names)


def site(url: str) -> tuple:
    u = urlparse(url)
    return u.scheme, u.hostname, u.port


def resolve_mcp(name: str, spec: Mcp, extra: Optional[dict] = None) -> Mcp:
    """换成真正能用的：填上钥匙串里的密钥，或者读 Claude 桌面版的配置。extra：还没存的密钥。"""
    def fill(s):
        def one(m):
            v = (extra or {}).get(m[1]) or get_key(m[1])
            if not v:
                raise RuntimeError(f"还没填密钥 {m[1]}，到「设置 → 密钥」里填")
            return v
        return KEYREF.sub(one, s)
    if not spec.import_from:
        home = lambda s: str(Path(s).expanduser()) if s.startswith("~/") else s
        return spec.model_copy(update={"command": spec.command and home(spec.command), "args": [fill(home(a)) for a in spec.args], "env": {k: fill(v) for k, v in spec.env.items()},
                                       "url": spec.url and fill(spec.url), "headers": {k: fill(v) for k, v in spec.headers.items()}})
    path = DESKTOP
    try:
        servers = json.loads(path.read_text("utf-8")).get("mcpServers", {})
    except FileNotFoundError:
        raise RuntimeError("没找到 Claude 桌面版的配置文件")
    found = {k.lower(): v for k, v in servers.items()}.get(name.lower())
    if not found:
        raise RuntimeError(f"Claude 桌面版的配置里没有 {name}")
    return Mcp(**{k: found[k] for k in ("command", "args", "env", "url", "headers") if k in found})
