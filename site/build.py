"""生成官网：site/template.html 是模板（中文原文，英文写在 data-en），产出 docs/ 里的英文版、中文版、robots.txt 和 sitemap.xml。
改完模板运行 python site/build.py。每种语言有自己的网址，搜索引擎才都收得到。"""
import html, json, re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SITE, REPO = "https://pda.freecoop.net/", "https://github.com/smarkm/pda"
LANGS = {
    "en": dict(path="", base="", img="en", locale="en_US", name="English", hint="Read this page in English", title="PDA: open-source AI assistant you build yourself",
               desc="An open-source desktop AI assistant for macOS and Linux. Run local models with Ollama or MLX, bring your own skills and tools, build agent teams, and approve changes before they happen."),
    "zh-CN": dict(path="zh/", base="../", img="zh", locale="zh_CN", name="中文", hint="看中文版", title="PDA：开源的个人 AI 助手，你来捏",
                  desc="开源的桌面 AI 助手，支持 macOS 和 Linux。用 Ollama、MLX 跑本地模型，敏感资料可以不出你的网络；技能、工具、权限和多 agent 团队都由你定，动手前先问你。"),
}


def head(lang, x):
    e = html.escape; url = SITE + x["path"]
    data = {"@context": "https://schema.org", "@type": "SoftwareApplication", "name": "PDA", "alternateName": "Personal Digital Assistant", "description": x["desc"], "url": url, "image": SITE + "share.png", "inLanguage": lang,
            "applicationCategory": "UtilitiesApplication", "operatingSystem": "macOS, Linux", "license": "https://www.apache.org/licenses/LICENSE-2.0", "sameAs": REPO, "offers": {"@type": "Offer", "price": "0", "priceCurrency": "USD"}}
    return "\n".join([f"<title>{e(x['title'])}</title>", f'<meta name="description" content="{e(x["desc"])}">', f'<link rel="icon" href="{x["base"]}icon.svg">', f'<link rel="canonical" href="{url}">',
                      *(f'<link rel="alternate" hreflang="{k}" href="{SITE + v["path"]}">' for k, v in LANGS.items()), f'<link rel="alternate" hreflang="x-default" href="{SITE}">',
                      f'<meta property="og:type" content="website"><meta property="og:site_name" content="PDA"><meta property="og:locale" content="{x["locale"]}"><meta property="og:url" content="{url}"><meta property="og:title" content="{e(x["title"])}"><meta property="og:description" content="{e(x["desc"])}">',
                      f'<meta property="og:image" content="{SITE}share.png"><meta property="og:image:width" content="1200"><meta property="og:image:height" content="630"><meta name="twitter:card" content="summary_large_image">',
                      f'<script type="application/ld+json">{json.dumps(data, ensure_ascii=False)}</script>'])


def build() -> dict[str, str]:
    src, out = (ROOT / "site/template.html").read_text("utf-8"), {}
    for lang, x in LANGS.items():
        other, y = next((k, v) for k, v in LANGS.items() if k != lang)
        t = re.sub(r'(<[^<>]*?) data-en="([^"]*)"([^<>]*>)([^<]*)', lambda m: m[1] + m[3] + (m[2] if lang == "en" else m[4]), src)
        for k, v in {"head": head(lang, x), "lang": lang, "base": x["base"], "img": x["img"], "other-href": x["base"] + y["path"] or "./", "other-lang": other, "other-name": y["name"], "other-hint": y["hint"]}.items():
            t = t.replace(f"<!--{k}-->", v)
        out[x["path"] + "index.html"] = t
    alt = "".join(f'<xhtml:link rel="alternate" hreflang="{k}" href="{SITE + v["path"]}"/>' for k, v in LANGS.items())
    out["sitemap.xml"] = '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:xhtml="http://www.w3.org/1999/xhtml">\n' + "".join(f"<url><loc>{SITE + v['path']}</loc>{alt}</url>\n" for v in LANGS.values()) + "</urlset>\n"
    out["robots.txt"] = f"User-agent: *\nAllow: /\n\nSitemap: {SITE}sitemap.xml\n"
    return out


if __name__ == "__main__":
    for name, text in build().items():
        p = ROOT / "docs" / name; p.parent.mkdir(exist_ok=True); p.write_text(text, "utf-8"); print(p.relative_to(ROOT))
