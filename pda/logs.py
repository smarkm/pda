"""日志：写在 ~/.pda/logs，设置里可以看。只记发生了什么，不记对话内容；密钥写进去之前先抹掉。"""
import logging, re
from logging.handlers import RotatingFileHandler

from . import config

DIR = config.HOME / "logs"
NAMES = {"engine": "引擎", "desktop": "外壳"}
SECRETS = [
    (re.compile(r"(?i)(\b(?:bearer|basic)\s+)[\w.~+/=-]{8,}"), r"\1•••"),
    (re.compile(r"(?i)([\"']?\b(?:authorization|x-subscription-token|x-api-key|api[_-]?key|access_token|token|secret|password)\b[\"']?\s*[=:]\s*[\"']?)(?!bearer\b|basic\b)[^\s\"',&})]{6,}"), r"\1•••"),
    (re.compile(r"\b(?:sk|tvly|ghp|gho|xox[abp]|AIza|BSA)[-_\w]{12,}"), "•••"),
    (re.compile(r"[A-Za-z0-9+/]{400,}=*"), "…"),                    # 图片编码：有的服务出错时会原样报回来
    (re.compile(r"-----BEGIN [^-]*PRIVATE KEY-----.*?(?:-----END [^-]*PRIVATE KEY-----|$)", re.S), "•••"),
]


def clean(text: str) -> str:
    for pattern, to in SECRETS:
        text = pattern.sub(to, text)
    return text


class Line(logging.Formatter):
    def format(self, r):
        return clean(super().format(r))


def setup():
    DIR.mkdir(parents=True, exist_ok=True)
    form = Line("%(asctime)s %(levelname)s %(name)s: %(message)s", "%Y-%m-%d %H:%M:%S")
    out = [logging.StreamHandler(), RotatingFileHandler(DIR / "engine.log", maxBytes=2_000_000, backupCount=1, encoding="utf-8")]
    for h in out:
        h.setFormatter(form)
    logging.basicConfig(level=logging.WARNING, handlers=out, force=True)
    logging.getLogger("pda").setLevel(logging.INFO)


def tail(name: str, limit=400_000) -> str:
    """最近的内容。文件不大时接上换下来的那一份。"""
    parts, left = [], limit
    for f in (DIR / f"{name}.log", DIR / f"{name}.log.1"):
        if left > 0 and f.is_file():
            with open(f, "rb") as h:
                size = h.seek(0, 2)
                h.seek(max(0, size - left))
                b = h.read()
            if size > left:
                b = b[b.find(b"\n") + 1:]
            parts.insert(0, b)
            left -= len(b)
    return clean(b"".join(parts).decode("utf-8", "replace"))
