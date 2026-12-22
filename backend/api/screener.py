"""智能选股：在固定股票池里按可解释的条件筛选。"""
from concurrent.futures import ThreadPoolExecutor
from typing import Optional

from fastapi import APIRouter, Query

from backend.services import fundamental_service, market_service, technical_service
from backend.utils.http import DataSourceError

router = APIRouter(prefix="/api/screener", tags=["选股"])

MA_STATES = ("多头排列", "空头排列", "震荡")


def match(row: dict, *, max_debt_ratio: Optional[float] = None, min_roe: Optional[float] = None,
          min_return_20d: Optional[float] = None, max_return_20d: Optional[float] = None,
          ma_state: Optional[str] = None, min_rsi: Optional[float] = None,
          max_rsi: Optional[float] = None, exclude_financial: bool = False) -> tuple[bool, list[str]]:
    """纯函数：判断一行数据是否满足条件，并返回逐条理由。缺数据的条件视为不满足。"""
    reasons: list[str] = []
    ok = True

    def check(label: str, value, passed: Optional[bool], cond: str):
        nonlocal ok
        if value is None:
            ok = False
            reasons.append(f"✗ {label}缺数据，无法判断（条件：{cond}）")
        elif passed:
            reasons.append(f"✓ {label} {value} 满足 {cond}")
        else:
            ok = False
            reasons.append(f"✗ {label} {value} 不满足 {cond}")

    if exclude_financial:
        fin = row.get("is_financial")
        check("公司类型", None if fin is None else row.get("org_type"), fin is False, "非金融类")
    if max_debt_ratio is not None:
        v = row.get("debt_ratio")
        check("资产负债率(%)", v, v is not None and v <= max_debt_ratio, f"≤ {max_debt_ratio}")
    if min_roe is not None:
        v = row.get("roe")
        check("年报ROE(%)", v, v is not None and v >= min_roe, f"≥ {min_roe}")
    if min_return_20d is not None:
        v = row.get("return_20d")
        check("近20日涨跌幅(%)", v, v is not None and v >= min_return_20d, f"≥ {min_return_20d}")
    if max_return_20d is not None:
        v = row.get("return_20d")
        check("近20日涨跌幅(%)", v, v is not None and v <= max_return_20d, f"≤ {max_return_20d}")
    if ma_state:
        v = row.get("ma_state")
        check("均线状态", None if v in (None, "数据不足") else v, v == ma_state, f"为{ma_state}")
    if min_rsi is not None:
        v = row.get("rsi14")
        check("RSI14", v, v is not None and v >= min_rsi, f"≥ {min_rsi}")
    if max_rsi is not None:
        v = row.get("rsi14")
        check("RSI14", v, v is not None and v <= max_rsi, f"≤ {max_rsi}")
    if not reasons:
        reasons.append("没有设置任何条件，全部列出")
    return ok, reasons


def load_row(code: str) -> dict:
    row: dict = {"code": code, "name": None, "errors": []}
    try:
        k = market_service.kline(code, 0)
        closes = [b["close"] for b in k["bars"]]
        s = technical_service.summarize(closes)
        row.update(name=k["name"], date=k["bars"][-1]["date"], close=s["close"],
                   pct_change=k["bars"][-1].get("pct_change"), return_20d=s["return_20d"],
                   ma_state=s["ma_state"], rsi14=s["rsi14"])
    except (DataSourceError, ValueError) as exc:
        row["errors"].append(f"行情：{exc}")
    try:
        ind = fundamental_service.indicators(code)
        annual = ind.get("latest_annual") or {}
        row.update(name=row["name"] or ind["name"], org_type=ind["org_type"],
                   is_financial=ind["is_financial"], debt_ratio=ind["latest"]["debt_ratio"],
                   debt_report=ind["latest"]["report_name"], roe=annual.get("roe"),
                   roe_report=annual.get("report_name"))
        if row.get("debt_ratio") is not None:
            row["debt_ratio"] = round(row["debt_ratio"], 2)
    except (DataSourceError, ValueError) as exc:
        row["errors"].append(f"财务指标：{exc}")
    return row


@router.get("")
def screen(
    max_debt_ratio: Optional[float] = Query(None, ge=0, le=100, description="资产负债率上限 %"),
    min_roe: Optional[float] = Query(None, ge=-100, le=100, description="最近年报 ROE 下限 %"),
    min_return_20d: Optional[float] = Query(None, ge=-100, le=1000, description="近 20 日涨跌幅下限 %"),
    max_return_20d: Optional[float] = Query(None, ge=-100, le=1000, description="近 20 日涨跌幅上限 %"),
    ma_state: Optional[str] = Query(None, description="均线状态：多头排列 / 空头排列 / 震荡"),
    min_rsi: Optional[float] = Query(None, ge=0, le=100),
    max_rsi: Optional[float] = Query(None, ge=0, le=100),
    exclude_financial: bool = Query(False, description="排除银行、保险、证券"),
):
    if ma_state and ma_state not in MA_STATES:
        raise ValueError(f"均线状态只能是：{'、'.join(MA_STATES)}")
    with ThreadPoolExecutor(max_workers=6) as pool:
        rows = list(pool.map(load_row, market_service.STOCK_POOL))
    matched, failed_to_load = [], []
    for row in rows:
        if row["errors"] and row.get("close") is None and row.get("debt_ratio") is None:
            failed_to_load.append({"code": row["code"], "errors": row["errors"]})
            continue
        ok, reasons = match(row, max_debt_ratio=max_debt_ratio, min_roe=min_roe,
                            min_return_20d=min_return_20d, max_return_20d=max_return_20d,
                            ma_state=ma_state, min_rsi=min_rsi, max_rsi=max_rsi,
                            exclude_financial=exclude_financial)
        if ok:
            matched.append({**row, "reasons": reasons})
    return {
        "scope": f"筛选范围是固定股票池的 {len(market_service.STOCK_POOL)} 只大市值 A 股，不是全市场。"
                 "股票池是人工挑选的，只为控制对公开数据源的请求量，不代表推荐。",
        "pool_size": len(rows), "matched_count": len(matched), "matched": matched,
        "failed_to_load": failed_to_load,
        "definitions": "资产负债率取最新一期财报；ROE 取最近一个年报的加权净资产收益率；"
                       "涨跌幅和均线用前复权日线；多头排列 = 收盘 > MA20 > MA60。",
        "disclaimer": "筛选结果只说明这些股票满足你设的条件，不构成投资建议。",
    }
