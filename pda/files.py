"""给界面用的文件浏览：列目录、按名字找、预览。只读。"""
import mimetypes, os
from pathlib import Path

from . import docs
from .tools import SCRATCH, SKIP

HIDE = {".git", ".DS_Store"}
IMAGES = {"image/png", "image/jpeg", "image/gif", "image/webp", "image/svg+xml", "image/bmp", "image/x-icon", "image/vnd.microsoft.icon", "image/avif"}
MAX_TEXT = 1_000_000


def locate(root: str, path: str = "") -> Path:
    base = Path(root)
    if not base.is_absolute() or not base.is_dir():
        raise ValueError(f"文件夹不存在：{root}")
    base = base.resolve()
    p = (base / path).resolve()
    if not p.is_relative_to(base):
        raise ValueError("这个链接指向了文件夹外面")
    if not p.exists():
        raise ValueError("文件已经不在了")
    return p


def listing(root, path):
    out = []
    with os.scandir(locate(root, path)) as it:
        for e in it:
            if e.name in HIDE:
                continue
            try:
                out.append({"name": e.name, "dir": e.is_dir()})
            except OSError:
                continue
    out.sort(key=lambda x: (x["name"] == SCRATCH, not x["dir"], x["name"].lower()))
    return {"entries": out[:2000], "truncated": len(out) > 2000}


def search(root, query):
    base, words, hits = locate(root), query.lower().split(), []
    for d, dirs, names in os.walk(base):
        dirs[:] = sorted(x for x in dirs if x not in SKIP)
        for n in sorted(names):
            rel = os.path.relpath(os.path.join(d, n), base)
            if n not in HIDE and all(w in rel.lower() for w in words):
                hits.append(rel)
                if len(hits) >= 300:
                    break
        if len(hits) >= 300:
            break
    hits.sort(key=lambda r: (not all(w in os.path.basename(r).lower() for w in words), len(r)))      # 文件名命中的排前面
    return {"files": hits[:100]}


def index(root, limit=20000):
    """所有文件和文件夹（文件夹以 / 结尾），由浅到深，供输入框的 @ 筛选。"""
    base, out, level = locate(root), [], [""]
    while level and len(out) < limit:
        deeper = []
        for d in level:
            try:
                with os.scandir(base / d) as it:
                    entries = sorted(it, key=lambda e: e.name.lower())
            except OSError:
                continue
            for e in entries:
                if e.name in SKIP or e.name in HIDE:
                    continue
                if e.is_dir(follow_symlinks=False):
                    out.append(d + e.name + "/")
                    deeper.append(d + e.name + "/")
                else:
                    out.append(d + e.name)
        level = deeper
    return {"paths": out[:limit]}


def image_type(p: Path):
    t = mimetypes.guess_type(p.name)[0]
    return t if t in IMAGES else None


def read(root, path):
    p = locate(root, path)
    if not p.is_file():
        raise ValueError("这不是文件")
    size = p.stat().st_size
    if image_type(p):
        return {"kind": "image", "size": size, "version": p.stat().st_mtime_ns}
    if docs.is_doc(p):
        try:
            if p.suffix.lower() in docs.SHEET:
                return {"kind": "sheets", "size": size, "sheets": [{"name": s["name"], "total": len(s["rows"]), "rows": [r[:60] for r in s["rows"][:500]]} for s in docs.sheets(p)]}
            return {"kind": "doc", "size": size, "content": docs.text(p)[:MAX_TEXT]}
        except ValueError:
            raise
        except Exception as e:
            raise ValueError(f"这个文件读不了：{e}")
    if size > MAX_TEXT:
        return {"kind": "large", "size": size}
    try:
        return {"kind": "text", "size": size, "content": p.read_bytes().decode("utf-8")}
    except UnicodeDecodeError:
        return {"kind": "binary", "size": size}
