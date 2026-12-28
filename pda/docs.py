"""把 Excel、Word、PDF 读成文字或表格，给助手和预览用。"""
import datetime
from pathlib import Path

SHEET, WORD, PDF = (".xlsx", ".xlsm", ".xltx", ".xls"), (".docx",), (".pdf",)
MAX_BYTES = 60_000_000


def is_doc(p: Path) -> bool:
    return p.suffix.lower() in SHEET + WORD + PDF


def cell(v) -> str:
    if v is None:
        return ""
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    if isinstance(v, float):
        return str(int(v)) if v.is_integer() and abs(v) < 1e15 else repr(round(v, 10))
    if isinstance(v, datetime.datetime):
        return v.strftime("%Y-%m-%d") if v.time() == datetime.time() else v.strftime("%Y-%m-%d %H:%M:%S")
    return " ".join(str(v).split())


def _trim(rows):
    """去掉末尾的空行和空列。"""
    while rows and not any(rows[-1]):
        rows.pop()
    width = max((i + 1 for r in rows for i, c in enumerate(r) if c), default=0)
    return [r[:width] + [""] * (width - len(r[:width])) for r in rows]


def sheets(p: Path) -> list[dict]:
    """[{name, rows}]，rows 是字符串表格。"""
    if p.stat().st_size > MAX_BYTES:
        raise ValueError("文件太大，读不了")
    head = p.open("rb").read(8)
    if head.startswith(b"PK"):
        import openpyxl
        wb = openpyxl.load_workbook(p, read_only=True, data_only=True)
        try:
            return [{"name": s.title, "rows": _trim([[cell(c) for c in r] for r in s.iter_rows(values_only=True)])} for s in wb.worksheets]
        finally:
            wb.close()
    if head.startswith(b"\xd0\xcf\x11\xe0") or head[:1] == b"\x09":
        import xlrd
        try:
            wb = xlrd.open_workbook(str(p), logfile=open("/dev/null", "w"))
        except xlrd.XLRDError as e:
            raise ValueError("文件有密码，读不了" if "encrypt" in str(e).lower() else f"这个 Excel 文件读不了：{e}")
        def value(c):
            if c.ctype == xlrd.XL_CELL_DATE:
                try:
                    return cell(xlrd.xldate_as_datetime(c.value, wb.datemode))
                except Exception:
                    return cell(c.value)
            if c.ctype == xlrd.XL_CELL_BOOLEAN:
                return cell(bool(c.value))
            return "#错误" if c.ctype == xlrd.XL_CELL_ERROR else cell(c.value)
        return [{"name": s.name, "rows": _trim([[value(c) for c in s.row(i)] for i in range(s.nrows)])} for s in wb.sheets()]
    # 不少系统导出的 .xls 其实是网页表格或制表符文本
    raw = p.read_bytes()
    text = next((raw.decode(e) for e in ("utf-8-sig", "utf-16", "gb18030") if _ok(raw, e)), None)
    if text is None:
        raise ValueError("认不出这个文件的格式")
    if "<table" in text.lower():
        from lxml import html
        tables = html.fromstring(text.encode("utf-8"), parser=html.HTMLParser(encoding="utf-8")).iter("table")
        return [{"name": f"表 {i}", "rows": _trim([[cell(c.text_content()) for c in r.iter("td", "th")] for r in t.iter("tr")])} for i, t in enumerate(tables, 1)]
    if "<" in text[:20]:
        raise ValueError("认不出这个文件的格式，请用 Excel 另存为 .xlsx 再试")
    import csv
    return [{"name": p.stem, "rows": _trim([[cell(c) for c in r] for r in csv.reader(text.splitlines(), delimiter="\t" if "\t" in text else ",")])}]


def _ok(raw, enc):
    try:
        raw.decode(enc)
        return enc != "utf-16" or raw[:2] in (b"\xff\xfe", b"\xfe\xff")
    except UnicodeError:
        return False


def text(p: Path) -> str:
    """Word、PDF 的正文。"""
    if p.stat().st_size > MAX_BYTES:
        raise ValueError("文件太大，读不了")
    if p.suffix.lower() in WORD:
        import docx
        from docx.table import Table
        out = []
        for b in docx.Document(str(p)).iter_inner_content():
            if isinstance(b, Table):
                out.append("\n".join("| " + " | ".join(cell(c.text) for c in r.cells) + " |" for r in b.rows))
            elif b.text.strip():
                style = b.style.name if b.style else ""
                out.append(("#" * int(style[-1]) + " " if style.startswith("Heading ") and style[-1].isdigit() else "") + b.text)
        return "\n\n".join(out)
    from pypdf import PdfReader
    pdf = PdfReader(str(p))
    if pdf.is_encrypted and not pdf.decrypt(""):
        raise ValueError("文件有密码，读不了")
    pages = [(x.extract_text() or "").strip() for x in pdf.pages]
    if not any(pages):
        raise ValueError(f"这份 PDF 共 {len(pages)} 页，但里面没有文字，可能是扫描件，目前读不了")
    return "\n\n".join(f"--- 第 {i} 页 ---\n{t}" for i, t in enumerate(pages, 1))
