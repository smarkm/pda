"""内置工具。每个工具就是一个带类型和说明的普通函数，ADK 会自动生成给模型看的声明。

以后要接 Codex CLI / OpenCode，写成同样的函数放进 ~/.pda/tools/ 即可。
"""
import asyncio, difflib, fnmatch, hashlib, html, importlib.util, inspect, os, re, shlex, shutil, signal, subprocess, sys, tempfile, time
from pathlib import Path
from urllib.parse import urljoin, urlparse

import httpx

from . import docs, net
from .config import HOME, get_key

LIMIT = 16000
SKIP = {".git", "node_modules", ".venv", "venv", "__pycache__", ".next", "dist", "build", ".DS_Store", ".tmp"}
SCRATCH, MARK = ".tmp", "# PDA 的临时文件，可以整个删掉\n*\n"
SENSITIVE = (".env", ".env.*", "*.pem", "*.key", "id_rsa*", "id_ed25519*", ".npmrc", ".netrc", "*credentials*", "*secret*", "google-analytics*.json")


def clip(text: str, limit=LIMIT) -> str:
    if len(text) <= limit:
        return text
    half = limit // 2
    return f"{text[:half]}\n\n…（中间省略 {len(text) - limit} 个字符）…\n\n{text[-half:]}"


def is_sensitive(path: str) -> bool:
    name = Path(path).name.lower()
    return any(fnmatch.fnmatch(name, p) for p in SENSITIVE) and name not in (".env.example", ".env.sample")


class Roots:
    """这个对话能碰的文件夹：主文件夹，加上额外挂载的。"""
    def __init__(self, main, extra=()):
        self.main = Path(main).resolve()
        self.items = [(self.main, True)] + [(Path(f["path"]).resolve(), not f.get("readonly")) for f in extra]

    def lend(self, folders):
        """再借几个只读的文件夹（技能）。已经能访问的不动，免得把可写的变成只读。"""
        for f in folders:
            f = Path(f).resolve()
            if not any(f.is_relative_to(r) for r, _ in self.items):
                self.items.append((f, False))

    def resolve(self, path: str, write=False) -> Path:
        """相对路径按主文件夹算；其他文件夹用绝对路径。"""
        p = (self.main / Path(path).expanduser()).resolve()
        inside = [(len(r.parts), w) for r, w in self.items if p.is_relative_to(r)]
        if not inside:
            raise ValueError(f"只能访问这个对话里已添加的文件夹：{path}")
        if write and not max(inside, key=lambda x: x[0])[1]:
            raise ValueError(f"这个文件夹是只读的：{path}")
        return p

    # ---- 临时文件：主文件夹下的 .tmp，自带 .gitignore，不会进 git ----
    @property
    def scratch(self) -> Path:
        return self.main / SCRATCH

    def in_scratch(self, path: str) -> bool:
        try:
            p = self.resolve(path)
        except ValueError:
            return False
        return p != self.scratch and p.is_relative_to(self.scratch) and p.name != ".gitignore" and not is_sensitive(p.name)

    def prepare_scratch(self):
        self.scratch.mkdir(exist_ok=True)
        if not (self.scratch / ".gitignore").exists() and not any(self.scratch.iterdir()):
            (self.scratch / ".gitignore").write_text(MARK, "utf-8")

    def scratch_state(self) -> str:
        """所有临时文件内容的指纹：命令用到 .tmp 时，内容变了就要重新确认。"""
        h = hashlib.sha256()
        for p in sorted(self.scratch.rglob("*")) if self.scratch.is_dir() else ():
            if p.is_file():
                h.update(f"{p}\0{p.stat().st_size}\0".encode() + (p.read_bytes() if p.stat().st_size < 5_000_000 and not {"node_modules", "site-packages"} & set(p.parts) else str(p.stat().st_mtime_ns).encode()))
        return h.hexdigest()

    def show(self, p: Path) -> str:
        return str(p.relative_to(self.main)) if p.is_relative_to(self.main) else str(p)


LEFTOVER = {"node_modules", "package.json", "package-lock.json", "yarn.lock", "pnpm-lock.yaml", "bun.lock", ".venv", "venv", "__pycache__"}


def stray_install(roots: Roots, command: str) -> str:
    """助手为了干活装包时，别把 node_modules 之类装进用户的文件夹。返回会留下什么；没问题返回空。
    文件夹本来就是个项目，或命令前写了 PROJECT=1（用户要在这里建项目），就不管。"""
    here = roots.main
    for part in re.split(r"&&|\|\||[;|\n]", command):
        try:
            w = shlex.split(part.strip(" ()&"), comments=True)
        except ValueError:
            w = part.split()
        while w and re.fullmatch(r"[A-Za-z_]\w*=.*", w[0], re.S):
            if w[0] == "PROJECT=1":
                return ""
            w = w[1:]
        if len(w) > 1 and w[0] == "cd":
            here = (here / Path(w[1]).expanduser()).resolve()
        if not w or here != roots.main:
            continue
        tool, rest = Path(w[0]).name, w[1:]
        if tool in ("npm", "pnpm", "yarn", "bun") and not (here / "package.json").exists():
            does = next((x for x in rest if not x.startswith("-")), "install" if tool == "yarn" else "")
            if does in ("install", "i", "add", "init", "ci") and not any(x.split("=")[0] in ("--prefix", "-C", "--dir", "--cwd") for x in rest):
                return "node_modules、package.json"
        venv = rest[rest.index("venv") + 1:] if "venv" in rest and (tool == "uv" or re.match(r"python|\$\{?DATA_PYTHON", tool)) else rest if tool == "virtualenv" else None
        if venv is not None and not any((here / f).exists() for f in ("pyproject.toml", "requirements.txt", "setup.py")):
            to = next((x for x in venv if not x.startswith("-")), ".venv")
            if (here / to).resolve().parent == here:
                return to
    return ""


def edited(old: str, old_text: str, new_text: str) -> str:
    n = old.count(old_text) if old_text else 0
    if n != 1:
        raise ValueError("没找到要替换的原文，请先重新读取文件" if n == 0 else f"原文出现了 {n} 次，请多带几行上下文")
    return old.replace(old_text, new_text, 1)


def make_diff(path: str, before: str, after: str) -> str:
    return "".join(l if l.endswith("\n") else l + "\n" for l in difflib.unified_diff(
        before.splitlines(True), after.splitlines(True), f"a/{path}", f"b/{path}"))


RUNS = ("", ".py", ".pyw", ".sh", ".bash", ".zsh", ".command", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx", ".rb", ".pl", ".php", ".lua", ".r", ".applescript", ".scpt", ".swift", ".go", ".txt")      # 其他的都当数据


def preview(roots: Roots, tool: str, args: dict) -> dict:
    """给确认卡片看的内容。参数有误时抛错，不必打扰用户。"""
    if tool in ("write_file", "edit_file"):
        p = roots.resolve(args["path"], write=True)
        before = p.read_text("utf-8") if p.exists() else ""
        after = args["content"] if tool == "write_file" else edited(before, args["old_text"], args["new_text"])
        return {"kind": "diff", "path": args["path"], "new": not p.exists(), "diff": clip(make_diff(args["path"], before, after), 60000)}
    if tool == "run_command":
        # 命令里用到的临时脚本，写的时候没问过，所以执行前把内容给用户看
        scripts, d = [], roots.scratch
        for p in sorted(d.rglob("*")) if d.is_dir() else ():
            if not {"node_modules", "site-packages"} & set(p.parts) and p.is_file() and p.name in args["command"] and p.stat().st_size < 200_000:
                try:
                    scripts.append({"path": roots.show(p), "content": p.read_text("utf-8"), "data": p.suffix.lower() not in RUNS})
                except UnicodeDecodeError:
                    pass
        return {"kind": "command", "command": args["command"], "scripts": sorted(scripts, key=lambda x: x["data"])[:5]}
    return {"kind": "args", "args": args}


def file_tools(roots: Roots, on_change, limit=40000):
    def list_files(path: str = ".", pattern: str = "*") -> dict:
        """列出文件夹里的文件（含子文件夹，自动跳过 node_modules、.git 等）。

        Args:
            path: 相对当前文件夹的路径；其他已添加的文件夹用绝对路径
            pattern: 文件名通配，例如 *.py
        """
        base, out = roots.resolve(path), []
        for d, dirs, files in os.walk(base):
            dirs[:] = sorted(x for x in dirs if x not in SKIP)
            for f in sorted(files):
                if f not in SKIP and fnmatch.fnmatch(f, pattern):
                    out.append(roots.show(Path(d) / f))
                    if len(out) >= 500:
                        return {"files": out, "truncated": True}
        return {"files": out}

    async def read_file(path: str, start_line: int = 1, max_lines: int = 400, sheet: str = "") -> dict:
        """读取文件，返回内容和总行数。文本、代码、Excel（xls/xlsx）、Word（docx）、PDF 都可以直接读。

        Excel 会列出所有工作表，并返回其中一个工作表的内容，每行开头是行号，单元格用制表符隔开。

        Args:
            path: 相对当前文件夹的路径；其他已添加的文件夹用绝对路径
            start_line: 从第几行开始，从 1 算
            max_lines: 最多读多少行
            sheet: 只对 Excel 有用，要读的工作表名；不填就读第一个有内容的
        """
        p = roots.resolve(path)
        if p.suffix.lower() in docs.SHEET:
            return read_sheet(await asyncio.to_thread(docs.sheets, p), sheet, start_line, max_lines)
        try:
            lines = (await asyncio.to_thread(docs.text, p) if docs.is_doc(p) else p.read_text("utf-8")).splitlines(True)
        except UnicodeDecodeError:
            raise ValueError("这不是文本文件，也不是能直接读的 Excel、Word、PDF")
        start = max(start_line, 1)
        return {"content": clip("".join(lines[start - 1:start - 1 + max_lines]), limit), "start_line": start, "total_lines": len(lines)}

    def read_sheet(all_sheets, name, start, count):
        info = [{"name": s["name"], "rows": len(s["rows"]), "columns": len(s["rows"][0]) if s["rows"] else 0} for s in all_sheets]
        s = next((s for s in all_sheets if s["name"] == name), None) if name else next((s for s in all_sheets if s["rows"]), None)
        if name and not s:
            raise ValueError(f"没有这个工作表：{name}。有：{'、'.join(i['name'] for i in info)}")
        if not s:
            return {"sheets": info, "content": "（所有工作表都是空的）"}
        start, out, size = max(start, 1), [], 0
        for i, r in enumerate(s["rows"][start - 1:start - 1 + count], start):
            line = f"{i}\t" + "\t".join(r).rstrip("\t")
            size += len(line)
            if size > limit and out:
                break
            out.append(line)
        end = start + len(out) - 1
        return {"sheets": info, "sheet": s["name"], "content": "\n".join(out), "start_line": start, "total_lines": len(s["rows"]),
                **({"note": f"还有 {len(s['rows']) - end} 行没读，从第 {end + 1} 行接着读。要统计或汇总时，用 $DATA_PYTHON 写脚本处理整张表，比逐段读更准"} if end < len(s["rows"]) else {})}

    async def search_files(query: str, path: str = ".", pattern: str = "*") -> dict:
        """在文件内容里搜索文字（正则，不区分大小写）。

        Args:
            query: 正则表达式
            path: 在哪个文件夹里搜；其他已添加的文件夹用绝对路径
            pattern: 文件名通配，例如 *.ts
        """
        rx, base = re.compile(query, re.I), roots.resolve(path)

        def scan():
            hits = []
            for d, dirs, files in os.walk(base):
                dirs[:] = [x for x in dirs if x not in SKIP]
                for f in files:
                    p = Path(d) / f
                    if not fnmatch.fnmatch(f, pattern) or is_sensitive(f) or p.is_symlink() or p.stat().st_size > 2_000_000:
                        continue
                    try:
                        text = p.read_text("utf-8")
                    except (UnicodeDecodeError, OSError):
                        continue
                    for i, line in enumerate(text.splitlines(), 1):
                        if rx.search(line):
                            hits.append(f"{roots.show(p)}:{i}: {line.strip()[:240]}")
                            if len(hits) >= 100:
                                return {"matches": hits, "truncated": True}
            return {"matches": hits}
        return await asyncio.to_thread(scan)

    def save(path, compute):
        p = roots.resolve(path, write=True)
        temporary = roots.in_scratch(path)
        if temporary:
            roots.prepare_scratch()
        before = p.read_bytes() if p.exists() else None
        after = compute(before.decode("utf-8") if before is not None else "").encode("utf-8")
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(after)
        if not temporary:
            on_change(p, before, after)
        return {"ok": True, "path": path}

    def write_file(path: str, content: str) -> dict:
        """新建文件，或整个覆盖已有文件。小改动请用 edit_file。

        为了完成任务临时写的脚本、中间数据，路径必须写成 .tmp/文件名；只有用户要的成品才放在别的位置。

        Args:
            path: 相对当前文件夹的路径；其他已添加的文件夹用绝对路径
            content: 完整的文件内容
        """
        return save(path, lambda _: content)

    def edit_file(path: str, old_text: str, new_text: str) -> dict:
        """替换文件里的一段文字。old_text 必须和原文完全一致，并且只出现一次。

        Args:
            path: 相对当前文件夹的路径；其他已添加的文件夹用绝对路径
            old_text: 要替换的原文
            new_text: 替换后的内容
        """
        if not roots.resolve(path).exists():
            raise ValueError(f"文件不存在：{path}")
        return save(path, lambda old: edited(old, old_text, new_text))

    return [list_files, read_file, search_files, write_file, edit_file]


def secret_places() -> list[Path]:
    """沙箱里的命令一律读不到的地方。数据库的 -wal、-shm 里也有内容。"""
    home, pda = Path.home().resolve(), HOME.resolve()
    return [home / ".ssh", home / ".aws", home / ".gnupg", *(pda / (db + tail) for db in ("app.db", "adk.db") for tail in ("", "-wal", "-shm", "-journal")), pda / "google-analytics.json"]


def bwrap(roots: Roots, network: bool) -> list[str]:
    """Linux 上的沙箱，规则和 macOS 的一致：整个系统只读，只有你给的文件夹和临时位置能写。"""
    home, out = Path.home().resolve(), ["bwrap", "--die-with-parent", "--unshare-pid", "--unshare-ipc", "--ro-bind", "/", "/"]
    for p in ("/tmp", "/var/tmp", home / ".cache", home / ".npm"):
        if (p := Path(p).resolve()).is_dir():
            out += ["--bind", str(p), str(p)]
    for r, w in sorted(roots.items, key=lambda x: len(x[0].parts)):      # 由浅到深，里层的设置盖过外层
        if r.exists():
            out += ["--bind" if w else "--ro-bind", str(r), str(r)]
    out += ["--dev", "/dev", "--proc", "/proc"]                           # 单独的进程空间，看不到、也动不了外面的程序
    # 能借道外面的程序绕出沙箱的入口：桌面会话总线、Docker
    run = Path(os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}").resolve()
    for p in dict.fromkeys(x.resolve() for x in (*secret_places(), home / ".local/share/keyrings", home / ".local/share/kwalletd", run, Path("/run/docker.sock"), Path("/run/podman/podman.sock"), Path("/run/containerd/containerd.sock"))):
        try:
            if p.is_dir():
                out += ["--tmpfs", str(p)]
            elif p.exists():
                out += ["--ro-bind", "/dev/null", str(p)]
        except PermissionError:                                             # 本来就看不到
            pass
    return out + ([] if network else ["--unshare-net"]) + ["--"]


_ready = {}


def sandbox_problem() -> str:
    """沙箱现在能不能用；能用返回空。结果记一会儿，装好以后不用重启。"""
    if sys.platform == "darwin":
        return ""
    if sys.platform != "linux":
        return "这个系统上还没有命令沙箱。确定要在没有沙箱的情况下执行命令，就把配置里 shell 的 sandbox 改成 false"
    if time.time() - _ready.get("at", 0) > (600 if not _ready.get("why") else 5):
        why = ""
        if not shutil.which("bwrap"):
            why = "命令沙箱还没装，所以没有执行。在终端里运行 sudo apt install bubblewrap（Fedora 用 dnf，Arch 用 pacman -S），装好直接再试"
        else:
            try:
                r = subprocess.run(["bwrap", "--unshare-pid", "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc", "true"], capture_output=True, text=True, timeout=10)
                if r.returncode:
                    why = f"命令沙箱启动不了，所以没有执行。多半是系统限制了普通用户使用它，解决办法见 MANUAL.md 的「Linux」。{r.stderr.strip()[:200]}"
            except (OSError, subprocess.SubprocessError) as e:
                why = f"命令沙箱启动不了，所以没有执行。多半是系统限制了普通用户使用它，解决办法见 MANUAL.md 的「Linux」。{e}"
        _ready.update(at=time.time(), why=why)
    return _ready["why"]


def sandbox_profile(roots: Roots, network: bool) -> str:
    home = Path.home().resolve()
    q = lambda p: '"' + str(p).replace("\\", "\\\\").replace('"', '\\"') + '"'
    writable = ["/private/tmp", "/private/var/folders", home / ".cache", home / ".npm", home / "Library/Caches"]
    hidden = [*secret_places(), home / "Library/Keychains"]
    return "\n".join([
        "(version 1)", "(allow default)", "(deny file-write*)",
        "(allow file-write* " + " ".join(f"(subpath {q(p)})" for p in writable) + ' (regex #"^/dev/"))',
        # 后写的规则优先，所以由浅到深，让里层文件夹的设置盖过外层
        *(f"({'allow' if w else 'deny'} file-write* (subpath {q(r)}))" for r, w in sorted(roots.items, key=lambda x: len(x[0].parts))),
        "(deny file-read* " + " ".join(f"(subpath {q(p)})" for p in hidden) + ")",
        "" if network else "(deny network*)"])


async def spawn(roots: Roots, cfg, argv: list[str], command: str, more_env={}) -> dict:
    env = {k: v for k, v in os.environ.items() if not re.search(r"(_KEY|_TOKEN|_SECRET|PASSWORD)$", k, re.I)}
    if cfg.sandbox and sys.platform == "linux":
        env.pop("DBUS_SESSION_BUS_ADDRESS", None)
    env.update(more_env)
    env["DATA_PYTHON"] = sys.executable      # 装好了 pandas、openpyxl 等，给临时脚本用
    before = set(os.listdir(roots.main))
    # 输出写到临时文件：命令留下后台进程时也不会卡住
    with tempfile.TemporaryFile() as out:
        proc = await asyncio.create_subprocess_exec(*argv, cwd=roots.main, env=env, stdin=asyncio.subprocess.DEVNULL,
                                                    stdout=out, stderr=asyncio.subprocess.STDOUT, start_new_session=True)
        timed_out = False
        try:
            await asyncio.wait_for(proc.wait(), cfg.timeout)
        except asyncio.TimeoutError:
            timed_out = True
        finally:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass
            await proc.wait()
        out.seek(0)
        text = clip(out.read().decode("utf-8", "replace"))
    if timed_out:
        return {"error": f"超过 {cfg.timeout} 秒，已停止", "output": text}
    left = sorted((set(os.listdir(roots.main)) - before) & LEFTOVER) if "PROJECT=1" not in command and not before & {"package.json", "pyproject.toml", "requirements.txt", "setup.py"} else []
    return {"exit_code": proc.returncode, "output": text, **({"note": f"这条命令在用户的文件夹里留下了 {'、'.join(left)}。不是用户要的就移到 {SCRATCH}/ 里"} if left else {})}


def shell_tools(roots: Roots, cfg, free=False):
    async def run_command(command: str) -> dict:
        """在当前文件夹里执行 shell 命令，返回输出和退出码。不支持需要交互输入的命令。

        Args:
            command: 完整的命令
        """
        argv = ["/bin/bash", "-c", command]
        if sys.platform == "darwin":
            argv[0] = "/bin/zsh"
        if cfg.sandbox:
            if problem := await asyncio.to_thread(sandbox_problem):
                return {"error": problem}
            argv = [*(["/usr/bin/sandbox-exec", "-p", sandbox_profile(roots, cfg.network)] if sys.platform == "darwin" else bwrap(roots, cfg.network)), *argv]
        return await spawn(roots, cfg, argv, command)
    if cfg.sandbox and cfg.safe:
        run_command.__doc__ = run_command.__doc__.replace("不支持需要交互输入的命令。", "不支持需要交互输入的命令。\n\n        只读取、分析，或只写 .tmp/ 的命令不会打扰用户，在断网的安全模式里直接执行。要联网、要在 .tmp/ 以外写文件时，会先问用户；把这类操作单独放一条命令，别和分析混在一起。" if not free else "不支持需要交互输入的命令。\n\n        用户已经同意：只读写当前文件夹（和他添加的可写文件夹）的命令直接执行，不会打扰他。要联网、装包、写别处或动 .git 时才会问；把这类操作单独放一条命令。")
    return [run_command]


ENGINES = {"tavily": "Tavily", "brave": "Brave", "searxng": "SearXNG"}


def searxng_page(text: str) -> list[dict]:
    """从 SearXNG 的网页里取结果（simple 主题，官方现在唯一的主题）。"""
    from lxml import html as dom
    out, line = [], lambda n: " ".join(n.text_content().split()) if n is not None else ""
    for a in dom.document_fromstring(text or "<p>").iterfind(".//article"):
        if "result" not in (a.get("class") or "").split():
            continue
        link = a.find(".//h3//a")
        if link is None or not (link.get("href") or "").startswith(("http://", "https://")):
            continue
        body = next((p for p in a.iterfind(".//p") if "content" in (p.get("class") or "").split() and "empty_element" not in p.get("class")), None)
        out.append({"title": line(link), "url": link.get("href"), "snippet": line(body)[:500]})
    return out[:8]


async def search(cfg, query: str) -> dict:
    """搜索。失败时抛出的 ValueError 直接写明原因和怎么修。"""
    name, key = ENGINES[cfg.provider], get_key(cfg.provider)
    stop = "。先把这个原因告诉用户，不要换工具反复试，也不要猜网址"
    if cfg.provider == "searxng":
        if not cfg.url:
            raise ValueError("配置文件的 search 里还没填 SearXNG 的 url" + stop)
        base = cfg.url.strip().rstrip("/").removesuffix("/search")
        ask = ("GET", base + "/search", {"params": {"q": query, "format": "json"}})
        pick = lambda d: [(x.get("title", ""), x["url"], x.get("content") or "") for x in d["results"][:8]]
    elif not key:
        raise ValueError(f"还没填 {name} 的密钥，到「设置 → 密钥」里填" + stop)
    elif cfg.provider == "tavily":
        ask = ("POST", "https://api.tavily.com/search", {"headers": {"Authorization": f"Bearer {key}"}, "json": {"query": query, "max_results": 8}})
        pick = lambda d: [(x["title"], x["url"], x["content"]) for x in d["results"]]
    else:
        ask = ("GET", "https://api.search.brave.com/res/v1/web/search", {"headers": {"X-Subscription-Token": key}, "params": {"q": query, "count": 8}})
        pick = lambda d: [(x["title"], x["url"], x.get("description", "")) for x in d.get("web", {}).get("results", [])]
    try:
        async with httpx.AsyncClient(timeout=30, follow_redirects=cfg.provider == "searxng") as c:
            r = await c.request(ask[0], ask[1], **ask[2])
            if cfg.provider == "searxng" and r.status_code == 403:      # 它默认不开 JSON 输出，改读网页版的结果
                page = await c.get(ask[1], params={"q": query})
                if page.status_code == 200 and (found := searxng_page(page.text)):
                    return {"results": found}
    except httpx.TimeoutException:
        raise ValueError(f"{name} 30 秒没有回应" + stop) from None
    except httpx.HTTPError as e:
        raise ValueError(f"连不上 {name}：{await net.diagnose(ask[1], e)}" + stop) from None
    if r.status_code != 200:
        why = {429: "请求太频繁或额度用完了"}.get(r.status_code, f"返回 {r.status_code}：{r.text[:200]}")
        if cfg.provider == "searxng" and r.status_code == 403:
            why = "连上了，但没有打开 JSON 输出，网页版里也没读到结果。在 SearXNG 的 settings.yml 里，search 下面的 formats 加一行 - json，保存后重启 SearXNG"
        elif cfg.provider != "searxng" and r.status_code in (401, 403, 422):
            why = f"没有接受请求，多半是密钥不对或没有开通（{r.status_code}）：{r.text[:200]}"
        raise ValueError(f"{name} {why}" + stop)
    try:
        d = r.json()
        found = pick(d)
    except (ValueError, KeyError, TypeError, AttributeError):
        raise ValueError(f"{name} 返回的不是搜索结果，检查配置里的 url 是不是填对了（现在是 {cfg.url or ask[1]}）" + stop) from None
    out = {"results": [{"title": t, "url": u, "snippet": s[:500]} for t, u, s in found]}
    if not found:
        down = "、".join(" ".join(map(str, x)) if isinstance(x, list) else str(x) for x in d.get("unresponsive_engines") or [])
        if down:
            raise ValueError(f"{name} 能用，但它背后的搜索引擎这次都没给结果：{down[:300]}。可以过一会再试，或在 SearXNG 里多开几个引擎" + stop)
        out["note"] = "没有搜到，换个说法再试一次"
    return out


def web_tools(cfg):
    async def fetch_url(url: str) -> dict:
        """读取一个网页或文本链接，返回正文。

        Args:
            url: http 或 https 链接
        """
        first = urlparse(url)
        if first.scheme not in ("http", "https"):
            raise ValueError("只支持 http/https 链接")
        async with httpx.AsyncClient(timeout=30, headers={"User-Agent": "Mozilla/5.0 (PDA)"}) as c:
            for _ in range(6):
                async with c.stream("GET", url) as r:
                    if r.is_redirect:
                        url = urljoin(url, r.headers["location"])
                        strip = lambda h: (h or "").removeprefix("www.")
                        if strip(urlparse(url).hostname) != strip(first.hostname):
                            return {"redirect": url, "note": "跳转到了另一个网站，需要的话请重新读取这个链接"}
                        continue
                    r.raise_for_status()
                    body = b""
                    async for chunk in r.aiter_bytes():
                        body += chunk
                        if len(body) > 5_000_000:
                            raise ValueError("页面太大")
                    text = body.decode(r.encoding or "utf-8", "replace")
                    if "html" in r.headers.get("content-type", ""):
                        import trafilatura
                        text = await asyncio.to_thread(trafilatura.extract, text, include_links=True) or html.unescape(re.sub(r"<[^>]+>", " ", text))
                    return {"url": url, "content": clip(text, 30000)}
        raise ValueError("跳转次数太多")

    async def web_search(query: str) -> dict:
        return await search(cfg, query)
    web_search.__doc__ = f"""用 {ENGINES.get(cfg.provider, "")} 搜索网页，返回标题、链接和摘要。要引用细节时再用 fetch_url 读原文。

    查现在的情况时，搜索词里不用写年份；要写就按今天的日期写。

    Args:
        query: 搜索词
    """

    return [fetch_url] + ([web_search] if cfg.provider != "none" else [])


def custom_tools():
    """加载 ~/.pda/tools/*.py 里的公开函数。返回 (工具, 出错信息)。"""
    tools, errors = [], []
    for p in sorted((HOME / "tools").glob("*.py")):
        try:
            spec = importlib.util.spec_from_file_location(f"pda_custom_{p.stem}", p)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            tools += [f for n, f in vars(mod).items() if inspect.isfunction(f) and f.__module__ == mod.__name__ and not n.startswith("_")]
        except Exception as e:
            errors.append(f"{p.name}：{e}")
    return tools, errors
