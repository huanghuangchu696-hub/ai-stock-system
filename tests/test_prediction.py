"""基线预测单元测试：固定输入，不联网。"""
import random

import pytest

from backend.models import prediction as pm


def test_wilson_interval():
    lo, hi = pm.wilson_interval(50, 100)
    assert lo == pytest.approx(0.4038, abs=1e-3) and hi == pytest.approx(0.5962, abs=1e-3)
    assert pm.wilson_interval(0, 0) == (0.0, 1.0)


def test_samples_do_not_overlap():
    closes = [float(i) for i in range(1, 201)]
    samples = pm.build_samples(closes, horizon=5, lookbacks=(5, 10))
    ts = [s["t"] for s in samples]
    assert ts[0] == 10 and all(b - a == 5 for a, b in zip(ts, ts[1:]))
    assert all(t + 5 < len(closes) for t in ts)


def test_too_little_history_gives_no_prediction():
    out = pm.momentum_baseline([10.0 + i * 0.1 for i in range(100)])
    assert out["available"] is False
    assert "样本" in out["reason"] and out["disclaimer"] == pm.DISCLAIMER


def test_steady_uptrend_is_learned_as_momentum():
    closes = [100 * (1.002 ** i) for i in range(600)]
    out = pm.momentum_baseline(closes)
    assert out["available"] and out["mode"] == "顺势"
    assert out["signal"]["direction"] == "偏涨"
    assert out["backtest"]["test_hit_rate"] == 1.0
    assert out["backtest"]["beats_naive"] is False  # 永远猜涨同样 100%，规则并没有更好


def test_random_walk_is_not_called_predictive():
    rng = random.Random(7)
    closes = [100.0]
    for _ in range(1500):
        closes.append(closes[-1] * (1 + rng.gauss(0, 0.02)))
    out = pm.momentum_baseline(closes)
    b = out["backtest"]
    assert out["available"]
    assert b["train_samples"] + b["test_samples"] == len(pm.build_samples(closes, 5, (5, 10, 20, 60)))
    assert b["test_ci95"][0] <= b["test_hit_rate"] <= b["test_ci95"][1]
    assert b["test_ci95"][0] <= 0.5 and "抛硬币" in out["verdict"]
    assert "不构成投资建议" in out["disclaimer"] and "预测能力有限" in out["disclaimer"]
