"""问模型来源「你有哪些模型」。只读列表，不消耗 token。"""
import asyncio, re
import httpx
from . import net
from .config import Model, get_key

SKIP = re.compile(r"embed|whisper|tts|speech|audio|transcri|realtime|moderation|dall-e|image|imagen|veo|sora|rerank|davinci|babbage|aqa|live", re.I)


def provider(m: Model) -> str:
    return m.model.split("/", 1)[0]


def is_local(m: Model) -> bool:
    """本机或自己搭的服务：检测到的模型默认都显示。"""
    return provider(m) in ("ollama", "ollama_chat") or (bool(m.api_base) and not m.key)


async def discover(m: Model, secret: str = None) -> list[dict]:
    """返回 [{name, label, tools, context}]。tools 为 None 表示来源没说。"""
    p, key = provider(m), secret or get_key(m.key)
    if m.key and not key:
        raise RuntimeError("还没有密钥")
    base = (m.api_base or "").rstrip("/")
    item = lambda name, label=None, tools=None, context=None: {"name": name, "label": label or name, "tools": tools, "context": context}
    async with httpx.AsyncClient(timeout=httpx.Timeout(20, connect=8)) as c:
        async def get(url, **kw):
            r = await c.get(url, **kw)
            r.raise_for_status()
            return r.json()

        if p in ("ollama", "ollama_chat"):
            base = base or "http://localhost:11434"
            names = [x["name"] for x in (await get(base + "/api/tags"))["models"]]
            gate = asyncio.Semaphore(4)

            async def detail(name):
                try:
                    async with gate:
                        r = await c.post(base + "/api/show", json={"model": name})
                    r.raise_for_status()
                    d = r.json()
                except (httpx.HTTPError, ValueError):
                    return item(name)
                caps = d.get("capabilities")
                if caps and "completion" not in caps:
                    return None                       # 向量模型等，不能对话
                ctx = next((v for k, v in (d.get("model_info") or {}).items() if k.endswith(".context_length")), None)
                return item(name, tools=None if caps is None else "tools" in caps, context=ctx)
            found = [x for x in await asyncio.gather(*map(detail, names)) if x]
        elif p == "anthropic":
            d = await get((base or "https://api.anthropic.com") + "/v1/models", params={"limit": 100}, headers={"x-api-key": key or "", "anthropic-version": "2023-06-01"})
            found = [item(x["id"], x.get("display_name")) for x in d["data"]]
        elif p == "gemini":
            d = await get("https://generativelanguage.googleapis.com/v1beta/models", params={"pageSize": 1000}, headers={"x-goog-api-key": key or ""})
            found = [item(x["name"].removeprefix("models/"), x.get("displayName"), context=x.get("inputTokenLimit")) for x in d["models"] if "generateContent" in x.get("supportedGenerationMethods", [])]
        else:
            base = base or {"deepseek": "https://api.deepseek.com", "openai": "https://api.openai.com/v1"}.get(p)
            if not base:
                raise RuntimeError("这个来源不支持自动检测，请在配置里手动写模型名")
            d = await get(base + "/models", headers={"Authorization": f"Bearer {key}"} if key else {})
            found = [item(x["id"]) for x in d["data"]]
    return sorted((x for x in found if not SKIP.search(x["name"])), key=lambda x: x["name"])


async def explain(e: Exception) -> str:
    if isinstance(e, httpx.TransportError):
        try:
            return await net.diagnose(str(e.request.url), e)
        except RuntimeError:
            return f"连不上（{e}）"
    if isinstance(e, httpx.HTTPStatusError):
        s = e.response.status_code
        return {401: "密钥不对或已失效", 403: "密钥没有权限", 404: "地址不对，这里没有模型列表"}.get(s, f"服务返回了错误 {s}")
    if isinstance(e, (KeyError, TypeError, ValueError)):
        return "返回的内容不是模型列表"
    return str(e)
