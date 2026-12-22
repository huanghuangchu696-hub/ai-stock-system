"""新闻/公告服务：读取公司在交易所披露的公告标题（东方财富公告接口）。

取不到时返回空列表并说明原因，不编造任何新闻。
"""
from __future__ import annotations

from backend.database.db import cached
from backend.utils.codes import parse_code
from backend.utils.http import DataSourceError, get_json

NEWS_TTL = 30 * 60


def _fetch(code: str, size: int) -> list[dict]:
    body = get_json(
        "https://np-anotice-stock.eastmoney.com/api/security/ann",
        {"sr": -1, "page_size": size, "page_index": 1, "ann_type": "A",
         "client_source": "web", "stock_list": code},
        source="东方财富公告接口",
    )
    rows = (body.get("data") or {}).get("list") or []
    out = []
    for r in rows:
        art = r.get("art_code")
        out.append({
            "title": r.get("title"),
            "date": (r.get("notice_date") or "")[:10],
            "category": "、".join(c.get("column_name", "") for c in (r.get("columns") or [])) or None,
            "url": f"https://data.eastmoney.com/notices/detail/{code}/{art}.html" if art else None,
        })
    return out


def announcements(raw_code: str, size: int = 10) -> dict:
    sc = parse_code(raw_code)
    base = {"code": sc.code, "type": "公司公告", "source": "东方财富公告接口（交易所披露的公告）"}
    try:
        res = cached(f"news:{sc.code}:{size}", NEWS_TTL, lambda: _fetch(sc.code, size))
    except DataSourceError as exc:
        return {**base, "items": [], "reason": f"没有取到公告：{exc}"}
    items = res["data"]
    return {**base, "items": items,
            "reason": None if items else "数据源返回了空列表，这只股票近期没有公告记录",
            "fetched_at": res["fetched_at"], "stale": res["stale"], "warning": res["warning"]}
