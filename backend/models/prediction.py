"""一个诚实的基线“预测”：动量/反转规则 + 样本外回测命中率。

做法（全部透明）：
1. 每隔 horizon 个交易日取一个样本（互不重叠），特征是过去 k 日涨跌幅的正负，
   标签是未来 horizon 日收盘价是否上涨。
2. 前 70% 样本为训练段：在候选的 k 和“顺势/反转”两种规则里挑训练段命中率最高的一个。
3. 后 30% 样本为测试段（挑规则时完全没看过）：报告命中率、95% 置信区间，
   并和“永远猜涨”的命中率对比。
这类简单规则在 A 股上通常接近抛硬币。本模块的目的是演示“如何检验一个预测”，
不是提供可用的交易信号。仅供学习，不构成投资建议。
"""
from __future__ import annotations

import math
from typing import Optional, Sequence

DISCLAIMER = "仅供学习，不构成投资建议，预测能力有限。"
MIN_SAMPLES = 40


def wilson_interval(hits: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """二项比例的 Wilson 95% 置信区间。"""
    if n == 0:
        return (0.0, 1.0)
    p = hits / n
    denom = 1 + z * z / n
    center = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return (max(0.0, center - half), min(1.0, center + half))


def build_samples(closes: Sequence[float], horizon: int, lookbacks: Sequence[int]) -> list[dict]:
    """生成互不重叠的样本：每个样本含各 k 的过去涨跌幅和未来是否上涨。"""
    start = max(lookbacks)
    samples = []
    for t in range(start, len(closes) - horizon, horizon):
        samples.append({
            "t": t,
            "past": {k: closes[t] / closes[t - k] - 1 for k in lookbacks},
            "up": closes[t + horizon] > closes[t],
        })
    return samples


def _predict_up(past_return: float, mode: str) -> bool:
    up = past_return > 0
    return up if mode == "顺势" else not up


def _hits(samples: list[dict], k: int, mode: str) -> int:
    return sum(1 for s in samples if _predict_up(s["past"][k], mode) == s["up"])


def momentum_baseline(
    closes: Sequence[float],
    horizon: int = 5,
    lookbacks: Sequence[int] = (5, 10, 20, 60),
    train_ratio: float = 0.7,
) -> dict:
    base = {"model": "动量/反转基线（规则，非机器学习）", "horizon_days": horizon, "disclaimer": DISCLAIMER}
    samples = build_samples(closes, horizon, lookbacks)
    if len(samples) < MIN_SAMPLES:
        return {**base, "available": False,
                "reason": f"历史数据太少：只有 {len(samples)} 个互不重叠的样本，少于 {MIN_SAMPLES} 个，不做回测也不给方向"}
    split = int(len(samples) * train_ratio)
    train, test = samples[:split], samples[split:]

    best: Optional[tuple[int, str, int]] = None
    for k in lookbacks:
        for mode in ("顺势", "反转"):
            h = _hits(train, k, mode)
            if best is None or h > best[2]:
                best = (k, mode, h)
    k, mode, train_hits = best  # type: ignore[misc]

    test_hits = _hits(test, k, mode)
    n = len(test)
    lo, hi = wilson_interval(test_hits, n)
    up_rate = sum(1 for s in test if s["up"]) / n
    always_up = max(up_rate, 1 - up_rate)
    hit_rate = test_hits / n

    if lo > 0.5:
        verdict = "测试段命中率的 95% 置信区间下限高于 50%。但样本很少，仍可能是偶然，不能据此交易。"
    else:
        verdict = "测试段命中率的 95% 置信区间包含 50%，和抛硬币没有统计上可区分的差别。"

    past_now = closes[-1] / closes[-1 - k] - 1
    direction = "偏涨" if _predict_up(past_now, mode) else "偏跌"
    return {
        **base, "available": True,
        "rule": f"过去 {k} 日涨跌幅为正则猜未来 {horizon} 日{'上涨' if mode == '顺势' else '下跌'}，为负则相反（{mode}）",
        "lookback_days": k, "mode": mode,
        "signal": {"direction": direction, "past_return_pct": round(past_now * 100, 2),
                   "text": f"按该规则，未来 {horizon} 个交易日{direction}。这只是规则的机械输出。"},
        "backtest": {
            "train_samples": len(train), "train_hit_rate": round(train_hits / len(train), 4),
            "test_samples": n, "test_hits": test_hits, "test_hit_rate": round(hit_rate, 4),
            "test_ci95": [round(lo, 4), round(hi, 4)],
            "test_up_rate": round(up_rate, 4),
            "naive_best_hit_rate": round(always_up, 4),
            "beats_naive": hit_rate > always_up,
            "note": "测试段为时间上靠后的 30% 样本，挑选规则时没有使用。样本互不重叠。"
                    "回测未计入交易成本、涨跌停和停牌。训练段命中率是挑出来的，天然偏高，不能当作预测能力。",
        },
        "verdict": verdict,
    }


def predict(raw_code: str, save: bool = True) -> dict:
    """联网取日线后跑基线，并把结果参数存一份到项目根目录的 models/。"""
    import json
    from pathlib import Path

    from backend.services import market_service

    k = market_service.kline(raw_code, 0)
    closes = [b["close"] for b in k["bars"]]
    out = momentum_baseline(closes)
    out.update({"code": k["code"], "name": k["name"], "bars_used": len(closes),
                "data_range": [k["bars"][0]["date"], k["bars"][-1]["date"]], "source": k["source"]})
    if save and out.get("available"):
        try:
            path = Path(__file__).resolve().parents[2] / "models" / f"baseline_{k['code']}.json"
            path.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
        except OSError:
            pass
    return out
