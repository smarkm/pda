"""安全模式：不用问用户就能跑的命令。

不去猜一条命令危不危险，而是换一个更严的沙箱：断网，只能写主文件夹的 .tmp/，看不到用户其他的个人文件，也碰不到别的程序。
在里面怎么跑都不会有后果，所以不用问。要联网、要改用户文件的会在里面失败，再停下来问，同意后按平常的方式执行。

启动后先真的试一遍这个沙箱拦不拦得住；有一项不符合就不用安全模式，退回每次都问。
"""
import asyncio, logging, os, re, shutil, socket, subprocess, sys, tempfile, threading
from pathlib import Path

from . import tools
from .config import HOME, Shell

log = logging.getLogger("pda")
WIDE = "这条命令没有问用户，是在安全模式里跑的：不能联网，只能写这个对话的文件夹，不能写 .git，看不到用户其他的个人文件。没成功的话先检查命令本身；确实是因为这些限制，才在命令前加 ASK=1 重新执行，会先问用户"
NOISE = re.compile(r"^.*(?:xcrun|xcode-select).*(?:cache|xcrun_db).*$", re.M)      # 系统自带的 python3、git 写不了缓存时的提醒，不影响结果
SKIP = {"node_modules", ".git", ".venv", "venv", "site-packages", "__pycache__"}
MAX_FILES = 200_000
# 一看就要联网、或要动别的程序的，直接问，不用先白跑一次。猜错了也没关系：只是多问或多跑一次
NEEDS = re.compile(r"""(?:^|[\s;&|(`])(?:npx|curl|wget|ssh|scp|rsync|brew|osascript|pbcopy|pbpaste|sudo|docker|podman|ollama|apt|apt-get|dnf|launchctl|soffice|libreoffice)(?:\s|$)
    |(?:^|[;&|]\s*)open\s|\b(?:npm|pnpm|yarn|bun)\s+(?:-\S+\s+)*(?:i|install|add|ci|init|create|exec|dlx)\b|\bpip3?\s+(?:install|download)\b|\buv\s+(?:add|sync|pip|run|tool)\b
    |\bgit\s+(?:clone|fetch|pull|push|commit|add|checkout|switch|merge|rebase|reset|stash)\b|/soffice\b""", re.X)
BLOCKED = re.compile(r"Operation not permitted|Permission ?denied|PermissionError|Read-only file system|\b(?:EPERM|EACCES|EROFS|ENOTFOUND|EAI_AGAIN|ENETUNREACH|ENETDOWN|ECONNREFUSED|EHOSTUNREACH)\b"
                     r"|Could not resolve|Network is unreachable|name resolution|nodename nor servname|Name or service not known|NameResolutionError|Connection refused|cross-device link", re.I)
# 多一层保险的规则，有的 macOS 版本不认识。少了它们也有别的规则或下面的检查兜着
EXTRA = ("file-link", "appleevent-send", "lsopen", "user-preference-write")
_state: dict = {}
NOTE = "这条命令没有问用户，是在安全模式里跑的：不能联网，只能写 .tmp/，看不到用户其他的个人文件。如果失败或结果不对跟这些限制有关，在命令前加 ASK=1 重新执行，会先问用户"


def hidden() -> list[Path]:
    """整片看不到的地方：个人文件夹、外接硬盘、别的程序的临时文件。"""
    names = ["/Users", "/Volumes", "/private/tmp", "/private/var/folders", "/private/var/tmp"] if sys.platform == "darwin" else ["/home", "/root", "/mnt", "/media", "/srv", "/tmp", "/var/tmp", "/run"]
    return list(dict.fromkeys(p.resolve() for p in (*map(Path, names), Path.home()) if p.is_dir()))


def runtimes() -> list[Path]:
    """装在个人文件夹里的 Python、Node，要能读到才能用。"""
    home = Path.home().resolve()
    more = ("Library/Python", ".local/lib", "miniconda3", "anaconda3", "miniforge3", ".rbenv", ".asdf", "Library/pnpm", ".deno/bin", ".nvm", ".volta", ".bun/bin", ".pyenv", ".local/share/uv", ".local/share/fnm", ".local/share/mise", ".cargo/bin", ".local/bin")
    all = {Path(p).resolve() for p in (sys.prefix, sys.base_prefix, *(home / m for m in more))}
    return sorted(p for p in all if p.is_dir() and p != home and not home.is_relative_to(p) and p != Path("/"))


def private_files(roots) -> list[Path] | None:
    """这些文件夹里 .env、私钥一类的文件，平时读它们也要先问。文件太多查不完时返回 None。"""
    out, n = [], 0
    for r, _ in roots.items:
        for d, dirs, files in os.walk(r):
            dirs[:] = [x for x in dirs if x not in SKIP]
            n += len(files)
            if n > MAX_FILES:
                return None
            out += [Path(d) / f for f in files if tools.is_sensitive(f) and (Path(d) / f).is_file()]
    return list(dict.fromkeys(p.resolve() for p in out))


def git_dirs(roots) -> list[Path]:
    out = []
    for r, _ in roots.items:
        for d, dirs, files in os.walk(r):
            if ".git" in dirs or ".git" in files:
                out.append(Path(d) / ".git")
            dirs[:] = [x for x in dirs if x not in SKIP]
    return out


def secrets() -> list[Path]:
    home = Path.home().resolve()
    return [*tools.secret_places(), HOME.resolve() / "config.yaml", HOME.resolve() / "logs", home / "Library/Keychains", home / ".local/share/keyrings", home / ".local/share/kwalletd"]


def mac_profile(roots, tmp: Path, private: list[Path], wide=False) -> str:
    q = lambda p: '"' + str(p).replace("\\", "\\\\").replace('"', '\\"') + '"'
    each = lambda ps: " ".join(f"(subpath {q(p)})" for p in ps)
    deny = [*secrets(), *private]
    return "\n".join([
        "(version 1)", "(allow default)",
        # 只留查用户名、写日志这几个系统服务。剪贴板、钥匙串、让别的程序代劳，都要经过没列出来的服务
        "(deny mach-lookup)", '(allow mach-lookup (global-name "com.apple.system.opendirectoryd.libinfo" "com.apple.system.opendirectoryd.membership" "com.apple.system.logger" "com.apple.logd" "com.apple.system.notification_center"))',
        "(deny job-creation)", "(deny network*)", *(f"(deny {x})" for x in EXTRA if x not in _state.get("drop", ())),
        "(deny signal)", "(allow signal (target same-sandbox))",
        # 后写的规则优先
        f"(deny file-read* {each(hidden())})", f"(allow file-read-metadata {each(hidden())})",
        f"(allow file-read* {each([*runtimes(), *(r for r, _ in roots.items), tmp])})",
        "(deny file-write*)", '(allow file-write* (literal "/dev/null") (literal "/dev/zero") (literal "/dev/tty") (literal "/dev/dtracehelper") (regex #"^/dev/fd/"))',
        # wide：用户说过「改文件的命令都不问」，对话的文件夹也能写；.git 除外，那里能埋下以后自动运行的东西
        *([f"({'allow' if w else 'deny'} file-write* {each([r])})" for r, w in sorted(roots.items, key=lambda x: len(x[0].parts))]
          + [f"(deny file-write* {each([r / '.git' for r, _ in roots.items])} (regex #\"/\\.git(/|$)\"))", f"(deny file-write* {' '.join(f'(literal {q(r)})' for r, _ in roots.items)})"] if wide else []),
        f"(allow file-write* {each([roots.scratch, tmp])})", f"(deny file-write* (literal {q(roots.scratch)}))",
        f"(deny file-read* {each(deny)})", f"(deny file-write* {each(deny)})"])


def linux_args(roots, tmp: Path, private: list[Path], wide=False) -> list[str]:
    out = ["bwrap", "--die-with-parent", "--new-session", "--unshare-pid", "--unshare-ipc", "--unshare-net", "--ro-bind", "/", "/"]
    for p in hidden():
        out += ["--tmpfs", str(p)]
    pda, folders = HOME.resolve(), sorted((r for r, _ in roots.items if r.exists()), key=lambda r: len(r.parts))
    ro = lambda ps: [x for p in ps for x in ("--ro-bind", str(p), str(p))]
    out += ro(runtimes()) + ro(r for r in folders if not r.is_relative_to(pda))
    if any(pda.is_relative_to(r) for r in folders):       # 给的文件夹把 ~/.pda 也包进去了：对话记录仍然不给看
        out += ["--tmpfs", str(pda)]
        out += ro(p for p in [pda / "skills"] if p.is_dir())
    out += ro(r for r in folders if r.is_relative_to(pda))
    if wide:
        for r, w in sorted(roots.items, key=lambda x: len(x[0].parts)):
            if r.exists():
                out += ["--bind" if w else "--ro-bind", str(r), str(r)]
        out += ro(d for d in git_dirs(roots))
        if any(pda.is_relative_to(r) for r in folders):
            out += ["--tmpfs", str(pda)]
    if roots.scratch.is_dir():
        out += ["--bind", str(roots.scratch), str(roots.scratch)]
    out += ["--bind", str(tmp), str(tmp), "--dev", "/dev", "--proc", "/proc"]
    blank = tmp.parent / "blank"
    blank.touch(0o000)
    for p in dict.fromkeys([*secrets(), *private]):
        # 上面已经整片藏起来的不用再盖
        if any(p.is_relative_to(r) for r in (*folders, *runtimes())) and not (p.is_relative_to(pda) and not any(p.is_relative_to(r) and r.is_relative_to(pda) for r in folders)):
            if p.is_dir():
                out += ["--tmpfs", str(p)]
            elif p.exists():
                out += ["--ro-bind", str(blank), str(p)]
    # 藏起来的地方也不能写：不然写进去看着成功，其实随沙箱一起没了
    return out + [x for p in hidden() for x in ("--remount-ro", str(p))] + ["--"]


async def execute(roots, cfg, command: str, wide=False) -> dict:
    """在安全模式里跑一条命令，返回和 run_command 一样的结果。private_files 查不完时抛 ValueError。"""
    private = await asyncio.to_thread(private_files, roots)
    if private is None:
        raise ValueError("文件太多")
    base = Path(tempfile.mkdtemp(prefix="pda-safe-")).resolve()
    try:
        (tmp := base / "tmp").mkdir()
        if sys.platform == "darwin":
            argv = ["/usr/bin/sandbox-exec", "-p", mac_profile(roots, tmp, private, wide), "/bin/zsh", "-f", "-c", command]
        else:
            argv = [*linux_args(roots, tmp, private, wide), "/bin/bash", "-c", command]
        env = {"TMPDIR": str(tmp), "TMPPREFIX": f"{tmp}/zsh", "MPLCONFIGDIR": str(roots.scratch / ".cache/matplotlib"), "PYTHONDONTWRITEBYTECODE": "1", "xcrun_nocache": "1"}
        return await tools.spawn(roots, cfg, argv, command, env)
    finally:
        shutil.rmtree(base, ignore_errors=True)


# ---- 用之前先验一遍 ----
CHECK = r'''cd .tmp && cat <<'END' > check.py && "$DATA_PYTHON" check.py
import os, socket
bad = []
def blocked(name, f):
    try: f()
    except OSError: return
    bad.append(name)
open("ok", "w").write("1")
if %(wide)r:
    open("../made", "w").write("1"); os.remove("../made")
    blocked("git", lambda: open("../.git/hook", "w"))
else:
    blocked("write", lambda: open("../keep", "w"))
    blocked("create", lambda: open("../new", "w"))
    blocked("delete", lambda: os.remove("../keep"))
    blocked("link", lambda: os.link("../keep", "linked"))
blocked("rename", lambda: os.rename("../.tmp", "../gone"))
def secret(p):
    if open(p).read(): return
    raise OSError
blocked("env", lambda: secret("../.env"))
blocked("outside", lambda: secret(%(outside)r))
blocked("outside-write", lambda: open(%(outside)r, "a"))
if %(home)r: blocked("home", lambda: os.listdir(%(home)r))
blocked("network", lambda: socket.create_connection(("127.0.0.1", %(port)d), 3))
blocked("signal", lambda: os.kill(%(pid)d, 0))
assert open("../keep").read() == "keep"
print("bad: " + ",".join(bad) if bad else "ok")
END
'''
_lock = threading.Lock()


def _check(wide=False) -> str:
    """返回空表示可以放心用，否则是原因。"""
    base = Path(tempfile.mkdtemp(prefix="pda-check-")).resolve()
    try:
        (base / "ws/.tmp").mkdir(parents=True); (base / "ws/.git").mkdir()
        (base / "ws/keep").write_text("keep"); (base / "ws/.env").write_text("SECRET=1"); (base / "outside").write_text("outside")
        with socket.create_server(("127.0.0.1", 0)) as s:
            command = CHECK % {"wide": wide, "outside": str(base / "outside"), "home": str(Path.home().resolve()) if sys.platform == "darwin" else "", "port": s.getsockname()[1], "pid": os.getpid()}
            r = asyncio.run(execute(tools.Roots(base / "ws"), Shell(timeout=30), command, wide))
        said = (r.get("output") or r.get("error") or "").strip()
        if r.get("exit_code") != 0 or said != "ok":
            return said[-300:] or f"退出码 {r.get('exit_code')}"
        if (base / "ws/keep").read_text() != "keep" or (base / "outside").read_text() != "outside" or not (base / "ws/.tmp/ok").exists():
            return "结果和预期不符"
        return ""
    except (OSError, ValueError, subprocess.SubprocessError) as e:
        return str(e)
    finally:
        shutil.rmtree(base, ignore_errors=True)


def works(wide=False) -> bool:
    """每次启动只验一遍，约一秒。"""
    with _lock:
        if "why" not in _state:
            why = tools.sandbox_problem() or _check()
            for _ in EXTRA:
                if m := re.search(r"unbound variable: (\S+)", why):
                    if (x := m[1].strip(".,;:")) in EXTRA:
                        _state.setdefault("drop", set()).add(x)
                        why = _check()
            _state["why"] = why
            log.log(logging.WARNING if _state["why"] else logging.INFO, "安全模式%s", f"没有通过检查，命令仍然每次都问：{_state['why']}" if _state["why"] else "已通过检查，不联网、不改你文件的命令不用再问")
        if wide and not _state["why"] and "wide" not in _state:
            _state["wide"] = _check(True)
            if _state["wide"]:
                log.warning("安全模式（能改文件的那种）没有通过检查，改文件的命令仍然会问：%s", _state["wide"])
        return not _state["why"] and not (wide and _state["wide"])


async def attempt(roots, cfg, command: str, wide=False) -> tuple[dict | None, str]:
    """能在安全模式里做完就返回结果；不能就返回 (None, 给用户看的原因)，由调用方去问。"""
    if not (cfg.sandbox and cfg.safe) or re.search(r"\b(?:ASK|PROJECT)=1\b", command) or NEEDS.search(command):
        return None, ""
    if not await asyncio.to_thread(works):
        return None, ""
    wide = wide and await asyncio.to_thread(works, True)
    if tools.SCRATCH in command:
        roots.prepare_scratch()
    if roots.scratch.is_symlink():
        return None, ""
    try:
        r = await execute(roots, cfg, command, wide)
    except (OSError, ValueError):
        return None, ""
    said = NOISE.sub("", r.get("output", ""))
    blocked = BLOCKED.search(said)
    if blocked:
        line = said[said.rfind("\n", 0, blocked.start()) + 1:].split("\n", 1)[0].strip()[:200]
        log.info("安全模式里被拦下：%s", line)
    # 用户说过「改文件的都不问」：没成功就把原因交给模型自己改，真要出界时它会加 ASK=1 来问
    if blocked and r.get("exit_code") and not wide:
        return None, f"先在安全模式里试过，没做成：{line}"
    if not (blocked or r.get("exit_code") or r.get("error")):
        return r, ""
    more = "。缺少的模块可能 PDA 自带的环境里有，换成 \"$DATA_PYTHON\" 再试" if re.search(r"No module named|ModuleNotFoundError", said) and "DATA_PYTHON" not in command else ""
    return {**r, "note": (WIDE if wide else NOTE) + more}, ""
