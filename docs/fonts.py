"""重新生成标题字体：改了中文标题后运行。需要 pip install fonttools brotli 和 npm i @fontsource/zcool-qingke-huangyou
python docs/fonts.py <node_modules 路径>"""
import re, sys
from pathlib import Path
from fontTools import merge, subset
from fontTools.ttLib import TTFont

here, src = Path(__file__).parent, Path(sys.argv[1]) / "@fontsource/zcool-qingke-huangyou/files"
page = re.sub(r"<style>.*?</style>|<!--.*?-->", "", (here.parent / "site/template.html").read_text("utf-8"), flags=re.S)
want = {ord(c) for c in page if "\u3000" <= c <= "\uffef"}
parts = []
for f in sorted(src.glob("*-400-normal.woff2")) + sorted(src.glob("*-normal-*.woff2")):
    font = TTFont(f); hit = want & set(font.getBestCmap())
    if not hit: continue
    want -= hit; s = subset.Subsetter(subset.Options(layout_features=[], notdef_outline=True)); s.populate(unicodes=hit); s.subset(font); font.flavor = None
    p = Path("/tmp") / f"hy{len(parts)}.ttf"; font.save(p); parts.append(str(p))
out = merge.Merger().merge(parts); out.flavor = "woff2"; out.save(here / "fonts/huangyou.woff2"); print("字数", len(out.getBestCmap()), "缺", "".join(map(chr, want)))
