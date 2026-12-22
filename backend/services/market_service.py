"""行情服务：公司列表、日 K 线、最新行情（由日线推算）。

数据来源（均为公开接口，不需要密钥）：
- 公司列表：东方财富数据中心 RPT_F10_ORG_BASICINFO
- 日 K 线：东方财富 push2his（前复权）；失败时改用腾讯财经 fqkline
说明：没有使用东方财富 searchapi（它会拒绝服务器请求），搜索在本地名单里匹配。
"""
from __future__ import annotations

import csv
import time
from pathlib import Path
from typing import Optional

from backend.database.db import cached
from backend.utils.codes import StockCode, parse_code
from backend.utils.http import DataSourceError, get_json

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = PROJECT_ROOT / "data"

LIST_TTL = 7 * 24 * 3600
KLINE_TTL = 30 * 60

# 首页展示的指数：(东方财富 secid, 腾讯代码, 代码)。名称取自数据源返回值。
INDEX_SECIDS = [("1.000001", "sh000001", "000001"), ("0.399001", "sz399001", "399001"), ("0.399006", "sz399006", "399006")]

# 首页与选股使用的固定股票池（只写代码，名称一律从数据源读取）。
# 这是为了控制请求量而人工挑选的 30 只大市值股票，不代表任何推荐。
STOCK_POOL = [
    "600519", "000001", "000858", "600036", "601318", "000333", "002594", "300750",
    "600900", "601012", "600276", "000651", "600030", "601888", "002415", "600309",
    "000002", "601398", "600887", "603288", "300059", "002475", "600031", "601899",
    "000725", "600104", "601166", "002714", "300760", "688981",
]


# ---------- 公司列表与搜索 ----------

def _fetch_stock_list() -> list[dict]:
    url = "https://datacenter.eastmoney.com/securities/api/data/v1/get"
    out: list[dict] = []
    page, pages = 1, 1
    while page <= pages:
        body = get_json(
            url,
            {
                "reportName": "RPT_F10_ORG_BASICINFO",
                "columns": "SECUCODE,SECURITY_CODE,SECURITY_NAME_ABBR",
                "filter": '(LISTING_STATE="0")(SECURITY_TYPE="A股")',
                "pageNumber": page,
                "pageSize": 500,
                "source": "HSF10",
                "client": "PC",
            },
            source="东方财富公司列表接口",
        )
        result = body.get("result") or {}
        rows = result.get("data") or []
        if not rows:
            raise DataSourceError("东方财富公司列表接口返回了空数据")
        pages = int(result.get("pages") or 1)
        for r in rows:
            out.append({"code": r["SECURITY_CODE"], "secucode": r["SECUCODE"], "name": r["SECURITY_NAME_ABBR"]})
        page += 1
    return out


def stock_list() -> dict:
    return cached("stock_list", LIST_TTL, _fetch_stock_list)


def search(query: str, limit: int = 20) -> dict:
    """按名称或代码在本地名单里搜索。排序：完全相等 > 前缀 > 包含。"""
    q = (query or "").strip().upper()
    if not q:
        return {"results": [], "total": 0}
    res = stock_list()
    scored = []
    for item in res["data"]:
        code, name = item["code"], item["name"].upper()
        if q == code or q == name:
            rank = 0
        elif code.startswith(q) or name.startswith(q):
            rank = 1
        elif q in code or q in name:
            rank = 2
        else:
            continue
        scored.append((rank, code, item))
    scored.sort(key=lambda x: (x[0], x[1]))
    results = []
    for _, _, item in scored[:limit]:
        try:
            market = parse_code(item["code"]).market
        except ValueError:
            market = ""
        results.append({**item, "market": market})
    return {"results": results, "total": len(scored), "list_size": len(res["data"]),
            "list_fetched_at": res["fetched_at"], "warning": res["warning"]}


def name_of(code: str) -> Optional[str]:
    """从本地名单查名称；名单取不到时返回 None（不编造名称）。"""
    try:
        for item in stock_list()["data"]:
            if item["code"] == code:
                return item["name"]
    except DataSourceError:
        return None
    return None


# ---------- K 线 ----------

def _fetch_kline_eastmoney(secid: str, limit: int) -> dict:
    body = get_json(
        "https://push2his.eastmoney.com/api/qt/stock/kline/get",
        {
            "secid": secid,
            "fields1": "f1,f2,f3,f4,f5,f6",
            "fields2": "f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61",
            "klt": 101,  # 日线
            "fqt": 1,    # 前复权
            "end": "20500101",
            "lmt": limit,
        },
        source="东方财富K线接口",
        referer="https://quote.eastmoney.com/",
    )
    data = body.get("data") or {}
    lines = data.get("klines") or []
    if not lines:
        raise DataSourceError("东方财富K线接口没有返回数据（代码可能不存在或已退市）")
    bars = []
    for line in lines:
        p = line.split(",")
        bars.append({
            "date": p[0], "open": float(p[1]), "close": float(p[2]), "high": float(p[3]),
            "low": float(p[4]), "volume": float(p[5]), "amount": float(p[6]),
            "pct_change": float(p[8]), "turnover": float(p[10]),
        })
    return {"name": data.get("name"), "bars": bars, "source": "东方财富（前复权日线）"}


def _fetch_kline_tencent(tx_code: str, limit: int) -> dict:
    body = get_json(
        "https://web.ifzq.gtimg.cn/appstock/app/fqkline/get",
        {"param": f"{tx_code},day,,,{limit},qfq"},
        source="腾讯财经K线接口",
        referer="https://gu.qq.com/",
    )
    node = (body.get("data") or {}).get(tx_code) or {}
    rows = node.get("qfqday") or node.get("day") or []
    if not rows:
        raise DataSourceError("腾讯财经K线接口没有返回数据")
    bars = []
    prev_close = None
    for r in rows:
        close = float(r[2])
        pct = round((close / prev_close - 1) * 100, 2) if prev_close else None
        bars.append({
            "date": r[0], "open": float(r[1]), "close": close, "high": float(r[3]),
            "low": float(r[4]), "volume": float(r[5]), "amount": None,
            "pct_change": pct, "turnover": None,
        })
        prev_close = close
    name = None
    qt = (node.get("qt") or {}).get(tx_code)
    if isinstance(qt, list) and len(qt) > 1:
        name = qt[1]
    return {"name": name, "bars": bars, "source": "腾讯财经（前复权日线）"}


def _fetch_kline(secid: str, tx_code: str, limit: int) -> dict:
    try:
        return _fetch_kline_eastmoney(secid, limit)
    except DataSourceError as first:
        try:
            out = _fetch_kline_tencent(tx_code, limit)
        except DataSourceError as second:
            raise DataSourceError(f"{first}；备用源也失败：{second}") from second
        out["note"] = f"主数据源失败（{first}），已改用备用源"
        return out


def _save_csv(code: str, bars: list[dict]) -> None:
    """把取到的日线另存一份到 data/，方便自己用 Excel 或 pandas 查看。"""
    try:
        DATA_DIR.mkdir(exist_ok=True)
        with open(DATA_DIR / f"kline_{code}.csv", "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f)
            w.writerow(["date", "open", "close", "high", "low", "volume", "amount", "pct_change", "turnover"])
            for b in bars:
                w.writerow([b["date"], b["open"], b["close"], b["high"], b["low"], b["volume"],
                            b["amount"], b["pct_change"], b["turnover"]])
    except OSError:
        pass  # 写文件失败不影响接口


KLINE_FETCH_SIZE = 1000  # 每次取约 4 年日线，统一缓存，各功能按需截取


def kline(raw_code: str, limit: int = 250) -> dict:
    sc: StockCode = parse_code(raw_code)

    def fetch():
        out = _fetch_kline(sc.secid, sc.tencent, KLINE_FETCH_SIZE)
        _save_csv(sc.code, out["bars"])
        return out

    res = cached(f"kline:{sc.code}", KLINE_TTL, fetch)
    data = res["data"]
    bars = data["bars"][-limit:] if limit else data["bars"]
    return {
        "code": sc.code, "secucode": sc.secucode, "market": sc.market,
        "name": data.get("name") or name_of(sc.code),
        "bars": bars, "source": data["source"], "note": data.get("note"),
        "fetched_at": res["fetched_at"], "stale": res["stale"], "warning": res["warning"],
    }


def _quote_from_bars(bars: list[dict]) -> dict:
    last = bars[-1]
    prev_close = bars[-2]["close"] if len(bars) > 1 else None
    pct = last.get("pct_change")
    if pct is None and prev_close:
        pct = round((last["close"] / prev_close - 1) * 100, 2)
    return {
        "date": last["date"], "price": last["close"], "open": last["open"], "high": last["high"],
        "low": last["low"], "prev_close": prev_close, "pct_change": pct,
        "change": round(last["close"] - prev_close, 2) if prev_close else None,
        "volume": last["volume"], "amount": last["amount"], "turnover": last["turnover"],
    }


QUOTE_NOTE = "价格取自最近一个交易日的日线（前复权），不是逐笔实时行情"


def quote(raw_code: str) -> dict:
    k = kline(raw_code, 30)
    return {
        "code": k["code"], "secucode": k["secucode"], "market": k["market"], "name": k["name"],
        **_quote_from_bars(k["bars"]),
        "source": k["source"], "note": QUOTE_NOTE,
        "fetched_at": k["fetched_at"], "stale": k["stale"], "warning": k["warning"],
    }


def index_quotes() -> list[dict]:
    out = []
    for secid, tx, code in INDEX_SECIDS:
        try:
            res = cached(f"index:{code}", KLINE_TTL, lambda s=secid, t=tx: _fetch_kline(s, t, 30))
            d = res["data"]
            out.append({"code": code, "name": d.get("name"), **_quote_from_bars(d["bars"]),
                        "source": d["source"], "error": None})
        except DataSourceError as exc:
            out.append({"code": code, "name": None, "error": str(exc)})
    return out


def pool_quotes() -> dict:
    """固定股票池的最新日线行情（并发获取，单只失败不影响其他）。"""
    from concurrent.futures import ThreadPoolExecutor

    def one(code: str) -> dict:
        try:
            return {**quote(code), "error": None}
        except (DataSourceError, ValueError) as exc:
            return {"code": code, "name": None, "error": str(exc)}

    with ThreadPoolExecutor(max_workers=6) as pool:
        rows = list(pool.map(one, STOCK_POOL))
    return {
        "rows": rows,
        "scope": f"固定股票池共 {len(STOCK_POOL)} 只大市值 A 股（人工挑选，仅为控制请求量，不代表推荐）",
        "note": QUOTE_NOTE,
        "generated_at": time.time(),
    }
