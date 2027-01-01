"""生成官网：site/template.html 是模板（中文原文，英文写在 data-en），产出 docs/ 里的英文版、中文版、robots.txt 和 sitemap.xml。
改完模板运行 python site/build.py。每种语言有自己的网址，搜索引擎才都收得到。"""
import html, json, re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SITE, REPO = "https://pda.freecoop.net/", "https://github.com/smarkm/pda"
GA = "G-JC7CWVF49M"      # Google 统计，只在 SITE 这个域名上加载；复制去用时换成你自己的，留空就不加
LANGS = {
    "en": dict(path="", base="", img="en", locale="en_US", name="English", film="PDA: build the assistant you want", title="PDA: open-source AI assistant you build yourself",
               desc="An open-source desktop AI assistant for macOS and Linux. Run local models with Ollama or MLX, bring your own skills and tools, build agent teams, and approve changes before they happen."),
    "zh-CN": dict(path="zh/", base="../", img="zh", locale="zh_CN", name="中文", film="PDA 宣传片：你的助手，你来捏", title="PDA：开源的个人 AI 助手，你来捏",
                  desc="开源的桌面 AI 助手，支持 macOS 和 Linux。用 Ollama、MLX 跑本地模型，敏感资料可以不出你的网络；技能、工具、权限和多 agent 团队都由你定，动手前先问你。"),
}

ANALYTICS = f"""<script>
if (location.hostname === '{SITE.split("/")[2]}') {{ const s = document.createElement('script'); s.async = true; s.src = 'https://www.googletagmanager.com/gtag/js?id={GA}'; document.head.append(s);
  window.dataLayer = []; window.gtag = function () {{ dataLayer.push(arguments); }}; gtag('js', new Date()); gtag('config', '{GA}'); }}
</script>"""


def head(lang, x):
    e = html.escape; url = SITE + x["path"]
    data = {"@context": "https://schema.org", "@type": "SoftwareApplication", "name": "PDA", "alternateName": "Personal Digital Assistant", "description": x["desc"], "url": url, "image": SITE + "share.png", "inLanguage": lang,
            "applicationCategory": "UtilitiesApplication", "operatingSystem": "macOS, Linux", "license": "https://www.apache.org/licenses/LICENSE-2.0", "sameAs": REPO, "offers": {"@type": "Offer", "price": "0", "priceCurrency": "USD"}}
    film = {"@context": "https://schema.org", "@type": "VideoObject", "name": x["film"], "description": x["desc"], "inLanguage": lang, "duration": "PT3M", "uploadDate": "2027-01-01T12:00:00+08:00", "thumbnailUrl": f"{SITE}film/pda-{x['img']}.webp", "contentUrl": f"{SITE}film/pda-{x['img']}.mp4"}
    return "\n".join([f"<title>{e(x['title'])}</title>", f'<meta name="description" content="{e(x["desc"])}">', f'<link rel="icon" href="{x["base"]}icon.svg">', f'<link rel="canonical" href="{url}">',
                      *(f'<link rel="alternate" hreflang="{k}" href="{SITE + v["path"]}">' for k, v in LANGS.items()), f'<link rel="alternate" hreflang="x-default" href="{SITE}">',
                      f'<meta property="og:type" content="website"><meta property="og:site_name" content="PDA"><meta property="og:locale" content="{x["locale"]}"><meta property="og:url" content="{url}"><meta property="og:title" content="{e(x["title"])}"><meta property="og:description" content="{e(x["desc"])}">',
                      f'<meta property="og:image" content="{SITE}share.png"><meta property="og:image:width" content="1200"><meta property="og:image:height" content="630"><meta name="twitter:card" content="summary_large_image">',
                      f'<script type="application/ld+json">{json.dumps([data, film], ensure_ascii=False)}</script>', *([ANALYTICS] if GA else [])])


def build() -> dict[str, str]:
    src, out = (ROOT / "site/template.html").read_text("utf-8"), {}
    for lang, x in LANGS.items():
        other, y = next((k, v) for k, v in LANGS.items() if k != lang)
        t = re.sub(r'(<[^<>]*?) data-en="([^"]*)"([^<>]*>)([^<]*)', lambda m: m[1] + m[3] + (m[2] if lang == "en" else m[4]), src)
        t = re.sub(r"<!--zh-->(.*?)<!--/zh-->\n?", r"\1" if lang == "zh-CN" else "", t, flags=re.S)      # 只给中文页的内容
        for k, v in {"head": head(lang, x), "lang": lang, "base": x["base"], "img": x["img"], "other-href": x["base"] + y["path"] or "./", "other-lang": other, "other-name": y["name"], "film-name": x["film"]}.items():
            t = t.replace(f"<!--{k}-->", v)
        out[x["path"] + "index.html"] = t
    alt = "".join(f'<xhtml:link rel="alternate" hreflang="{k}" href="{SITE + v["path"]}"/>' for k, v in LANGS.items())
    out["sitemap.xml"] = '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:xhtml="http://www.w3.org/1999/xhtml">\n' + "".join(f"<url><loc>{SITE + v['path']}</loc>{alt}</url>\n" for v in LANGS.values()) + "</urlset>\n"
    out["robots.txt"] = f"User-agent: *\nAllow: /\n\nSitemap: {SITE}sitemap.xml\n"
    return out


if __name__ == "__main__":
    for name, text in build().items():
        p = ROOT / "docs" / name; p.parent.mkdir(exist_ok=True); p.write_text(text, "utf-8"); print(p.relative_to(ROOT))
