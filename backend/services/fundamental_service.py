"""基本面服务：资产负债表（资产 = 负债 + 所有者权益）和几项基础财务指标。

数据来源：东方财富数据中心（公开财报接口）
- 资产负债表：RPT_F10_FINANCE_{G|B|I|S}BALANCE（一般企业 / 银行 / 保险 / 证券）
- 主要财务指标：RPT_F10_FINANCE_MAINFINADATA
所有数字都直接来自公司披露的财报，本模块只做加减和比例计算。
"""
from __future__ import annotations

from typing import Optional

from backend.database.db import cached
from backend.utils.codes import parse_code
from backend.utils.http import DataSourceError, get_json

FUND_TTL = 24 * 3600
DATACENTER = "https://datacenter.eastmoney.com/securities/api/data/get"
ORG_TYPE_TO_REPORT = {"通用": "G", "银行": "B", "保险": "I", "证券": "S"}
FINANCIAL_ORG_TYPES = {"银行", "保险", "证券"}
IDENTITY_TOLERANCE = 1.0  # 元。财报数字精确到分，允许 1 元以内的四舍五入误差


def _query(report: str, sty: str, secucode: str, size: int) -> list[dict]:
    body = get_json(
        DATACENTER,
        {
            "type": report, "sty": sty, "filter": f'(SECUCODE="{secucode}")',
            "p": 1, "ps": size, "sr": -1, "st": "REPORT_DATE", "source": "HSF10", "client": "PC",
        },
        source="东方财富财报接口",
    )
    result = body.get("result") or {}
    return result.get("data") or []


def _date(text: Optional[str]) -> Optional[str]:
    return text[:10] if text else None


# ---------- 纯计算（单元测试覆盖，不联网） ----------

def check_identity(total_assets: float, total_liabilities: float, total_equity: float) -> dict:
    """验算 资产 = 负债 + 所有者权益。"""
    diff = total_assets - (total_liabilities + total_equity)
    return {"balanced": abs(diff) <= IDENTITY_TOLERANCE, "difference": round(diff, 2),
            "tolerance": IDENTITY_TOLERANCE}


def balance_ratios(total_assets: float, total_liabilities: float, total_equity: float,
                   current_assets: Optional[float] = None,
                   current_liabilities: Optional[float] = None) -> dict:
    """由资产负债表算出的基础指标。分母为 0 或缺数据时返回 None。"""
    def div(a, b):
        return None if a is None or b in (None, 0) else a / b

    debt_ratio = div(total_liabilities, total_assets)
    return {
        "debt_ratio": None if debt_ratio is None else round(debt_ratio * 100, 2),         # 资产负债率 %
        "equity_ratio": None if debt_ratio is None else round((1 - debt_ratio) * 100, 2),  # 权益占比 %
        "equity_multiplier": (lambda x: None if x is None else round(x, 3))(div(total_assets, total_equity)),
        "debt_to_equity": (lambda x: None if x is None else round(x, 3))(div(total_liabilities, total_equity)),
        "current_ratio": (lambda x: None if x is None else round(x, 3))(div(current_assets, current_liabilities)),
    }


def build_statement(row: dict) -> dict:
    """把数据源的一行资产负债表整理成统一结构。"""
    a, l, e = row.get("TOTAL_ASSETS"), row.get("TOTAL_LIABILITIES"), row.get("TOTAL_EQUITY")
    if a is None or l is None or e is None:
        raise DataSourceError("财报数据缺少资产、负债或所有者权益合计，无法展示")
    ca, cl = row.get("TOTAL_CURRENT_ASSETS"), row.get("TOTAL_CURRENT_LIAB")
    return {
        "report_date": _date(row.get("REPORT_DATE")), "report_name": row.get("REPORT_DATE_NAME"),
        "notice_date": _date(row.get("NOTICE_DATE")), "currency": row.get("CURRENCY") or "CNY",
        "total_assets": a, "total_liabilities": l, "total_equity": e,
        "parent_equity": row.get("TOTAL_PARENT_EQUITY"), "minority_equity": row.get("MINORITY_EQUITY"),
        "current_assets": ca, "noncurrent_assets": row.get("TOTAL_NONCURRENT_ASSETS"),
        "current_liabilities": cl, "noncurrent_liabilities": row.get("TOTAL_NONCURRENT_LIAB"),
        "monetary_funds": row.get("MONETARYFUNDS"), "inventory": row.get("INVENTORY"),
        "identity": check_identity(a, l, e),
        "ratios": balance_ratios(a, l, e, ca, cl),
    }


def build_indicators(rows: list[dict]) -> dict:
    """整理主要财务指标：最新一期 + 最近一个年报（ROE 等全年指标以年报为准）。"""
    def pick(r: dict) -> dict:
        return {
            "report_name": r.get("REPORT_DATE_NAME"), "report_type": r.get("REPORT_TYPE"),
            "report_date": _date(r.get("REPORT_DATE")), "notice_date": _date(r.get("NOTICE_DATE")),
            "roe": r.get("ROEJQ"),                       # 加权净资产收益率 %（季报为年初至今累计）
            "gross_margin": r.get("XSMLL"),              # 销售毛利率 %
            "net_margin": r.get("XSJLL"),                # 销售净利率 %
            "debt_ratio": r.get("ZCFZL"),                # 资产负债率 %
            "revenue": r.get("TOTALOPERATEREVE"),        # 营业总收入 元
            "net_profit": r.get("PARENTNETPROFIT"),      # 归母净利润 元
            "revenue_yoy": r.get("TOTALOPERATEREVETZ"),  # 营收同比 %
            "profit_yoy": r.get("PARENTNETPROFITTZ"),    # 归母净利润同比 %
            "eps": r.get("EPSJB"), "bps": r.get("BPS"),
        }

    if not rows:
        raise DataSourceError("东方财富财报接口没有返回主要财务指标")
    annual = next((r for r in rows if r.get("REPORT_TYPE") == "年报"), None)
    return {
        "org_type": rows[0].get("ORG_TYPE"),
        "is_financial": rows[0].get("ORG_TYPE") in FINANCIAL_ORG_TYPES,
        "latest": pick(rows[0]),
        "latest_annual": pick(annual) if annual else None,
        "history": [pick(r) for r in rows],
    }


# ---------- 联网 ----------

def indicators(raw_code: str) -> dict:
    sc = parse_code(raw_code)
    res = cached(f"indicators:{sc.code}", FUND_TTL,
                 lambda: _query("RPT_F10_FINANCE_MAINFINADATA", "APP_F10_MAINFINADATA", sc.secucode, 8))
    out = build_indicators(res["data"])
    name = res["data"][0].get("SECURITY_NAME_ABBR")
    return {"code": sc.code, "name": name, **out, "source": "东方财富数据中心（主要财务指标）",
            "fetched_at": res["fetched_at"], "stale": res["stale"], "warning": res["warning"]}


def _fetch_balance(secucode: str, org_type: Optional[str]) -> dict:
    first = ORG_TYPE_TO_REPORT.get(org_type or "")
    order = ([first] if first else []) + [t for t in "GBIS" if t != first]
    for t in order:
        rows = _query(f"RPT_F10_FINANCE_{t}BALANCE", "ALL", secucode, 8)
        if rows:
            keep = ["SECURITY_NAME_ABBR", "REPORT_DATE", "REPORT_DATE_NAME", "NOTICE_DATE", "CURRENCY",
                    "TOTAL_ASSETS", "TOTAL_LIABILITIES", "TOTAL_EQUITY", "TOTAL_PARENT_EQUITY",
                    "MINORITY_EQUITY", "TOTAL_CURRENT_ASSETS", "TOTAL_NONCURRENT_ASSETS",
                    "TOTAL_CURRENT_LIAB", "TOTAL_NONCURRENT_LIAB", "MONETARYFUNDS", "INVENTORY"]
            return {"report_type": t, "rows": [{k: r.get(k) for k in keep} for r in rows]}
    raise DataSourceError("东方财富财报接口没有返回这家公司的资产负债表")


REPORT_TYPE_LABEL = {"G": "一般企业", "B": "银行", "I": "保险", "S": "证券"}


def balance_sheet(raw_code: str) -> dict:
    sc = parse_code(raw_code)
    try:
        org_type = indicators(sc.code)["org_type"]
    except DataSourceError:
        org_type = None
    res = cached(f"balance:{sc.code}", FUND_TTL, lambda: _fetch_balance(sc.secucode, org_type))
    data = res["data"]
    statements = [build_statement(r) for r in data["rows"]]
    return {
        "code": sc.code, "secucode": sc.secucode, "name": data["rows"][0].get("SECURITY_NAME_ABBR"),
        "statement_type": REPORT_TYPE_LABEL[data["report_type"]],
        "latest": statements[0], "statements": statements,
        "source": "东方财富数据中心（公司披露的合并资产负债表）",
        "note": "银行、保险、证券的负债主要是存款、保费和客户资金，负债率天然很高，不能和一般企业直接比较。"
        if data["report_type"] != "G" else None,
        "fetched_at": res["fetched_at"], "stale": res["stale"], "warning": res["warning"],
    }


def overview(raw_code: str) -> dict:
    """资产负债表 + 主要指标；任一部分失败都单独标注，不让整体报错。"""
    out: dict = {"balance": None, "indicators": None, "errors": []}
    try:
        out["balance"] = balance_sheet(raw_code)
    except DataSourceError as exc:
        out["errors"].append(f"资产负债表：{exc}")
    try:
        out["indicators"] = indicators(raw_code)
    except DataSourceError as exc:
        out["errors"].append(f"主要财务指标：{exc}")
    return out
