"""看板面板的取数。每种面板都返回同样的结构，由界面统一显示：
{"metrics": [{"label","value","unit","change","bar"}], "items": [{"title","url","note"}], "markdown": "..."}
"""
import asyncio, email.utils, html, importlib.util, inspect, json, re, shutil, subprocess, sys, time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urljoin, urlparse

import httpx

from .config import HOME, get_key

UA = {"User-Agent": "Mozilla/5.0 (PDA)"}
KEYREF = re.compile(r"\{key:([\w-]+)\}")


def lines(s) -> list[str]:
    return [x.strip() for x in (s or "").splitlines() if x.strip()]


def server_root(base: str) -> str:
    """同一台服务带不带 /v1 都算一个。"""
    return base.strip().rstrip("/").removesuffix("/v1").rstrip("/")


def key_refs(c: dict) -> set:
    return set(KEYREF.findall((c.get("url") or "") + (c.get("headers") or "")))


def validate(type: str, c: dict):
    if type == "feed":
        if not lines(c.get("urls")):
            raise ValueError("请至少填一个订阅地址")
        if any(urlparse(u).scheme not in ("http", "https") for u in lines(c["urls"])):
            raise ValueError("订阅地址要以 http:// 或 https:// 开头，每行一个")
    if type == "metric":
        if urlparse(c.get("url") or "").scheme not in ("http", "https"):
            raise ValueError("接口地址要以 http:// 或 https:// 开头")
        if not lines(c.get("fields")) or any("=" not in x for x in lines(c["fields"])):
            raise ValueError("要显示的数字每行写一个：名称 = 字段路径")
    if type == "system":
        if any(urlparse(u).scheme not in ("http", "https") for u in lines(c.get("hosts"))):
            raise ValueError("模型服务的地址要以 http:// 开头，每行一个")
        if set(c.get("show", SYSTEM_DEFAULT)) - set(SYSTEM) or not 5 <= int(c.get("seconds") or 5) <= 3600:
            raise ValueError("算力面板的设置不对")
    if type == "market":
        if not lines(c.get("symbols")):
            raise ValueError("请至少选一项")
        for s in lines(c["symbols"]):
            parse_symbol(s)
    if type == "schedule" and not c.get("schedule"):
        raise ValueError("请选择一个定时任务")
    if type == "script" and not c.get("script"):
        raise ValueError("请选择一个脚本")


# ---- 订阅 ----
def parse_feed(raw: bytes, url: str) -> list[dict]:
    from lxml import etree
    root = etree.fromstring(raw, etree.XMLParser(resolve_entities=False, no_network=True, recover=True, huge_tree=False))
    if root is None:
        raise ValueError("返回的不是订阅内容")
    name = lambda e: etree.QName(e).localname.lower() if isinstance(e.tag, str) else ""
    def text(e, *names):
        for n in names:
            for k in e:
                if name(k) == n and (k.text or "").strip():
                    return html.unescape(re.sub(r"<[^>]+>", "", k.text)).strip()
        return ""
    entries = [e for e in root.iter() if name(e) in ("item", "entry")]
    if not entries:
        raise ValueError("没有找到条目，确认这是 RSS 或 Atom 地址")
    top = next((e for e in root.iter() if name(e) in ("channel", "feed")), root)
    source, out = text(top, "title") or urlparse(url).hostname, []
    for e in entries:
        link = text(e, "link") or next((k.get("href") for k in e if name(k) == "link" and k.get("href") and k.get("rel", "alternate") == "alternate"), "")
        link = urljoin(url, link)
        when = text(e, "pubdate", "published", "updated", "date")
        out.append({"title": text(e, "title") or link, "url": link if urlparse(link).scheme in ("http", "https") else "", "source": source[:40], "time": stamp(when), "text": text(e, "description", "summary")[:500]})
    return out


def stamp(s: str) -> float:
    for f in (lambda: email.utils.parsedate_to_datetime(s), lambda: datetime.fromisoformat(s.replace("Z", "+00:00"))):
        try:
            d = f()
            return (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).timestamp()
        except (ValueError, TypeError, IndexError):
            pass
    return 0


async def feed(c, old):
    words = [w.lower() for w in re.split(r"[,，\s]+", c.get("filter") or "") if w]
    async with httpx.AsyncClient(timeout=25, headers=UA, follow_redirects=True) as http:
        async def one(u):
            r = await http.get(u)
            r.raise_for_status()
            return parse_feed(r.content, u)
        got = await asyncio.gather(*map(one, lines(c["urls"])), return_exceptions=True)
    bad = [f"{urlparse(u).hostname}：{explain(g)}" for u, g in zip(lines(c["urls"]), got) if isinstance(g, BaseException)]
    if len(bad) == len(got):
        raise RuntimeError("；".join(bad))
    seen, items = set(), []
    for x in sorted((x for g in got if isinstance(g, list) for x in g), key=lambda x: -x["time"]):
        if (x["url"] or x["title"]) in seen or words and not any(w in (x["title"] + x["text"]).lower() for w in words):
            continue
        seen.add(x["url"] or x["title"])
        items.append({"title": x["title"][:200], "url": x["url"], "note": x["source"], "time": x["time"]})
    return {"items": items[:int(c.get("limit") or 20)], **({"warning": "有的来源没取到。" + "；".join(bad)} if bad else {})}


# ---- 接口数字 ----
def dig(d, path: str):
    for p in filter(None, re.split(r"\.|\[|\]", path.strip())):
        d = d[int(p)] if isinstance(d, list) else d[p]
    return d


async def metric(c, old):
    def fill(s):
        def key(m):
            v = get_key(m[1])
            if not v:
                raise RuntimeError(f"还没有密钥 {m[1]}，请到「设置 → 密钥」里填写")
            return v
        return KEYREF.sub(key, s or "")
    headers = dict(x.split(":", 1) for x in lines(fill(c.get("headers"))) if ":" in x)
    async with httpx.AsyncClient(timeout=25, headers={**UA, **{k.strip(): v.strip() for k, v in headers.items()}}, follow_redirects=not key_refs(c)) as http:
        r = await http.get(fill(c["url"]))
        r.raise_for_status()
        try:
            data = r.json()
        except ValueError:
            raise RuntimeError("接口返回的不是 JSON")
    now, history, out = time.time(), (old or {}).get("history", {}), []
    for x in lines(c["fields"]):
        label, path = (s.strip() for s in x.split("=", 1))
        path, _, unit = path.partition("|")                 # 名称 = 路径 | 单位
        try:
            v = dig(data, path)
        except (KeyError, IndexError, ValueError, TypeError):
            raise RuntimeError(f"接口结果里没有 {path.strip()}")
        try:
            v = float(v)
        except (TypeError, ValueError):
            out.append({"label": label, "value": str(v)[:80]})
            continue
        past = history.get(label, [])[-299:] + [[now, v]]
        history = {**history, label: past}
        day = next((p for t, p in past if t >= now - 86400), v)
        out.append({"label": label, "value": v, "unit": unit.strip(), "change": (v - day) / abs(day) * 100 if day and len(past) > 1 else None, "trend": [p for _, p in past[-60:]]})
    return {"metrics": out, "history": {k: v for k, v in history.items() if k in {m["label"] for m in out}}}


# ---- 行情：汇率、金银、原油 ----
NAMES = dict(USD="美元", MYR="令吉", CNY="人民币", SGD="新元", EUR="欧元", GBP="英镑", JPY="日元", HKD="港元", THB="泰铢", IDR="印尼盾", AUD="澳元", TWD="新台币", KRW="韩元", INR="印度卢比",
             CHF="瑞士法郎", CAD="加元", PHP="菲律宾比索", VND="越南盾", XAU="黄金", XAG="白银", BTC="比特币", ETH="以太坊")
OIL = {"BRENT": ("布伦特原油", "BZ=F", "RBRTE"), "WTI": ("WTI 原油", "CL=F", "RWTC")}
OUNCE = 31.1034768
DAYS = 30


def parse_symbol(s: str):
    """USD/MYR、XAU/USD（每盎司）、XAU/MYR/g（每克）、BRENT、WTI → (种类, 基础, 目标, 是否按克)"""
    p = s.upper().replace(" ", "").split("/")
    if len(p) == 1 and p[0] in OIL:
        return "oil", p[0], "USD", False
    if len(p) in (2, 3) and all(re.fullmatch(r"[A-Z0-9]{2,8}", x) for x in p[:2]) and (len(p) == 2 or p[2] == "G" and p[0] in ("XAU", "XAG")):
        return "fx", p[0], p[1], len(p) == 3
    raise ValueError(f"看不懂「{s}」。写法如 EUR/CNY、XAU/MYR/g、BRENT")


async def rates(http, day=None) -> tuple[str, dict]:
    """某天 1 美元等于多少各种货币；黄金白银也在里面（盎司）。"""
    ver = f"{day.year}.{day.month}.{day.day}" if day else "latest"
    err = None
    for url in (f"https://cdn.jsdelivr.net/npm/@fawazahmed0/currency-api@{ver}/v1/currencies/usd.min.json", f"https://{day.isoformat() if day else 'latest'}.currency-api.pages.dev/v1/currencies/usd.min.json"):
        try:
            r = await http.get(url)
            r.raise_for_status()
            d = r.json()
            return d["date"], d["usd"]
        except (httpx.HTTPError, ValueError, KeyError) as e:
            err = e
    raise err


async def oil(http, code) -> dict[str, float]:
    """{日期: 美元/桶}。存了 eia 密钥就用美国能源署的官方数据，否则用 Yahoo 财经的公开图表接口（非官方）。"""
    _, yahoo, series = OIL[code]
    key = get_key("eia")
    if key:
        r = await http.get("https://api.eia.gov/v2/petroleum/pri/spt/data/", params={"api_key": key, "frequency": "daily", "data[0]": "value", "facets[series][]": series, "sort[0][column]": "period", "sort[0][direction]": "desc", "length": DAYS})
        r.raise_for_status()
        out = {x["period"]: float(x["value"]) for x in r.json()["response"]["data"] if x.get("value") is not None}
    else:
        r = await http.get(f"https://query1.finance.yahoo.com/v8/finance/chart/{yahoo}", params={"range": "1mo", "interval": "1d"})
        r.raise_for_status()
        d = r.json()["chart"]["result"][0]
        out = {datetime.fromtimestamp(t, timezone.utc).date().isoformat(): float(v) for t, v in zip(d["timestamp"], d["indicators"]["quote"][0]["close"]) if v is not None}
    if not out:
        raise RuntimeError("没有返回价格")
    return dict(sorted(out.items()))


async def market(c, old):
    wanted = [(s, *parse_symbol(s)) for s in lines(c["symbols"])]
    codes = sorted({x.lower() for _, kind, a, b, _ in wanted if kind == "fx" for x in (a, b)} - {"usd"})
    days, bad, out, series = dict((old or {}).get("history", {})), [], [], {}
    async with httpx.AsyncClient(timeout=20, headers=UA, follow_redirects=True) as http:
        async def fx():
            if not any(w[1] == "fx" for w in wanted):
                return
            day, now = await rates(http)
            keep = lambda d: {k: d[k] for k in codes if d.get(k)}
            days[day] = keep(now)
            gate = asyncio.Semaphore(6)
            async def past(d):
                async with gate:
                    try:
                        days[d.isoformat()] = {**days.get(d.isoformat(), {}), **keep((await rates(http, d))[1])}
                    except Exception:
                        pass                         # 缺一两天不影响
            first = date.fromisoformat(day)
            need = [first - timedelta(days=i) for i in range(1, DAYS)]
            await asyncio.gather(*(past(d) for d in need if set(codes) - set(days.get(d.isoformat(), {}))))
            for d in set(days) - {x.isoformat() for x in [first, *need]}:
                del days[d]
        async def one_oil(k):
            series[k] = await oil(http, k)
        jobs = {"汇率": fx(), **{OIL[k][0]: one_oil(k) for k in dict.fromkeys(w[2] for w in wanted if w[1] == "oil")}}
        for name, r in zip(jobs, await asyncio.gather(*jobs.values(), return_exceptions=True)):
            if isinstance(r, BaseException):
                bad.append((name, explain(r)))
    for s, kind, a, b, gram in wanted:
        if kind == "oil":
            points, label, unit, digits = list(series.get(a, {}).values()), OIL[a][0], "USD/桶", 2
        else:
            per = lambda d, k: 1 if k == "USD" else d.get(k.lower())
            points = [per(d, b) / per(d, a) / (OUNCE if gram else 1) for _, d in sorted(days.items()) if per(d, a) and per(d, b)]
            metal = a in ("XAU", "XAG")
            label = NAMES.get(a, a) if metal else f"{NAMES.get(a, a)} → {NAMES.get(b, b)}"
            unit, digits = (f"{b}/{'克' if gram else '盎司'}" if metal else ""), 2 if metal or points and points[-1] >= 100 else 4 if points and points[-1] >= .1 else 6
        if not points:
            if kind == "fx" and not any(n == "汇率" for n, _ in bad):
                bad.append((s, "没有这种货币"))
            continue
        out.append({"label": label, "value": points[-1], "unit": unit, "digits": digits, "trend": points, "change": (points[-1] / points[-2] - 1) * 100 if len(points) > 1 else None, "since": "较前一天"})
    if not out:
        raise RuntimeError("；".join(f"{n}：{e}" for n, e in bad) or "没有数据")
    return {"metrics": out, "history": days, **({"warning": "有几项没取到。" + "；".join(f"{n}：{e}" for n, e in bad)} if bad else {})}


# ---- 算力 ----
SYSTEM = {"cpu": "CPU", "gpu": "GPU", "mem": "内存", "disk": "磁盘", "swap": "交换内存", "net": "网络", "battery": "电池", "top": "最耗 CPU 的程序"}
SYSTEM_DEFAULT = ["cpu", "gpu", "mem", "disk"]


def machine(show) -> tuple[list, list]:
    import psutil
    gb, out, items = lambda b: f"{b / 1024 ** 3:.1f}", [], []
    rate = lambda b: f"{b / 1024 ** 2:.1f} MB" if b >= 1024 ** 2 else f"{b / 1024:.0f} KB"
    procs = {}
    if "top" in show:
        for p in psutil.process_iter():
            try:
                p.cpu_percent()
                procs[p.pid] = p
            except psutil.Error:
                pass
    net, began = psutil.net_io_counters() if "net" in show else None, time.time()
    cpu = round(psutil.cpu_percent(.4)) if {"cpu", "net", "top"} & set(show) else 0
    for k in SYSTEM:
        if k not in show:
            continue
        if k == "cpu":
            out.append({"label": "CPU", "value": cpu, "unit": "%", "bar": cpu})
        elif k == "gpu" and sys.platform == "darwin":
            try:
                r = subprocess.run(["/usr/sbin/ioreg", "-r", "-d", "1", "-c", "IOAccelerator"], capture_output=True, text=True, timeout=4).stdout
                g = re.search(r'"Device Utilization %"=(\d+)', r)
                if g:
                    out.append({"label": "GPU", "value": int(g[1]), "unit": "%", "bar": int(g[1])})
            except (OSError, subprocess.SubprocessError):
                pass
        elif k == "gpu" and shutil.which("nvidia-smi"):
            try:
                r = subprocess.run(["nvidia-smi", "--query-gpu=utilization.gpu,memory.used,memory.total", "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=4).stdout
                cards = [[float(x) for x in l.split(",")] for l in r.splitlines() if re.fullmatch(r"\s*\d+\s*(,\s*\d+\s*){2}", l)]
                for i, (use, got, total) in enumerate(cards):
                    out.append({"label": "GPU" if len(cards) == 1 else f"GPU {i}", "value": int(use), "unit": f"% · {got / 1024:.1f} / {total / 1024:.0f} GB", "bar": use})
            except (OSError, subprocess.SubprocessError):
                pass
        elif k == "mem":
            m = psutil.virtual_memory()
            out.append({"label": "内存", "value": f"{gb(m.total - m.available)} / {gb(m.total)}", "unit": "GB", "bar": m.percent})
        elif k == "disk":
            d = psutil.disk_usage("/System/Volumes/Data" if sys.platform == "darwin" else "/")
            out.append({"label": "磁盘", "value": f"剩 {gb(d.free)}", "unit": "GB", "bar": d.percent})
        elif k == "swap":
            out.append({"label": "交换内存", "value": gb(psutil.swap_memory().used), "unit": "GB"})
        elif k == "net":
            now, sec = psutil.net_io_counters(), max(time.time() - began, .1)
            for name, a, b in (("下载", now.bytes_recv, net.bytes_recv), ("上传", now.bytes_sent, net.bytes_sent)):
                v, unit = rate(max(0, a - b) / sec).split()
                out.append({"label": name, "value": v, "unit": unit + "/秒"})
        elif k == "battery":
            b = getattr(psutil, "sensors_battery", lambda: None)()
            out.append({"label": "电池", "value": round(b.percent), "unit": "% " + ("充电中" if b.power_plugged and b.percent < 100 else "已接电源" if b.power_plugged else "使用中")} if b else {"label": "电池", "value": "没有"})
        elif k == "top":
            use = []
            for p in procs.values():
                try:
                    use.append((p.cpu_percent(), p.name(), p.memory_info().rss))
                except psutil.Error:
                    pass
            items += [{"title": n, "note": f"CPU {c:.0f}% · 内存 {gb(r)} GB"} for c, n, r in sorted(use, reverse=True)[:3]]
    return out, items


async def model_server(http, base: str, name: str) -> list[dict]:
    """Ollama 会说正在用哪个模型、占多少内存；MLX-LM 等 OpenAI 兼容服务只能知道是否正常、有哪些模型。
    state 决定状态图标，tip 是悬停时的完整说明。"""
    row = lambda state, title, note, tip: {"title": title, "note": note, "state": state, "tip": tip}
    root, place = server_root(base), urlparse(base).netloc.removesuffix(":11434")
    try:
        r = await http.get(root + "/api/ps")
        if r.status_code not in (404, 405, 501):
            r.raise_for_status()
            loaded = [(m["name"], f"{m.get('size_vram', m.get('size', 0)) / 1024 ** 3:.1f} GB") for m in r.json().get("models", [])]
            return [row("ok", n, f"{place} · {gb}", f"已加载，占用 {gb}") for n, gb in loaded] or [row("idle", "Ollama" if name == "模型服务" else name, place, "已连接，没有加载模型。用到时会自动加载")]
        health = await http.get(root + "/health")            # 没有这个接口也没关系，以模型列表为准
        if health.status_code == 503:
            return [row("wait", name, f"{place} · 没准备好", "服务已启动，还没准备好，可能正在加载模型")]
        r = await http.get(root + "/v1/models")
        r.raise_for_status()
        return [row("ok", name, place, f"正常运行，{len(r.json()['data'])} 个模型可用")]
    except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError) as e:
        why = explain(e) if isinstance(e, httpx.HTTPError) else "返回的内容看不懂"
        return [row("bad", name, f"{place} · 没连上", "没连上，服务可能没有启动" if why == "连不上" else f"没连上：{why}")]


async def system(c, old, servers=None):
    metrics, items = await asyncio.to_thread(machine, c.get("show", SYSTEM_DEFAULT))
    async with httpx.AsyncClient(timeout=12) as http:      # .local 地址解析有时要好几秒
        for got in await asyncio.gather(*(model_server(http, b, n) for b, n in (servers or {}).items())):
            items += got
    return {"metrics": metrics, "items": items}


# ---- 脚本：自带的在 pda/panel_scripts/，自己写的在 ~/.pda/panels/*.py ----
def scripts() -> tuple[dict, list]:
    found, errors = {}, []
    for p in [*sorted((Path(__file__).parent / "panel_scripts").glob("*.py")), *sorted((HOME / "panels").glob("*.py"))]:
        try:
            spec = importlib.util.spec_from_file_location(f"pda_panel_{p.stem}", p)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            found |= {f"{p.stem}.{n}": f for n, f in vars(mod).items() if inspect.isfunction(f) and f.__module__ == mod.__name__ and not n.startswith("_")}
        except Exception as e:
            errors.append(f"{p.name}：{e}")
    return found, errors


async def script(c, old):
    found, errors = await asyncio.to_thread(scripts)
    f = found.get(c["script"])
    if not f:
        raise RuntimeError("找不到这个脚本" + ("。" + "；".join(errors) if errors else ""))
    r = await asyncio.wait_for(f() if inspect.iscoroutinefunction(f) else asyncio.to_thread(f), 120)
    if isinstance(r, str):
        r = {"markdown": r}
    if not isinstance(r, dict) or not set(r) & {"metrics", "items", "markdown"}:
        raise RuntimeError("脚本要返回文字，或带 metrics、items、markdown 的字典")
    return json.loads(json.dumps(r, default=str))


def explain(e: BaseException) -> str:
    if isinstance(e, httpx.HTTPStatusError):
        return {401: "密钥不对或没有权限", 403: "对方拒绝访问", 404: "地址不存在", 429: "请求太频繁，被限制了"}.get(e.response.status_code, f"对方返回错误 {e.response.status_code}")
    if isinstance(e, (httpx.TimeoutException, asyncio.TimeoutError)):
        return "超时"
    if isinstance(e, httpx.HTTPError):
        return "连不上"
    return str(e)[:300] or type(e).__name__
