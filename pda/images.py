"""对话里贴的图片：存在 ~/.pda/images/<对话>/，删对话时一起删。"""
import base64, binascii, hashlib, re, shutil
import httpx
from google.genai import types
from .config import HOME, Model

MOST, LIMIT = 6, 5_000_000                       # 一条消息最多几张；每张最大多少字节（界面发之前已经缩小过）
KEEP = 6                                         # 每次请求只带最近几张，更早的换成一句说明：图片很占上下文，本地模型尤其慢
KINDS = {"png": b"\x89PNG", "jpeg": b"\xff\xd8\xff"}
GONE, BLIND = "（这里有一张较早的图片，已经不再附上）", "（用户在这里贴了图片，但你现在用的模型看不了图。需要图里的内容时如实告诉用户，不要猜）"
CANT = re.compile(r"image|vision|multi-?modal|mmproj|content.?type", re.I)


def folder(sid: str):
    return HOME / "images" / sid


def save(sid: str, urls: list[str]) -> list[str]:
    if len(urls) > MOST:
        raise ValueError(f"一条消息最多 {MOST} 张图片")
    out = []
    for u in urls:
        m = re.match(r"data:image/(png|jpeg);base64,", u)
        try:
            raw = base64.b64decode(u[m.end():], validate=True) if m else b""
        except binascii.Error:
            raw = b""
        if not m or not raw.startswith(KINDS[m[1]]):
            raise ValueError("这张图片读不出来，换一张试试")
        if len(raw) > LIMIT:
            raise ValueError("图片太大了")
        name = hashlib.sha256(raw).hexdigest()[:24] + "." + m[1]
        folder(sid).mkdir(parents=True, exist_ok=True)
        (folder(sid) / name).write_bytes(raw)
        out.append(name)
    return out


def find(sid: str, name: str):
    if not re.fullmatch(r"[0-9a-f]{32}", sid) or not re.fullmatch(r"[0-9a-f]{24}\.(png|jpeg)", name):
        return None
    p = folder(sid) / name
    return p if p.is_file() else None


def parts(sid: str, names) -> list:
    return [types.Part(inline_data=types.Blob(mime_type="image/" + n.rsplit(".", 1)[1], data=p.read_bytes())) for n in names if (p := find(sid, n))]


def drop(sid: str):
    shutil.rmtree(folder(sid), ignore_errors=True)


def trim(contents, blind=False) -> int:
    """只留最近几张图；模型看不了图就全换成说明。contents 是这次请求的副本，改的是新对象，存下来的历史不动。返回还带着几张。"""
    left = 0 if blind else KEEP
    for i in range(len(contents) - 1, -1, -1):
        c, new = contents[i], []
        for p in reversed(c.parts or []):
            if not (p.inline_data and (p.inline_data.mime_type or "").startswith("image/")):
                new.append(p)
            elif left:
                left -= 1; new.append(p)
            else:
                new.append(types.Part(text=BLIND if blind else GONE))
        if len(new) != 0 and any(a is not b for a, b in zip(reversed(new), c.parts)):
            contents[i] = types.Content(role=c.role, parts=new[::-1])
    return sum(bool(p.inline_data) for c in contents for p in c.parts or [])


async def sees(m: Model):
    """模型能不能看图：True、False，说不准时 None。"""
    kind, name = m.model.split("/", 1) if "/" in m.model else ("", m.model)
    if kind in ("ollama", "ollama_chat"):
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(6, connect=3)) as c:
                caps = (await c.post((m.api_base or "http://localhost:11434").rstrip("/") + "/api/show", json={"model": name})).json().get("capabilities")
            return None if caps is None else "vision" in caps
        except (httpx.HTTPError, ValueError, AttributeError):
            return None
    if kind == "deepseek" or m.api_base:
        return None
    import litellm
    return (litellm.model_cost.get(m.model) or litellm.model_cost.get(name) or {}).get("supports_vision")
