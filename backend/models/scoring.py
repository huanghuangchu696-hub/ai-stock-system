"""透明的规则打分：每一项都返回得分、满分和理由。

这不是预测模型，只是把几条常见的检查项量化，方便对照学习。
规则和阈值全部写在本文件里，可以自己改。缺数据的项不计分，
总分按“有数据的项”的满分折算成百分制，并注明哪些项缺失。
"""
from __future__ import annotations

from typing import Optional


def _item(name: str, score: Optional[float], max_score: float, reason: str) -> dict:
    return {"name": name, "score": score, "max": max_score, "reason": reason}


def score_trend(close, ma20, ma60) -> dict:
    name, mx = "趋势（均线位置）", 20
    if close is None or ma20 is None or ma60 is None:
        return _item(name, None, mx, "日线不足 60 根，无法计算 MA60，本项不计分")
    pts, parts = 0, []
    for cond, label_yes, label_no, p in [
        (close > ma20, "收盘价高于 MA20", "收盘价低于 MA20", 7),
        (close > ma60, "收盘价高于 MA60", "收盘价低于 MA60", 7),
        (ma20 > ma60, "MA20 在 MA60 上方", "MA20 在 MA60 下方", 6),
    ]:
        if cond:
            pts += p
            parts.append(f"{label_yes}（+{p}）")
        else:
            parts.append(f"{label_no}（+0）")
    return _item(name, pts, mx, f"收盘 {close}，MA20 {ma20}，MA60 {ma60}：" + "；".join(parts))


def score_macd(dif, dea) -> dict:
    name, mx = "动量（MACD）", 10
    if dif is None or dea is None:
        return _item(name, None, mx, "缺少 MACD 数据，本项不计分")
    pts, parts = 0, []
    if dif > dea:
        pts += 6
        parts.append("DIF 在 DEA 上方（+6）")
    else:
        parts.append("DIF 在 DEA 下方（+0）")
    if dif > 0:
        pts += 4
        parts.append("DIF 在零轴上方（+4）")
    else:
        parts.append("DIF 在零轴下方（+0）")
    return _item(name, pts, mx, f"DIF {dif}，DEA {dea}：" + "；".join(parts))


def score_rsi(rsi14) -> dict:
    name, mx = "强弱（RSI14）", 10
    if rsi14 is None:
        return _item(name, None, mx, "日线不足 15 根，无法计算 RSI，本项不计分")
    if rsi14 >= 80:
        return _item(name, 2, mx, f"RSI {rsi14} ≥ 80，短期涨幅过大，通常称为超买（2 分）")
    if rsi14 >= 70:
        return _item(name, 5, mx, f"RSI {rsi14} 在 70–80，偏热（5 分）")
    if rsi14 >= 40:
        return _item(name, 10, mx, f"RSI {rsi14} 在 40–70 的常态区间（10 分）")
    if rsi14 >= 30:
        return _item(name, 6, mx, f"RSI {rsi14} 在 30–40，偏弱（6 分）")
    return _item(name, 4, mx, f"RSI {rsi14} < 30，短期跌幅过大，通常称为超卖（4 分）")


def score_debt(debt_ratio, is_financial: bool = False) -> dict:
    name, mx = "财务安全（资产负债率）", 20
    if debt_ratio is None:
        return _item(name, None, mx, "缺少资产负债率，本项不计分")
    if is_financial:
        return _item(name, None, mx,
                     f"资产负债率 {debt_ratio:.1f}%。银行、保险、证券靠负债经营，这个指标不适用，本项不计分")
    for limit, pts, word in [(30, 20, "很低"), (50, 16, "适中"), (60, 12, "偏高"), (70, 8, "较高")]:
        if debt_ratio < limit:
            return _item(name, pts, mx, f"资产负债率 {debt_ratio:.1f}% < {limit}%，负债水平{word}（{pts} 分）")
    return _item(name, 3, mx, f"资产负债率 {debt_ratio:.1f}% ≥ 70%，负债很高，需要看清债务结构（3 分）")


def score_roe(roe, report_name: Optional[str] = None) -> dict:
    name, mx = "盈利能力（年报 ROE）", 25
    if roe is None:
        return _item(name, None, mx, "缺少年报 ROE，本项不计分")
    tag = f"{report_name} " if report_name else ""
    for limit, pts in [(20, 25), (15, 20), (10, 14), (5, 8), (0, 3)]:
        if roe >= limit:
            return _item(name, pts, mx, f"{tag}加权 ROE {roe:.2f}% ≥ {limit}%（{pts} 分）")
    return _item(name, 0, mx, f"{tag}加权 ROE {roe:.2f}% 为负，公司在亏损（0 分）")


def score_growth(revenue_yoy, profit_yoy, report_name: Optional[str] = None) -> dict:
    name, mx = "成长（营收与利润同比）", 15
    if revenue_yoy is None and profit_yoy is None:
        return _item(name, None, mx, "缺少同比增速，本项不计分")
    tag = f"{report_name} " if report_name else ""
    pts, parts = 0.0, []
    for label, v, half in [("营收同比", revenue_yoy, 7.5), ("归母净利润同比", profit_yoy, 7.5)]:
        if v is None:
            parts.append(f"{label}缺失（+0）")
        elif v >= 15:
            pts += half
            parts.append(f"{label} {v:.1f}% ≥ 15%（+{half}）")
        elif v >= 0:
            pts += half * 0.6
            parts.append(f"{label} {v:.1f}% 为正但低于 15%（+{half * 0.6:.1f}）")
        else:
            parts.append(f"{label} {v:.1f}% 为负（+0）")
    return _item(name, round(pts, 1), mx, tag + "；".join(parts))


def score_stock(tech: dict, fund: dict) -> dict:
    """tech: close, ma20, ma60, macd_dif, macd_dea, rsi14
    fund: debt_ratio, is_financial, roe, roe_report, revenue_yoy, profit_yoy, growth_report
    """
    items = [
        score_trend(tech.get("close"), tech.get("ma20"), tech.get("ma60")),
        score_macd(tech.get("macd_dif"), tech.get("macd_dea")),
        score_rsi(tech.get("rsi14")),
        score_debt(fund.get("debt_ratio"), bool(fund.get("is_financial"))),
        score_roe(fund.get("roe"), fund.get("roe_report")),
        score_growth(fund.get("revenue_yoy"), fund.get("profit_yoy"), fund.get("growth_report")),
    ]
    scored = [i for i in items if i["score"] is not None]
    got = sum(i["score"] for i in scored)
    possible = sum(i["max"] for i in scored)
    total = round(got / possible * 100, 1) if possible else None
    return {
        "total": total,
        "raw_score": round(got, 1), "raw_max": possible,
        "items": items,
        "skipped": [i["name"] for i in items if i["score"] is None],
        "explain": "总分 = 已计分各项得分之和 ÷ 已计分各项满分之和 × 100。"
                   "分数只反映这几条规则的检查结果，不是买卖信号，也不预测涨跌。",
    }
