"""Google Analytics（GA4）：列出能看到的所有网站的实时人数和访问次数。

需要一个 Google 服务账号的 JSON 密钥，存成 ~/.pda/google-analytics.json，
并在 Google Analytics 里把这个账号的邮箱加为「查看者」。加在「账号」一级，下面所有网站都能看到。
"""
import json
from concurrent.futures import ThreadPoolExecutor

import httpx

from pda.config import HOME

KEY = HOME / "google-analytics.json"
ADMIN, DATA = "https://analyticsadmin.googleapis.com/v1beta", "https://analyticsdata.googleapis.com/v1beta"
# 7 天和 30 天不含今天，和 GA 网页上的默认口径一致
RANGES = [("today", "today", "today"), ("d7", "7daysAgo", "yesterday"), ("d30", "30daysAgo", "yesterday")]


def _token() -> tuple[str, str]:
    from google.auth.exceptions import GoogleAuthError
    from google.auth.transport.requests import Request
    from google.oauth2 import service_account
    if not KEY.exists():
        raise RuntimeError(f"还没有密钥文件。请把 Google 服务账号的 JSON 密钥存成 {KEY}，步骤见 MANUAL.md 的「Google Analytics」")
    try:
        c = service_account.Credentials.from_service_account_file(str(KEY), scopes=["https://www.googleapis.com/auth/analytics.readonly"])
    except (ValueError, KeyError):
        raise RuntimeError("密钥文件不对，需要的是「服务账号」的 JSON 密钥")
    try:
        c.refresh(Request())
    except GoogleAuthError as e:
        raise RuntimeError(f"登录 Google 失败，密钥可能已删除或停用（{str(e)[:120]}）")
    return c.token, c.service_account_email


def _call(http, method, url, **kw):
    r = http.request(method, url, **kw)
    if r.is_success:
        return r.json()
    try:
        err = r.json()["error"]
    except (ValueError, KeyError):
        err = {}
    if "SERVICE_DISABLED" in json.dumps(err):
        raise RuntimeError("请在 Google Cloud 里启用 Google Analytics Admin API 和 Google Analytics Data API，启用后等几分钟")
    raise RuntimeError({401: "登录失效", 403: "没有权限", 429: "请求太频繁"}.get(r.status_code) or f"Google 返回错误 {r.status_code}：{err.get('message', '')[:120]}")


def _properties(http) -> list[dict]:
    out, page = [], ""
    while True:
        d = _call(http, "GET", f"{ADMIN}/accountSummaries", params={"pageSize": 200, **({"pageToken": page} if page else {})})
        out += [{"id": p["property"], "name": p.get("displayName") or p["property"], "account": a.get("displayName", "")} for a in d.get("accountSummaries", []) for p in a.get("propertySummaries", [])]
        page = d.get("nextPageToken")
        if not page:
            return out


def _stats(http, p) -> dict:
    try:
        now = _call(http, "POST", f"{DATA}/{p['id']}:runRealtimeReport", json={"metrics": [{"name": "activeUsers"}]})
        rep = _call(http, "POST", f"{DATA}/{p['id']}:runReport", json={"metrics": [{"name": "sessions"}], "dateRanges": [{"name": n, "startDate": a, "endDate": b} for n, a, b in RANGES]})
    except (RuntimeError, httpx.HTTPError) as e:
        return {**p, "error": str(e) or "连不上"}
    got = {r["dimensionValues"][0]["value"]: int(r["metricValues"][0]["value"]) for r in rep.get("rows", [])}      # 没有访问时不返回那一行
    live = sum(int(r["metricValues"][0]["value"]) for r in now.get("rows", []))
    return {**p, "live": live, **{n: got.get(n, 0) for n, _, _ in RANGES}}


def sites() -> dict:
    """所有网站：实时人数，今天、最近 7 天、最近 30 天的访问次数。"""
    token, email = _token()
    with httpx.Client(timeout=30, headers={"Authorization": f"Bearer {token}"}) as http:
        props = _properties(http)
        if not props:
            raise RuntimeError(f"这个账号还看不到任何网站。请在 Google Analytics 的「管理 → 账号权限管理」里，把 {email} 加为查看者")
        with ThreadPoolExecutor(6) as pool:
            rows = list(pool.map(lambda p: _stats(http, p), props))
    good = sorted((r for r in rows if "error" not in r), key=lambda r: (-r["live"], -r["d7"], -r["d30"], r["name"].lower()))
    bad = [r for r in rows if "error" in r]
    if not good:
        raise RuntimeError(f"{bad[0]['name']}：{bad[0]['error']}")
    several = len({r["account"] for r in rows}) > 1
    esc = lambda s: s.replace("|", "\\|").replace("<", "&lt;").replace("[", "\\[").replace("]", "\\]")
    link = lambda r: f"[{esc(r['name'])}](https://analytics.google.com/analytics/web/#/p{r['id'].split('/')[-1]}/reports/intelligenthome)"      # 点了用默认浏览器打开它的报告
    table = ["| 网站 | 实时 | 今天 | 7 天 | 30 天 |", "|---|--:|--:|--:|--:|"]
    table += [f"| {link(r)}{'（' + esc(r['account']) + '）' if several else ''} | {r['live'] or '–'} | {r['today']:,} | {r['d7']:,} | {r['d30']:,} |" for r in good]
    total = lambda k: sum(r[k] for r in good)
    return {"metrics": [{"label": "实时在线", "value": total("live"), "unit": "人"}, {"label": "今天", "value": total("today"), "unit": "次"}, {"label": "最近 7 天", "value": total("d7"), "unit": "次"}, {"label": "最近 30 天", "value": total("d30"), "unit": "次"}],
            "markdown": "\n".join(table), **({"warning": "有的网站没取到。" + "；".join(f"{r['name']}：{r['error']}" for r in bad)} if bad else {})}


if __name__ == "__main__":      # 单独测试：.venv/bin/python -m pda.panel_scripts.google_analytics
    try:
        r = sites()
    except (RuntimeError, httpx.HTTPError) as e:
        raise SystemExit(str(e) or "连不上 Google")
    print("　".join(f"{m['label']} {m['value']:,}" for m in r["metrics"]), r["markdown"], r.get("warning", ""), sep="\n\n")
