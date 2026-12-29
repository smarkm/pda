"""界面语言。只管界面：给模型的提示词不变，模型照旧用你说的语言回答。
加一种语言：在 static/lang/ 放 <代码>.json，键是代码里的中文原文，"_name" 是它在菜单里的名字。"""
import json, re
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
