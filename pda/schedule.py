"""定时任务的时间计算。时间都按本机时区。"""
from datetime import datetime, timedelta


def next_run(s: dict, after: datetime):
    """after 之后的下一次运行时间；没有了返回 None。"""
    if s["kind"] == "once":
        at = datetime.fromisoformat(s["at"])
        return at if at > after else None
    if s["kind"] == "hours":
        return after + timedelta(hours=s["every"])
    h, m = map(int, s["at"].split(":"))
    for d in range(8):
        t = (after + timedelta(days=d)).replace(hour=h, minute=m, second=0, microsecond=0)
        if t > after and t.isoweekday() in s["days"]:
            return t
    return None
