"""界面语言。只管界面：给模型的提示词不变，模型照旧用你说的语言回答。
加一种语言：在 static/lang/ 放 <代码>.json，键是代码里的中文原文，"_name" 是它在菜单里的名字。"""
import json, os, re, subprocess, sys
from pathlib import Path

from . import config

DIR, FILE = Path(__file__).parent / "static/lang", config.HOME / "lang"      # 外壳也读这个文件


def options() -> list[dict]:
    out = [{"id": "zh-CN", "name": "中文"}]
    for f in sorted(DIR.glob("*.json")):
        try:
            out.append({"id": f.stem, "name": json.loads(f.read_text(encoding="utf-8"))["_name"]})
        except (OSError, ValueError, KeyError):
            pass
    return out


def system() -> str:
    """系统用什么语言：认得出来又不是中文，就用英文。"""
    v = ""
    if sys.platform == "darwin":      # 从访达打开时没有 LANG
        try:
            v = next(iter(re.findall(r"[A-Za-z]{2,3}[\w-]*", subprocess.run(["defaults", "read", "-g", "AppleLanguages"], capture_output=True, text=True, timeout=5).stdout)), "")
        except (OSError, subprocess.SubprocessError):
            pass
    v = v or os.environ.get("LC_ALL") or os.environ.get("LC_MESSAGES") or os.environ.get("LANG") or ""
    return "zh-CN" if v.lower().startswith("zh") or v.split(".")[0] in ("", "C", "POSIX") else "en"


def first():
    """全新安装时跟随系统语言；已经在用的不动。"""
    if not FILE.exists():
        FILE.write_text(system())


def current() -> str:
    try:
        v = FILE.read_text().strip()
    except OSError:
        return "zh-CN"
    return v if re.fullmatch(r"[A-Za-z-]{2,10}", v) and (DIR / f"{v}.json").is_file() else "zh-CN"


def choose(id: str):
    if all(o["id"] != id for o in options()):
        raise ValueError("没有这种语言")
    config.HOME.mkdir(parents=True, exist_ok=True)
    FILE.write_text(id)


def script() -> str:
    f = DIR / f"{current()}.json"
    return f"window.DICT = {f.read_text(encoding='utf-8') if f.is_file() else '{}'};\n"
