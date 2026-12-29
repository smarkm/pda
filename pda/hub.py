"""技能仓库：从 GitHub 或本机文件夹里找技能、看内容、装到 ~/.pda/skills。"""
import asyncio, hashlib, json, os, re, shutil, tarfile, time, uuid
from pathlib import Path

import httpx, yaml
from google.adk.skills import load_skill_from_dir

from . import config

DIR, SKILLS, GONE = config.HOME / "hub", config.HOME / "skills", config.HOME / "removed-skills"
MAX_PACK, MAX_TEXT, MAX_FILES, MAX_SKILL = 300_000_000, 600_000, 2000, 80_000_000
NAME = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*|[a-z0-9]+(?:_[a-z0-9]+)*")
SKIP = {".git", "node_modules", ".venv", "__pycache__"}


def parse(text: str) -> dict:
    """「owner/repo」、GitHub 网址（可以带 /tree/分支/文件夹），或本机文件夹。"""
    s = text.strip().strip("\"'")
    if s.startswith(("/", "~")):
        d = Path(s).expanduser()
        if not d.is_dir():
            raise ValueError("没有这个文件夹")
        return {"id": f"dir:{d.resolve()}", "kind": "dir", "name": d.name, "dir": str(d.resolve())}
    m = re.fullmatch(r"(?:(?:https?://)?(?:www\.)?github\.com/|git@github\.com:)?([A-Za-z0-9][\w-]*)/([\w.-]+?)(?:\.git)?(?:/tree/([\w.-]+)(?:/([\w./ -]+?))?)?/?(?:[?#].*)?", s)
    if not m or m[2] in (".", "..") or ".." in (m[4] or "").split("/"):
        raise ValueError("填 GitHub 仓库（例如 anthropics/skills），或本机文件夹的完整路径")
    owner, repo, ref, sub = m[1], m[2], m[3] or "HEAD", (m[4] or "").strip("/")
    name = f"{owner}/{repo}" + (f"@{ref}" if ref != "HEAD" else "") + (f"/{sub}" if sub else "")
    return {"id": "gh:" + name, "kind": "github", "name": name, "repo": f"{owner}/{repo}", "ref": ref, "sub": sub}


def header(text: str) -> tuple[dict, str]:
    """拆开 SKILL.md 的开头设置和正文，把常见的小出入改成能加载的样子。"""
    m = re.match(r"\ufeff?---\s*\n(.*?)\n---[ \t]*(?:\n|$)(.*)", text.replace("\r\n", "\n"), re.S)
    try:
        fm = yaml.safe_load(m[1]) if m else None
    except yaml.YAMLError:
        fm = None
    if not isinstance(fm, dict) or not NAME.fullmatch(str(fm.get("name") or "")) or len(str(fm["name"])) > 64 or not str(fm.get("description") or "").strip():
        raise ValueError("SKILL.md 开头缺少合格的 name 或 description")
    d = " ".join(str(fm["description"]).split())
    fm["description"] = d if len(d) <= 1024 else d[:1020] + "…"
    for k in ("allowed-tools", "allowed_tools"):
        if isinstance(fm.get(k), list):
            fm[k] = " ".join(map(str, fm[k]))
    if fm.get("compatibility") is not None:
        fm["compatibility"] = str(fm["compatibility"])[:500]
    if not isinstance(fm.get("metadata", {}), dict):
        fm.pop("metadata")
    return fm, m[2]


def digest(files) -> str:
    """文件名和内容合在一起的指纹，用来看有没有更新、你有没有改过。files：{相对路径: 内容指纹}"""
    return hashlib.sha256("\n".join(f"{k} {v}" for k, v in sorted(files.items())).encode()).hexdigest()


def of_dir(d: Path) -> str:
    return digest({str(p.relative_to(d)): hashlib.sha256(p.read_bytes()).hexdigest() for p in d.rglob("*") if p.is_file() and not p.is_symlink() and p.name != ".DS_Store"})


class Hub:
    def __init__(self, store):
        self.store, self.jobs, self.lock = store, {}, asyncio.Lock()

    # ---- 仓库 ----
    def repos(self) -> list[dict]:
        return self.store.get("skill_repos", [])

    def repo(self, id) -> dict:
        r = next((r for r in self.repos() if r["id"] == id), None)
        if not r:
            raise KeyError(id)
        return r

    def _set(self, id, **values):
        self.store.put("skill_repos", [{**r, **values} if r["id"] == id else r for r in self.repos()])

    def file(self, id, ext) -> Path:
        return DIR / (hashlib.sha256(id.encode()).hexdigest()[:20] + ext)

    def add(self, text) -> str:
        r = parse(text)
        if all(x["id"].lower() != r["id"].lower() for x in self.repos()):
            self.store.put("skill_repos", self.repos() + [{**r, "fetched": 0, "error": ""}])
        self.fetch(r["id"])
        return r["id"]

    def remove(self, id):
        self.store.put("skill_repos", [r for r in self.repos() if r["id"] != id])
        if job := self.jobs.pop(id, None):
            job.cancel()
        for ext in (".tgz", ".json", ".part"):
            self.file(id, ext).unlink(missing_ok=True)

    def fetch(self, id):
        self.repo(id)
        if not (id in self.jobs and not self.jobs[id].done()):
            self.jobs[id] = asyncio.create_task(self._fetch(self.repo(id)))

    def busy(self, id) -> bool:
        return id in self.jobs and not self.jobs[id].done()

    async def _fetch(self, r):
        DIR.mkdir(parents=True, exist_ok=True)
        try:
            if r["kind"] == "github":
                await self._download(r)
            index = await asyncio.to_thread(self._index, r)
            if not index:
                raise ValueError("里面没有找到技能（每个技能是一个带 SKILL.md 的文件夹）")
            self.file(r["id"], ".json").write_text(json.dumps(index, ensure_ascii=False))
            self._set(r["id"], fetched=time.time(), error="")
        except httpx.HTTPStatusError as e:
            self._set(r["id"], error="没有这个仓库或分支，也可能是私有的" if e.response.status_code == 404 else f"GitHub 返回 {e.response.status_code}")
        except httpx.HTTPError as e:
            self._set(r["id"], error=f"连不上 GitHub：{type(e).__name__}")
        except (OSError, ValueError, tarfile.TarError) as e:
            self._set(r["id"], error=str(e)[:300])

    async def _download(self, r):
        part, size = self.file(r["id"], ".part"), 0
        try:
            async with httpx.AsyncClient(timeout=60, follow_redirects=True) as http, http.stream("GET", f"https://codeload.github.com/{r['repo']}/tar.gz/{r['ref']}") as q:
                q.raise_for_status()
                with open(part, "wb") as f:
                    async for b in q.aiter_bytes(1 << 18):
                        size += len(b)
                        if size > MAX_PACK:
                            raise ValueError("这个仓库太大（超过 300 MB）。可以先自己下载，再添加本机文件夹")
                        f.write(b)
            os.replace(part, self.file(r["id"], ".tgz"))
        finally:
            part.unlink(missing_ok=True)

    # ---- 读仓库里的文件：(仓库内路径, 大小, 能否执行, 读取函数) ----
    def _files(self, r):
        if r["kind"] == "github":
            with tarfile.open(self.file(r["id"], ".tgz"), "r:gz") as t:
                for m in t:
                    path = m.name.partition("/")[2]                 # 去掉最外层的「仓库-分支」
                    if m.isfile() and path and not SKIP & set(path.split("/")) and ".." not in path.split("/") and (not r["sub"] or path.startswith(r["sub"] + "/")):
                        yield path, m.size, bool(m.mode & 0o100), lambda m=m: t.extractfile(m).read()
        else:
            root = Path(r["dir"])
            for base, dirs, names in os.walk(root):
                dirs[:] = [d for d in sorted(dirs) if d not in SKIP and len(Path(base).relative_to(root).parts) < 7]
                for n in names:
                    p = Path(base) / n
                    if p.is_file() and not p.is_symlink() and n != ".DS_Store":
                        s = p.stat()
                        yield p.relative_to(root).as_posix(), s.st_size, bool(s.st_mode & 0o100), p.read_bytes

    def _index(self, r) -> list[dict]:
        dirs = {p.rpartition("/")[0] for p, *_ in self._files(r) if p.rpartition("/")[2] == "SKILL.md"}
        def home(path):                                             # 文件属于最里层的那个技能
            d = path.rpartition("/")[0]
            while d not in dirs:
                if not d:
                    return None
                d = d.rpartition("/")[0]
            return d
        got = {d: {"files": {}, "size": 0, "text": ""} for d in dirs}
        for path, size, _, read in self._files(r):
            d = home(path)
            if d is None:
                continue
            g, rel = got[d], path[len(d):].lstrip("/")
            g["size"] += size
            if g["size"] > MAX_SKILL or len(g["files"]) >= MAX_FILES:
                g["big"] = True
                continue
            data = read()
            g["files"][rel] = hashlib.sha256(data).hexdigest()
            if rel == "SKILL.md" and size <= MAX_TEXT:
                g["text"] = data.decode("utf-8", "replace")
        out, seen = [], set()
        for d, g in sorted(got.items()):
            try:
                fm, _ = header(g["text"])
            except ValueError:
                continue
            h = digest(g["files"])
            if g.get("big") or (fm["name"], h) in seen:             # 同一个技能在仓库里放了几份，只列一次
                continue
            seen.add((fm["name"], h))
            out.append({"path": d, "name": fm["name"], "description": fm["description"], "hash": h, "files": len(g["files"])})
        return out

    def index(self, id) -> list[dict]:
        try:
            return json.loads(self.file(id, ".json").read_text())
        except (OSError, ValueError):
            return []

    # ---- 给界面 ----
    def installed(self) -> dict:
        return {n: v for n, v in self.store.get("skill_from", {}).items() if (SKILLS / n / "SKILL.md").is_file()}

    def listing(self) -> dict:
        mine, have, repos, skills = self.installed(), {p.parent.name for p in SKILLS.glob("*/SKILL.md")}, [], []
        for r in self.repos():
            idx = self.index(r["id"])
            repos.append({k: r[k] for k in ("id", "kind", "name", "fetched", "error")} | {"count": len(idx), "busy": self.busy(r["id"])})
            for s in idx:
                m = mine.get(s["name"])
                same = bool(m and m["repo"] == r["id"] and m["path"] == s["path"])
                skills.append({**s, "repo": r["id"], "from": r["name"], "state": ("update" if m["hash"] != s["hash"] else "installed") if same else "taken" if s["name"] in have else ""})
        return {"repos": repos, "skills": skills, "installed": {n: next((r["name"] for r in self.repos() if r["id"] == v["repo"]), v["repo"].partition(":")[2]) for n, v in mine.items()}}

    def find(self, id, path) -> tuple[dict, dict]:
        r, s = self.repo(id), next((s for s in self.index(id) if s["path"] == path), None)
        if not s:
            raise KeyError(path)
        return r, s

    def _collect(self, r, path) -> dict:
        others = [s["path"] for s in self.index(r["id"]) if s["path"] != path and (not path or s["path"].startswith(path + "/"))]
        out, total = {}, 0
        for p, size, run, read in self._files(r):
            if path and not p.startswith(path + "/") or any(p.startswith(o + "/") for o in others):
                continue
            total += size
            if total > MAX_SKILL or len(out) >= MAX_FILES:
                raise ValueError("这个技能太大")
            out[p[len(path):].lstrip("/")] = (read(), run)
        return out

    def view(self, id, path) -> dict:
        r, s = self.find(id, path)
        files = self._collect(r, path)
        text = files["SKILL.md"][0].decode("utf-8", "replace")
        fm, _ = header(text)
        code = [f for f, (b, run) in files.items() if run or b[:2] == b"#!" or f.endswith((".py", ".sh", ".js", ".ts", ".mjs", ".rb", ".ps1", ".command"))]
        return {**s, "text": text, "license": str(fm.get("license") or ""), "list": sorted(files), "code": sorted(code), "size": sum(len(b) for b, _ in files.values()),
                "url": f"https://github.com/{r['repo']}/tree/{r['ref']}/{path}" if r["kind"] == "github" else ""}

    # ---- 安装、卸载 ----
    async def install(self, id, path, force=False) -> str:
        async with self.lock:
            return await asyncio.to_thread(self._install, id, path, force)

    def _install(self, id, path, force):
        r, s = self.find(id, path)
        name, dst = s["name"], SKILLS / s["name"]
        old = self.installed().get(name)
        if dst.exists() and not force:
            if not old:
                raise FileExistsError(f"你已经有一个自己放进去的「{name}」。要换成仓库里的这个吗？")
            if of_dir(dst) != old["local"]:
                raise FileExistsError(f"你改过「{name}」里的内容，继续会用仓库里的版本盖掉。")
            if old["repo"] != id or old["path"] != path:
                raise FileExistsError(f"「{name}」是从别的地方装的，要换成这个吗？")
        files = self._collect(r, path)
        fm, body = header(files["SKILL.md"][0].decode("utf-8", "replace"))
        work = DIR / ("tmp-" + uuid.uuid4().hex)
        new = work / name
        try:
            for rel, (data, run) in files.items():
                p = new / rel
                if not p.resolve().is_relative_to(new.resolve()):
                    raise ValueError("文件路径不对：" + rel)
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(data)
                p.chmod(0o755 if run else 0o644)
            try:
                load_skill_from_dir(new)
            except Exception:                                       # 小毛病（说明太长之类）改好再试一次；正文不动
                (new / "SKILL.md").write_text("---\n" + yaml.safe_dump(fm, allow_unicode=True, sort_keys=False, width=1000) + "---\n" + body, encoding="utf-8")
                try:
                    load_skill_from_dir(new)
                except Exception as e:
                    raise ValueError("这个技能的格式不对，装不了：" + " ".join(str(e).split())[:200]) from None
            local = of_dir(new)
            SKILLS.mkdir(parents=True, exist_ok=True)
            if dst.exists():
                self._away(name)
            os.replace(new, dst)
        finally:
            shutil.rmtree(work, ignore_errors=True)
        self.store.put("skill_from", {**self.installed(), name: {"repo": id, "path": path, "hash": s["hash"], "local": local}})
        return name

    def _away(self, name):
        """挪到 removed-skills，不直接删，后悔了还能找回来。"""
        GONE.mkdir(parents=True, exist_ok=True)
        to = GONE / f"{name}-{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:4]}"
        os.replace(SKILLS / name, to)
        return to

    async def uninstall(self, name) -> str:
        if not NAME.fullmatch(name) or not (SKILLS / name).is_dir():
            raise KeyError(name)
        async with self.lock:
            to = await asyncio.to_thread(self._away, name)
        self.store.put("skill_from", {n: v for n, v in self.store.get("skill_from", {}).items() if n != name})
        self.store.put("disabled", [x for x in self.store.get("disabled", []) if x != "skill:" + name])
        return str(to)
