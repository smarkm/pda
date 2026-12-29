"""在界面里添加、修改、删除模型服务：直接改 config.yaml 的文字，只动相关的几行，注释和格式原样留着。"""
import re

import yaml

from . import config

KINDS = ("ollama_chat", "openai", "anthropic", "gemini", "deepseek")
HARD = "配置文件里 models 的写法比较特别，没法自动改。请到「设置 → 配置文件」里手动改"


def _root(text):
    node = yaml.compose(text)
    if not isinstance(node, yaml.MappingNode):
        raise ValueError(HARD)
    return {k.value: v for k, v in node.value}


def _items(text) -> list:
    seq = _root(text).get("models")
    if not isinstance(seq, yaml.SequenceNode) or seq.flow_style or not seq.value or any(not isinstance(x, yaml.MappingNode) or x.flow_style for x in seq.value):
        raise ValueError(HARD)
    return seq.value


def _item(text, id):
    x = next((x for x in _items(text) if any(k.value == "id" and str(v.value) == id for k, v in x.value)), None)
    if x is None:
        raise KeyError(id)
    return x


def _last(node) -> int:
    """这个节点最后一行的行号（不含后面的空行和注释）。"""
    if isinstance(node, yaml.ScalarNode):
        return node.end_mark.line - (1 if node.style in ("|", ">") else 0)
    if node.flow_style or not node.value:
        return node.end_mark.line
    return max(_last(x) for pair in node.value for x in (pair if isinstance(pair, tuple) else (pair,)))


def _scalar(v) -> str:
    return yaml.safe_dump(v, allow_unicode=True, width=10 ** 6).strip().removesuffix("...").strip()


def _put(text, line: int, new: list[str]) -> str:
    lines = text.splitlines()
    lines[line:line] = new
    return "\n".join(lines) + "\n"


def add(text: str, values: dict) -> str:
    last = _items(text)[-1]
    row = text.splitlines()[last.start_mark.line]
    if not re.match(r"\s*- ", row):
        raise ValueError(HARD)
    dash, col = row.index("-"), last.start_mark.column
    new = [f"{' ' * (dash if i == 0 else col)}{'-' + ' ' * (col - dash - 1) if i == 0 else ''}{k}: {_scalar(v)}" for i, (k, v) in enumerate(x for x in values.items() if x[1] is not None)]
    return _put(text, _last(last) + 1, new)


def edit(text: str, id: str, values: dict) -> str:
    for key, v in values.items():
        item = _item(text, id)
        pair = next(((k, x) for k, x in item.value if k.value == key), None)
        if pair and v is not None:
            if not isinstance(pair[1], yaml.ScalarNode) or pair[1].style in ("|", ">"):
                raise ValueError(HARD)
            if str(pair[1].value) != str(v):
                text = text[:pair[1].start_mark.index] + _scalar(v) + text[pair[1].end_mark.index:]
        elif pair:
            if pair[0].start_mark.line == item.start_mark.line:
                raise ValueError(HARD)
            lines = text.splitlines(); del lines[pair[0].start_mark.line:_last(pair[1]) + 1]; text = "\n".join(lines) + "\n"
        elif v is not None:
            text = _put(text, _last(item) + 1, [f"{' ' * item.start_mark.column}{key}: {_scalar(v)}"])
    return text


def remove(text: str, id: str) -> str:
    items = _items(text); item = _item(text, id)
    if len(items) == 1:
        raise ValueError("至少要留一个模型服务")
    root = _root(text)
    if str(root["default_model"].value) == id:            # 删的是默认的，换成剩下的第一个
        other = next(str(v.value) for x in items for k, v in x.value if k.value == "id" and str(v.value) != id)
        n = root["default_model"]; first = n.start_mark.index < item.start_mark.index
        lines = text.splitlines(); del lines[item.start_mark.line:_last(item) + 1]; text = "\n".join(lines) + "\n"
        n = _root(text)["default_model"] if not first else n
        return text[:n.start_mark.index] + _scalar(other) + text[n.end_mark.index:]
    lines = text.splitlines(); del lines[item.start_mark.line:_last(item) + 1]
    return "\n".join(lines) + "\n"


def new_id(cfg: config.Config, name: str, kind: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:24] or kind.split("_")[0]
    used = {m.id for m in cfg.models} | {m.key for m in cfg.models if m.key} | {"tavily", "brave", "eia"}
    return next(x for x in (base, *(f"{base}-{i}" for i in range(2, 999))) if x not in used)


def check(before: str, after: str, id: str) -> config.Config:
    """改完再读一遍：除了这一个，别的都不能变。"""
    a, b = config.parse(before), config.parse(after)
    keep = lambda c: ([m for m in c.models if m.id != id], c.assistants, c.mcp, list(c.permissions.items()), c.shell, c.search, c.tasks, c.workspace)
    if keep(a) != keep(b):
        raise ValueError(HARD)
    return b
