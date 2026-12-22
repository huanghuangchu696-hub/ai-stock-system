"""技术指标：全部用纯 Python 自己计算，不依赖第三方指标库。

所有函数输入收盘价列表（按时间从旧到新），输出等长列表，
数据不足的位置为 None。
"""
from __future__ import annotations

import math
from typing import Optional, Sequence

Num = Optional[float]


def sma(values: Sequence[float], n: int) -> list[Num]:
    """简单移动平均。"""
    if n <= 0:
        raise ValueError("n 必须为正整数")
    out: list[Num] = []
    total = 0.0
    for i, v in enumerate(values):
        total += v
        if i >= n:
            total -= values[i - n]
        out.append(total / n if i >= n - 1 else None)
    return out


def ema(values: Sequence[float], n: int) -> list[float]:
    """指数移动平均，alpha = 2/(n+1)，以第一个值为起点（与国内行情软件一致）。"""
    if n <= 0:
        raise ValueError("n 必须为正整数")
    alpha = 2.0 / (n + 1)
    out: list[float] = []
    for i, v in enumerate(values):
        out.append(v if i == 0 else alpha * v + (1 - alpha) * out[-1])
    return out


def macd(values: Sequence[float], fast: int = 12, slow: int = 26, signal: int = 9) -> dict:
    """MACD：DIF = EMA(fast) - EMA(slow)；DEA = EMA(DIF, signal)；柱 = 2 × (DIF - DEA)。"""
    ef, es = ema(values, fast), ema(values, slow)
    dif = [a - b for a, b in zip(ef, es)]
    dea = ema(dif, signal) if dif else []
    hist = [2 * (a - b) for a, b in zip(dif, dea)]
    return {"dif": dif, "dea": dea, "hist": hist}


def rsi(values: Sequence[float], n: int = 14) -> list[Num]:
    """RSI（Wilder 平滑）。前 n 个位置为 None；涨跌均为 0 时记为 50。"""
    if n <= 0:
        raise ValueError("n 必须为正整数")
    out: list[Num] = [None] * len(values)
    if len(values) <= n:
        return out
    gains = losses = 0.0
    for i in range(1, n + 1):
        d = values[i] - values[i - 1]
        gains += max(d, 0.0)
        losses += max(-d, 0.0)
    avg_gain, avg_loss = gains / n, losses / n

    def value(g: float, l: float) -> float:
        if g == 0 and l == 0:
            return 50.0
        if l == 0:
            return 100.0
        return 100.0 - 100.0 / (1 + g / l)

    out[n] = value(avg_gain, avg_loss)
    for i in range(n + 1, len(values)):
        d = values[i] - values[i - 1]
        avg_gain = (avg_gain * (n - 1) + max(d, 0.0)) / n
        avg_loss = (avg_loss * (n - 1) + max(-d, 0.0)) / n
        out[i] = value(avg_gain, avg_loss)
    return out


def pct_return(values: Sequence[float], n: int) -> Num:
    """最近 n 个交易日的涨跌幅（%）。数据不足返回 None。"""
    if len(values) <= n or values[-n - 1] == 0:
        return None
    return (values[-1] / values[-n - 1] - 1) * 100


def annualized_volatility(values: Sequence[float], n: int = 20) -> Num:
    """最近 n 日对数收益率的年化波动率（%），按一年 252 个交易日。"""
    if len(values) <= n:
        return None
    rets = [math.log(values[i] / values[i - 1]) for i in range(len(values) - n, len(values))]
    mean = sum(rets) / n
    var = sum((r - mean) ** 2 for r in rets) / (n - 1)
    return math.sqrt(var) * math.sqrt(252) * 100


def ma_state(close: Num, ma20: Num, ma60: Num) -> str:
    """均线状态：多头排列 / 空头排列 / 震荡 / 数据不足。"""
    if close is None or ma20 is None or ma60 is None:
        return "数据不足"
    if close > ma20 > ma60:
        return "多头排列"
    if close < ma20 < ma60:
        return "空头排列"
    return "震荡"


def _r(x: Num, digits: int = 2) -> Num:
    return None if x is None else round(x, digits)


def summarize(closes: Sequence[float]) -> dict:
    """根据收盘价序列给出最新一根 K 线上的各项指标。"""
    if not closes:
        raise ValueError("没有收盘价数据")
    ma5, ma10, ma20, ma60 = (sma(closes, n)[-1] for n in (5, 10, 20, 60))
    m = macd(closes)
    r14 = rsi(closes, 14)[-1]
    cross = None
    if len(closes) >= 2:
        prev = m["dif"][-2] - m["dea"][-2]
        now = m["dif"][-1] - m["dea"][-1]
        if prev <= 0 < now:
            cross = "金叉"
        elif prev >= 0 > now:
            cross = "死叉"
    return {
        "close": _r(closes[-1]),
        "ma5": _r(ma5), "ma10": _r(ma10), "ma20": _r(ma20), "ma60": _r(ma60),
        "ma_state": ma_state(closes[-1], ma20, ma60),
        "macd_dif": _r(m["dif"][-1], 3), "macd_dea": _r(m["dea"][-1], 3),
        "macd_hist": _r(m["hist"][-1], 3), "macd_cross": cross,
        "rsi14": _r(r14),
        "return_5d": _r(pct_return(closes, 5)), "return_20d": _r(pct_return(closes, 20)),
        "return_60d": _r(pct_return(closes, 60)),
        "volatility_20d": _r(annualized_volatility(closes, 20)),
        "bars_used": len(closes),
    }


def series(bars: list[dict]) -> dict:
    """给图表用的指标序列（与 bars 等长）。"""
    closes = [b["close"] for b in bars]
    m = macd(closes)
    rd = lambda xs, d=2: [_r(x, d) for x in xs]
    return {
        "dates": [b["date"] for b in bars], "close": closes,
        "ma5": rd(sma(closes, 5)), "ma20": rd(sma(closes, 20)), "ma60": rd(sma(closes, 60)),
        "dif": rd(m["dif"], 3), "dea": rd(m["dea"], 3), "hist": rd(m["hist"], 3),
        "rsi14": rd(rsi(closes, 14)),
    }


def analyze(raw_code: str, days: int = 250) -> dict:
    """联网取日线并计算指标。指标用全部已取到的日线计算，图表只返回最近 days 根。"""
    from backend.services import market_service

    k = market_service.kline(raw_code, 0)
    bars = k["bars"]
    closes = [b["close"] for b in bars]
    full = series(bars)
    cut = {key: vals[-days:] for key, vals in full.items()}
    return {
        "code": k["code"], "name": k["name"], "latest_date": bars[-1]["date"],
        "summary": summarize(closes), "series": cut,
        "source": k["source"], "fetched_at": k["fetched_at"], "stale": k["stale"], "warning": k["warning"],
        "method": "MA 为简单移动平均；MACD(12,26,9)，柱 = 2×(DIF−DEA)；RSI(14) 用 Wilder 平滑；价格为前复权。",
    }
