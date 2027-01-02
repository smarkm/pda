"""设置里的「能力」清单：按当前配置实时生成，不另外维护一份说明。"""
import inspect, sys

from google.adk.skills import list_skills_in_dir

from . import config, logs, tools

# id 用来记开关。(工具组, 名称, 工具名, 说明)
BASIC = [
    ("files", "读文件", ["read_file"], "文字、代码、Excel、Word、PDF（扫描版 PDF 读不了）。读密钥一类的文件会先问你"),
    ("files", "找文件", ["list_files", "search_files"], "列出文件夹、按内容搜索"),
    ("files", "写和改文件", ["write_file", "edit_file"], "显示改了哪里，每处都能撤销。写临时文件不用确认"),
    ("shell", "执行命令", ["run_command"], ""),
    ("web", "打开网页", ["fetch_url"], "读一个链接的正文"),
    ("web", "搜索网络", ["web_search"], ""),
]
# 不靠模型、自己动手用的功能
APP = [
    ("项目", "把对话、文件夹和项目说明放在一起", "左侧「项目」旁的 ＋"),
    ("定时任务", "每天、每周或隔几小时自动跑一次，结果是一个新对话", "左侧「定时任务」"),
    ("看板", "待办、资讯、行情、算力、网站访问，也能放定时任务的结果。眼睛图标可以把内容磨砂，方便截图和共享屏幕", "左侧「看板」，⌘⇧B 全部磨砂"),
    ("文件面板", "浏览、搜索、预览文件，查看和撤销改动", "⌘⇧E"),
    ("搜索对话", "按标题或聊过的内容找对话，回车打开，直接跳到提到的地方", "⌘P"),
    ("查找", "在当前对话里查找，折叠的步骤里也能搜到", "⌘F，⌘G 下一个"),
    ("引用文件", "把文件带进消息里", "输入框打 @"),
    ("重试和编辑", "换个模型重新答，或改一下问题从那里重来；模型会忘掉后面的内容", "鼠标停在你的消息上"),
    ("语音", "听写：说的话变成文字；语音聊天：说完自动答，念出来。识别在本机", "输入框下的麦克风和声波，⌘⇧M"),
    ("技能仓库", "添加 GitHub 仓库或本机文件夹，搜索、看内容、安装技能", "设置 → 能力 → 技能"),
    ("日志", "看出了什么问题，可以只看警告和错误、搜索、复制", "设置 → 日志"),
    ("系统通知", "做完或等你确认时提醒，点一下回到那个对话", "设置 → 通知"),
    ("终端", "你自己用的终端，助手碰不到。把标签拖到边上可以左右、上下分屏；可以铺满整个窗口", "⌃`，分屏 ⌘D / ⇧⌘D，铺满 ⇧⌘↩"),
    ("文件夹和工具", "给单个对话加文件夹、开关工具", "输入框左下的 ＋"),
    ("切换模型", "对话中途也能换；连不上的会变灰", "输入框下的模型菜单"),
]


def tool_id(name: str) -> str:
    """工具名 → 开关 id。基础能力里几个工具合用一个开关。"""
    return next((names[0] for _, _, names, _ in BASIC if name in names), "tool:" + name)


def listing(c: config.Config, off=()) -> dict:
    """off 是用户关掉的能力 id。"""
    def row(id, group, name, names, what, broken=""):
        rules = {c.permission(n) for n in names}
        able = [a for a in c.assistants if a.tools]            # 本来就不带工具的不算
        who = [a.name for a in able if group in a.tools]
        return {"id": id, "name": name, "what": what, "broken": broken or ("" if who else "还没有助手启用它"), "on": id not in off,
                "mode": rules.pop() if len(rules) == 1 else "mixed", "who": [] if len(who) == len(able) else who}

    basic = []
    for group, name, names, what in BASIC:
        broken = ""
        if name == "执行命令":
            boxed, broken = c.shell.sandbox, tools.sandbox_problem() if c.shell.sandbox else ""
            what = ("只能改当前文件夹、你加的可写文件夹和临时目录" if boxed else "没有写入限制") + ("，不能联网" if boxed and not c.shell.network else "") + f"。最长 {c.shell.timeout} 秒" + ("。只读取、分析或只写 .tmp 的命令不用确认，在断网的更严的沙箱里跑" if boxed and c.shell.safe else "")
        if name == "搜索网络":
            p = c.search.provider
            what = "" if p == "none" else f"用 {tools.ENGINES[p]}"
            if p == "none":
                broken = "还没设置搜索服务。在配置文件的 search 里选 tavily、brave 或 searxng"
            elif p != "searxng" and not config.get_key(p):
                broken = f"还没填 {p} 的密钥"
            elif p == "searxng" and not c.search.url:
                broken = "配置文件的 search 里还没填 url"
        basic.append(row(names[0], group, name, names, what, broken))

    bad = []
    found = list_skills_in_dir(config.HOME / "skills", on_error=lambda n, e: bad.append(n))
    skills = [{**row("skill:" + n, "skills", n, ["load_skill"], found[n].description), "mode": ""} for n in sorted(found)]
    mcp = []
    for n in c.mcp:
        rules = {v for k, v in c.permissions.items() if k.startswith(n + "_")} | {c.permission(n + "_\0")}
        mcp.append({**row("mcp:" + n, "mcp:" + n, n, [n], "用 Claude 桌面版里的启动方式" if c.mcp[n].import_from else c.mcp[n].url.split("?")[0] if c.mcp[n].url else logs.clean(" ".join([c.mcp[n].command, *c.mcp[n].args]))[:120]), "mode": rules.pop() if len(rules) == 1 else "mixed"})
    fns, errors = tools.custom_tools()
    custom = [row("tool:" + f.__name__, "custom", f.__name__, [f.__name__], (inspect.getdoc(f) or "没有说明").split("\n")[0]) for f in fns]
    return {"groups": [
        {"id": "basic", "name": "基础", "items": basic},
        {"id": "skills", "name": "技能", "items": skills, "folder": str(config.HOME / "skills"), "empty": "还没有技能。从下面的仓库里装，或者自己写：每个技能是一个文件夹，里面放 SKILL.md", "error": "格式不对、没加载：" + "、".join(bad) if bad else ""},
        {"id": "mcp", "name": "工具服务", "items": mcp, "empty": "还没有。点「添加工具服务」，把服务商给的 JSON 粘贴进来就行"},
        {"id": "custom", "name": "自己写的", "items": custom, "folder": str(config.HOME / "tools"), "empty": "还没有。把 Python 文件放进去，里面的函数就是工具", "error": "没加载成功：" + "；".join(errors) if errors else ""},
    ], "app": [{"name": n, "what": w, "where": k} for n, w, k in APP]}
