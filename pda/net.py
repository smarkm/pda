"""网络相关：局域网地址不走代理；连不上时查清卡在哪一步。"""
import asyncio, errno, ipaddress, os, socket, sys, urllib.request
from urllib.parse import urlparse

# 启动时的代理设置。macOS 上没有环境变量时，这里读到的是系统代理
_START = urllib.request.getproxies()
_NO_PROXY = os.environ.get("NO_PROXY") or os.environ.get("no_proxy") or ""


def is_lan(host: str) -> bool:
    if host == "localhost" or host.endswith(".local") or "." not in host and ":" not in host:
        return True
    try:
        ip = ipaddress.ip_address(host)
        return ip.is_private or ip.is_loopback or ip.is_link_local
    except ValueError:
        return False


def apply_proxy(urls):
    """Python 的网络库会用系统代理，却不理会系统里的「忽略这些主机」，所以要自己排除局域网地址。"""
    if not any(_START.get(k) for k in ("http", "https", "all")):
        return
    for k in ("http", "https", "all"):
        if _START.get(k):
            os.environ[k.upper() + "_PROXY"] = os.environ[k + "_proxy"] = _START[k]
    hosts = {urlparse(u).hostname for u in urls if u} - {None}
    skip = [x.strip() for x in _NO_PROXY.split(",") if x.strip()] + ["localhost", "127.0.0.1", "::1", ".local"] + sorted(h for h in hosts if is_lan(h))
    os.environ["NO_PROXY"] = os.environ["no_proxy"] = ",".join(dict.fromkeys(skip))


PERMISSION = "macOS 很可能没有允许 PDA 访问本地网络。打开「系统设置 → 隐私与安全性 → 本地网络」，打开 PDA（可能显示为 Electron 或 Python），再按 ⌘Q 退出 PDA 重新打开。如果开关本来就是开着的，直接退出重开就行"


async def diagnose(url: str, error: Exception) -> str:
    """直接解析域名、逐个地址试连，返回看得懂的原因。"""
    u = urlparse(url)
    host, port = u.hostname or "", u.port or (443 if u.scheme == "https" else 80)
    mac_lan = sys.platform == "darwin" and is_lan(host) and host not in ("localhost", "127.0.0.1", "::1")
    raw = f"{type(error).__name__}: {error}".strip(": ")
    try:
        infos = await asyncio.wait_for(asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM), 10)
    except (OSError, asyncio.TimeoutError) as e:
        return f"找不到 {host} 的地址（{e or '解析超时'}）" + (f"。{PERMISSION}" if mac_lan else "，检查地址有没有写错")
    tried, codes = [], set()
    for family, kind, proto, _, addr in dict.fromkeys(infos):
        s = socket.socket(family, kind, proto)
        s.setblocking(False)
        try:
            await asyncio.wait_for(asyncio.get_running_loop().sock_connect(s, addr), 4)
            return f"{addr[0]}:{port} 能连上，但请求没成功（{raw[:300]}）"
        except asyncio.TimeoutError:
            tried.append(f"{addr[0]} 超时")
        except OSError as e:
            codes.add(e.errno)
            tried.append(f"{addr[0]} {os.strerror(e.errno) if e.errno else e}")
        finally:
            s.close()
    detail = "；".join(tried)
    if mac_lan and codes & {errno.EHOSTUNREACH, errno.EPERM, errno.EACCES}:
        return f"{PERMISSION}。（{detail}）"
    if codes == {errno.ECONNREFUSED}:
        return f"{host} 找到了，但 {port} 端口没有服务在听（{detail}）"
    return f"连不上 {host}:{port}（{detail}）"
