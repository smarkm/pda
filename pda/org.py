"""组织架构：一个总管带几个团队，每队几个成员（可以有组长）。用户只跟总管说话，总管用 assign 派活。

一套架构一个文件：~/.pda/orgs/<id>.yaml。换一套架构就换一种干活方式，文件可以直接发给别人用。
对话里的助手写成 org:<id>；被派出去的人是 org:<id>/<团队> 或 org:<id>/<团队>/<成员>，各有自己的子对话。
"""
import re, time
from pathlib import Path
from typing import Optional

import yaml
from pydantic import BaseModel, Field, field_validator, model_validator

from .config import HOME, Assistant, Strict, problems

DIR = HOME / "orgs"
TOOLS = ["files", "shell", "web", "skills"]


class Person(Strict):
    duty: str = Field("", max_length=4000)
    model: Optional[str] = None               # 不写就跟总管用同一个
    tools: list[str] = TOOLS
    local: bool = False                       # 只准用本地模型，选了云端的就不开工


class Named(Person):
    name: str = Field(min_length=1, max_length=40)

    @field_validator("name")
    @classmethod
    def plain(cls, v):
        v = v.strip()
        if not v or "/" in v:
            raise ValueError("名字不能是空的，也不能有斜杠")
        return v


class Team(Named):
    tools: list[str] = []                     # 团队本身不用；组长的写在 lead 里
    lead: Optional[Person] = None             # 没有组长时，由总管直接给成员派活
    members: list[Named] = Field(min_length=1, max_length=12)

    @model_validator(mode="after")
    def once(self):
        if len({m.name for m in self.members}) != len(self.members):
            raise ValueError(f"「{self.name}」里有重名的成员")
        return self


class Org(Strict):
    name: str = Field(min_length=1, max_length=40)
    about: str = Field("", max_length=300)
    chief: Person = Person()
    teams: list[Team] = Field([], max_length=12)

    @model_validator(mode="after")
    def once(self):
        if len({t.name for t in self.teams}) != len(self.teams):
            raise ValueError("有重名的团队")
        return self


def valid_id(id: str) -> bool:
    return bool(re.fullmatch(r"[a-z0-9][a-z0-9-]{0,40}", id or ""))


def load(id: str) -> Org | None:
    if not valid_id(id) or not (p := DIR / f"{id}.yaml").is_file():
        return None
    return Org.model_validate(yaml.safe_load(p.read_text("utf-8")) or {})


def everything() -> tuple[dict[str, Org], list[str]]:
    """返回 (能用的, 读不了的说明)。"""
    out, bad = {}, []
    for p in sorted(DIR.glob("*.yaml"), key=lambda p: p.stem) if DIR.is_dir() else []:
        try:
            if o := load(p.stem):
                out[p.stem] = o
        except Exception as e:
            bad.append(f"{p.name}：{problems(e)}")
    return out, bad


def save(id: Optional[str], o: Org) -> str:
    DIR.mkdir(parents=True, exist_ok=True)
    if not id:
        id = f"org-{int(time.time() * 1000):x}"
    if not valid_id(id):
        raise ValueError("架构的文件名不对")
    tmp = DIR / f".{id}.tmp"
    tmp.write_text(yaml.safe_dump(o.model_dump(exclude_defaults=True), allow_unicode=True, sort_keys=False), "utf-8")
    tmp.replace(DIR / f"{id}.yaml")
    return id


def remove(id: str):
    """不直接删，挪到 removed-orgs。"""
    p = DIR / f"{id}.yaml"
    if valid_id(id) and p.is_file():
        away = HOME / "removed-orgs"
        away.mkdir(exist_ok=True)
        p.rename(away / f"{id}-{int(time.time())}.yaml")


def templates() -> list[dict]:
    return yaml.safe_load((Path(__file__).parent / "org_templates.yaml").read_text("utf-8"))


class Job(BaseModel):
    to: str = Field(description="派给谁，照名单上的写法")
    task: str = Field(description="完整的任务说明：要什么、背景、相关文件路径、交付成什么样")
    id: Optional[str] = Field(None, description="让同一个人接着改时，填他上次结果里的 id；新的活不填")


class Post:
    """架构里的一个位置：是谁、能给谁派活。"""
    def __init__(self, id: str, org: Org, path: list[str]):
        self.id, self.org, self.path = id, org, path
        self.team = next((t for t in org.teams if t.name == path[0]), None) if path else None
        member = next((m for m in self.team.members if m.name == path[1]), None) if self.team and len(path) == 2 else None
        self.who = org.chief if not path else member if len(path) == 2 else self.team and self.team.lead
        self.title = org.name if not path else " / ".join(path)

    def reach(self) -> dict[str, tuple[str, Person]]:
        """能派活的对象：叫法 → (对话里助手的写法, 那个人)。"""
        if not self.path:
            out = {}
            for t in self.org.teams:
                if t.lead:
                    out[t.name] = (f"{self.id}/{t.name}", t.lead)
                else:
                    out |= {f"{t.name}/{m.name}": (f"{self.id}/{t.name}/{m.name}", m) for m in t.members}
            return out
        if len(self.path) == 1 and self.team and self.team.lead:
            return {m.name: (f"{self.id}/{self.team.name}/{m.name}", m) for m in self.team.members}
        return {}

    def chart(self) -> str:
        line = lambda name, duty, pad="": f"{pad}- {name}" + (f"：{' '.join(duty.split())[:300]}" if duty.strip() else "")
        if self.path:
            return "\n".join(line(m.name, m.duty) for m in self.team.members)
        rows = []
        for t in self.org.teams:
            if t.lead:
                rows += [line(t.name, t.duty) + "\n  （有组长，整件事交给「" + t.name + "」，由他分给：" + "、".join(m.name for m in t.members) + "）"]
            else:
                rows += [line(t.name, t.duty)] + [line(f"{t.name}/{m.name}", m.duty, "  ") for m in t.members]
        return "\n".join(rows)

    def prompt(self) -> str:
        duty = self.who.duty.strip()
        if not self.path:
            head = f"你是「{self.org.name}」的总管，用户只跟你说话。{duty}\n"
        else:
            name = f"「{self.team.name}」的组长" if len(self.path) == 1 else f"「{self.team.name}」的「{self.path[1]}」"
            head = (f"你是{name}。{duty}\n上级交给你一件事，做完直接给结果。你看不到之前的对话，也不能反问；缺信息就按最合理的理解做，并写明是怎么理解的。"
                    f"你的临时文件放 .tmp/{slug(self.path)}/，别动别人的。最后写清楚：结论、依据或来源、做好的文件路径、没把握或没做完的地方。不要客套。\n")
        if not self.reach():
            return head
        return head + f"""你手下有这些人，用 assign 派活：
{self.chart()}
派活的规矩：
- 怎么分工、派给谁由你决定，直接派，不用先问用户同不同意，也不用报计划。只有目标不清楚、猜错了会白做时才问。
- 一两步就能做完的、闲聊，自己来，不要派。每派一个人都要多花时间和 token，人够用就行。
- 互不依赖的活一次派出去，会同时做；有先后的，等前一个的结果回来再派下一个。
- 他们看不到你和用户的对话，每件活都要写清楚：要什么、背景、相关文件的路径、交付成什么样。
- 不要让几个人同时改同一个文件。
- 结果回来后你要核对。有缺漏或互相矛盾，就带上 id 让他接着改，不要照单全收。有负责检查的人时，重要的成品先给他看。
- 等结果时用户可能插话（结果里的 user_says），先简短回答他。问进度就照 still_working 里写的说，不要编。
- 最后由你给出完整的回答：结论、文件在哪里、还有什么没把握。不用复述谁做了什么。
"""


def slug(path) -> str:
    return re.sub(r"[^\w\-]+", "-", "-".join(path)).strip("-") or "team"


def post(assistant: str) -> Post | None:
    """org:<id>/<团队>/<成员> → 位置。架构改过、人不在了时返回 None。"""
    if not (assistant or "").startswith("org:"):
        return None
    id, *path = assistant[4:].split("/")
    try:
        o = load(id)
    except Exception:
        return None
    p = o and len(path) <= 2 and Post("org:" + id, o, path)
    return p if p and p.who else None


def assistant(p: Post) -> Assistant:
    return Assistant(id="/".join([p.id, *p.path]), name=p.title, model=p.who.model, tools=p.who.tools, instruction=p.prompt())
