"""找出界面上所有要翻译的中文，和词典对照。直接运行会列出还没译的：python tests/words.py"""
import ast, json, re, sys
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).parents[1]
HAN = re.compile(r"[\u4e00-\u9fff]")
MARK = re.compile(r"[\u3001-\u303f\u4e00-\u9fff\uff01-\uff5e\u3000]")
# 引擎里不显示在界面上的：给模型的提示词和工具结果、写进文件的内容、命令行说明
HIDDEN = ("用户停掉的活", "\n\n（系统消息", "\n还没做完的人", "还没动手", "（没做完）", "用户手动停掉", "看看我发的图片", "（这里有一张较早的图片", "（用户在这里贴了图片", "用户断掉之前", "停掉了", "其他人会继续", "。缺少的模块可能", "安全模式里被拦下", "（系统消息，", "这是用户刚才插的话", "刚开始", "没有这件活，", "没有这个人。", "（没有文字结果）", "用户停掉了", "这次已经派了", "这个人已经不在", "没有开工：", "派给谁，", "完整的任务说明", "让同一个人接着改", "你是「{0}」的总管", "你是{0}。{1}", "你手下有这些人", "用用户使用的语言", "「{0}」的「{1}」", "「{0}」的组长", "」，由他分给", "\n  （有组长", "派活给手下", "安全模式（能改文件", "技能「{}」", "工具 {}", "工具服务 {}", "\n\n（用户用斜杠", "、搜索网络", "外部工具服务", "已经带上了，", "技能（做某类事", "还有这些工具没带上", "现在没有联网搜索", "读写文件（含", "用户自己写的工具", "没有这个名字，", "配置里没用过的云端示例", "云端示例没有清理", "你是 PDA", "用用户使用的语言", "这条命令没有问用户", "文件太多", "结果和预期不符", "没有通过检查，", "已通过检查，", "不支持需要交互", "\n\n用户装了这些技能", "\n技能都放在", " 等", "用户还添加了这些", "\n\n这个对话属于", "\n\n现在没有联网", "\n\n用户正在用语音", "# PDA 的临时文件", "{0}\n\n…（中间省略", "用 {0} 搜索网页，", "只回复 OK", "UPDATE sessions",
          "UPDATE schedules", "--- 第 ", "#错误", "。先把这个原因", "用浏览器打开", "由桌面外壳启动", "对话 %s", "工具 %s", "面板「%s」", "\n[退出码", "，原因：", "（只读）", "启动时指定的模型", "，定时任务")


def script(s):
    """$t('…') 和 $t`…${x}…` 里的原文；模板里再套的也算。"""
    out, i = [], 0
    def template(i):                                    # i 指向反引号后一位，返回 (原文, 结束位置)
        key, n = "", 0
        while s[i] != "`":
            if s[i] == "\\": key += {"n": "\n"}.get(s[i + 1], s[i + 1]); i += 2
            elif s.startswith("${", i):
                key += "{%d}" % n; n += 1; i += 2; deep = 1
                while True:
                    if s[i] in "'\"":
                        q = s[i]; i += 1
                        while s[i] != q: i += 2 if s[i] == "\\" else 1
                    elif s[i] == "`": i = template(i + 1)[1] - 1
                    elif s[i] == "{": deep += 1
                    elif s[i] == "}":
                        deep -= 1
                        if not deep: break
                    i += 1
                i += 1
            else: key += s[i]; i += 1
        return key, i + 1
    for m in re.finditer(r"\$t(`|\('((?:[^'\\]|\\.)*)'\))", s):
        out.append(template(m.end())[0] if m[1] == "`" else re.sub(r"\\(.)", lambda x: {"n": "\n"}.get(x[1], x[1]), m[2]))
    return out


def page(s):
    out = []
    class P(HTMLParser):
        def handle_data(self, d): out.append(d.strip())
        def handle_starttag(self, tag, attrs): out.extend(v.strip() for k, v in attrs if k in ("title", "placeholder", "aria-label") and v)
    P().feed(s)
    return [x for x in out if MARK.search(x)]


def engine(s):
    tree, skip, out = ast.parse(s), set(), []
    for n in ast.walk(tree):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Module)) and n.body and isinstance(n.body[0], ast.Expr): skip.add(id(n.body[0].value))
        if isinstance(n, ast.JoinedStr): skip |= {id(v) for v in n.values}
    for n in ast.walk(tree):
        if id(n) in skip: continue
        if isinstance(n, ast.Constant) and isinstance(n.value, str): k = n.value
        elif isinstance(n, ast.JoinedStr):
            i = iter(range(99)); k = "".join(v.value if isinstance(v, ast.Constant) else "{%d}" % next(i) for v in n.values)
        else: continue
        if HAN.search(k) and not k.startswith(HIDDEN) and "%s" not in k: out.append(k)
    return out


def words():
    st, out = ROOT / "pda/static", []
    for f in [*sorted(st.glob("*.js")), *sorted((ROOT / "desktop").glob("*.js"))]:
        if f.name != "i18n.js" and len(t := f.read_text(encoding="utf-8")) < 90000 or f.name == "app.js": out += script(f.read_text(encoding="utf-8"))
    other = re.search(r"const OTHER = \{(.*?)\n  \};", (st / "i18n.js").read_text(encoding="utf-8"), re.S)[1]
    out += re.findall(r"': '([^']*)'", other)                       # 不是 macOS 时换的说法
    out += page((st / "index.html").read_text(encoding="utf-8"))
    for f in [*sorted((ROOT / "pda").glob("*.py")), *sorted((ROOT / "pda/panel_scripts").glob("*.py"))]:
        out += engine(f.read_text(encoding="utf-8"))
    import yaml
    for t in yaml.safe_load((ROOT / "pda/org_templates.yaml").read_text(encoding="utf-8")):      # 团队模板
        people = [t["chief"], *(x for g in t["teams"] for x in [g, g.get("lead") or {}, *g["members"]])]
        out += [t["name"], t["about"], *(p[k] for p in people for k in ("name", "duty") if p.get(k))]
    out += re.findall(r"^\s+name: (.*[\u4e00-\u9fff].*)$", (ROOT / "pda/default_config.yaml").read_text(encoding="utf-8"), re.M)
    return list(dict.fromkeys(out))


def missing(lang):
    d = json.loads((ROOT / f"pda/static/lang/{lang}.json").read_text(encoding="utf-8"))
    return [w for w in words() if w not in d]


if __name__ == "__main__":
    for f in sorted((ROOT / "pda/static/lang").glob("*.json")):
        miss = missing(f.stem); print(f.stem, "还差", len(miss)); [print(" ", json.dumps(w, ensure_ascii=False)) for w in miss]
