"""把 .tmp 里做好的成品放到外面：只放新文件、不覆盖也不删除用户的东西时，不用问。

只认最简单的写法：mkdir、cd、mv、cp、ls 这几个命令用 && 连起来，路径写明白，没有变量、通配符、重定向。
有一点拿不准就返回 None，照旧问用户。
"""
import os, re, shlex
from pathlib import Path

from . import tools

ODD = re.compile(r"[$`\\(){}<>|*?\[\]~!#^=]")
LOOK = {"ls", "du", "wc", "pwd"}
# 双击就会运行的，或者会影响以后行为的，还是问一下
ASK = re.compile(r"\.(command|app|workflow|pkg|mpkg|terminal|scpt|desktop|dmg|exe|bat)$|^(agents|claude)\.md$|^\.", re.I)
MAX = 5000


def stamp(p: Path):
    try:
        s = p.stat()
        return s.st_size, s.st_mtime_ns
    except OSError:
        return None


def plan(roots, command: str, mine: dict) -> list[Path] | None:
    """返回会新放的文件；None 表示要问。mine 是这个对话之前自己放的 {路径: 指纹}，没被动过的可以换成新版。"""
    if ODD.search(command) or "&" in command.replace("&&", ""):
        return None
    here, made, out = roots.main, set(), []
    is_dir = lambda p: p in made or p.is_dir()

    def at(path, write=False):
        return roots.resolve(str(here / path), write=write)

    def scratch(p):
        return p != roots.scratch and p.is_relative_to(roots.scratch)

    def clean(p):
        """目标路径里不能有隐藏文件夹、依赖文件夹，也不能是会运行的。"""
        root = max((r for r, _ in roots.items if p.is_relative_to(r)), key=lambda r: len(r.parts))
        parts = p.relative_to(root).parts
        return bool(parts) and not any(ASK.search(x) or x in tools.LEFTOVER for x in parts) and not tools.is_sensitive(p.name)

    def source_ok(p):
        """来源要真的在这些文件夹里，里面没有链接（可能指向外面）和密钥一类的文件。"""
        if p.is_file():
            return not tools.is_sensitive(p.name)
        n = 0
        for d, dirs, files in os.walk(p):
            n += len(dirs) + len(files)
            if n > MAX or any((Path(d) / x).is_symlink() or ASK.search(x) or x in tools.LEFTOVER for x in dirs + files) or any(tools.is_sensitive(x) for x in files):
                return False
        return p.is_dir()

    try:
        for part in re.split(r"&&|;|\n", command):
            w = shlex.split(part)
            if not w:
                continue
            name, flags, args = w[0], [x for x in w[1:] if x.startswith("-")], [x for x in w[1:] if not x.startswith("-")]
            letters = set("".join(f[1:] for f in flags))
            if any(f.startswith("--") for f in flags) or len(flags) != next((i for i, x in enumerate(w[1:]) if not x.startswith("-")), len(w) - 1):
                return None                                        # 选项都要写在前面
            if name == "echo":
                continue
            if name in LOOK:
                for x in args:
                    if at(x) in made or at(x).exists() or at(x) in out:
                        continue
                    return None
            elif name == "cd" and len(args) == 1 and not flags and is_dir(at(args[0])):
                here = at(args[0])
            elif name == "mkdir" and args and letters <= set("pv"):
                for x in args:
                    p = at(x, True)
                    if not scratch(p) and not clean(p):
                        return None
                    made |= {q for q in (p, *p.parents) if any(q.is_relative_to(r) for r, _ in roots.items)}
            elif name in ("mv", "cp") and len(args) > 1 and letters <= set("nvf" + ("rRap" if name == "cp" else "")):
                *src, to = args
                target = at(to, True)
                if (len(src) > 1 or to.endswith("/")) and not is_dir(target):
                    return None
                for x in src:
                    if (here / x).is_symlink():
                        return None
                    p = at(x)
                    if (name == "mv" and not scratch(p)) or not source_ok(p):
                        return None                                # 用户自己的文件不能悄悄挪走
                    q = roots.resolve(str(target / p.name if is_dir(target) else target), write=True)
                    if scratch(q):
                        continue
                    if not clean(q) or q in out or (q.exists() and (p.is_dir() or not q.is_file() or mine.get(q) != stamp(q))):
                        return None
                    out.append(q)
            else:
                return None
    except (ValueError, OSError):
        return None
    return out
