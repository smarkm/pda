"""配置、密钥和数据目录。"""
import fnmatch, json, os
from pathlib import Path
from typing import Any, Literal, Optional

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

HOME = Path(os.environ.get("PDA_HOME", Path.home() / ".pda")).expanduser()
REPO = Path(__file__).resolve().parents[1]
CONFIG = HOME / "config.yaml"
TOOL_GROUPS = {"files", "shell", "web", "skills", "custom"}


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Model(Strict):
    id: str = Field(pattern=r"^[\w.-]+$")
    name: str
    model: str
    api_base: Optional[str] = None
    key: Optional[str] = None
    context: int = Field(32768, ge=4096)
    options: dict[str, Any] = {}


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
        p = Path(self.workspace).expanduser() if self.workspace else REPO / "workspace"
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
    for d in (HOME, HOME / "skills", HOME / "tools"):
        d.mkdir(parents=True, exist_ok=True)
    if not CONFIG.exists():
        CONFIG.write_text((Path(__file__).parent / "default_config.yaml").read_text("utf-8"), "utf-8")


def load() -> Config:
    return parse(CONFIG.read_text("utf-8"))


def save(text: str) -> Config:
    cfg = parse(text)
    tmp = CONFIG.with_suffix(".tmp")
    tmp.write_text(text, "utf-8")
    tmp.replace(CONFIG)
    return cfg


# ---- 密钥：系统钥匙串优先，环境变量 <名字>_API_KEY 兜底 ----
def get_key(name: Optional[str]) -> Optional[str]:
    if not name:
        return None
    try:
        import keyring
        value = keyring.get_password("PDA", name)
        if value:
            return value
    except Exception:
        pass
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
    return sorted(names)


def resolve_mcp(name: str, spec: Mcp) -> Mcp:
    if not spec.import_from:
        return spec
    path = Path.home() / "Library/Application Support/Claude/claude_desktop_config.json"
    try:
        servers = json.loads(path.read_text("utf-8")).get("mcpServers", {})
    except FileNotFoundError:
        raise RuntimeError("没找到 Claude 桌面版的配置文件")
    found = {k.lower(): v for k, v in servers.items()}.get(name.lower())
    if not found:
        raise RuntimeError(f"Claude 桌面版的配置里没有 {name}")
    return Mcp(**{k: found[k] for k in ("command", "args", "env", "url", "headers") if k in found})
