"""技术指标单元测试：固定输入，不联网。"""
import math

import pytest

from backend.services import technical_service as ts


def test_sma_basic():
    assert ts.sma([1, 2, 3, 4, 5], 3) == [None, None, 2.0, 3.0, 4.0]


def test_sma_window_longer_than_data():
    assert ts.sma([1, 2], 5) == [None, None]


def test_sma_rejects_bad_window():
    with pytest.raises(ValueError):
        ts.sma([1, 2, 3], 0)


def test_ema_hand_calculated():
    # alpha = 2/3：1 → 2*2/3 + 1/3 = 1.6667 → 3*2/3 + 1.6667/3 = 2.5556
    out = ts.ema([1, 2, 3], 2)
    assert out[0] == 1
    assert out[1] == pytest.approx(5 / 3)
    assert out[2] == pytest.approx(23 / 9)


def test_macd_constant_series_is_zero():
    m = ts.macd([10.0] * 50)
    assert all(abs(x) < 1e-12 for x in m["dif"] + m["dea"] + m["hist"])


def test_macd_definition_and_uptrend():
    closes = [100 + i for i in range(60)]
    m = ts.macd(closes)
    assert len(m["dif"]) == len(m["dea"]) == len(m["hist"]) == 60
    e12, e26 = ts.ema(closes, 12), ts.ema(closes, 26)
    assert m["dif"][-1] == pytest.approx(e12[-1] - e26[-1])
    assert m["hist"][-1] == pytest.approx(2 * (m["dif"][-1] - m["dea"][-1]))
    assert m["dif"][-1] > 0  # 持续上涨时快线在慢线上方


def test_rsi_extremes():
    assert ts.rsi(list(range(1, 31)), 14)[-1] == 100.0
    assert ts.rsi(list(range(30, 0, -1)), 14)[-1] == 0.0
    assert ts.rsi([5.0] * 30, 14)[-1] == 50.0


def test_rsi_leading_none_and_range():
    closes = [10, 11, 10.5, 11.5, 11, 12, 11.8, 12.5, 12.2, 13, 12.7, 13.5, 13.1, 14, 13.6, 14.2, 13.9]
    out = ts.rsi(closes, 14)
    assert out[:14] == [None] * 14
    assert all(0 <= v <= 100 for v in out[14:])


def test_rsi_first_value_hand_calculated():
    # 14 次变动：7 次 +1，7 次 -0.5 → 平均涨 0.5，平均跌 0.25 → RS = 2 → RSI = 66.67
    closes = [10.0]
    for i in range(14):
        closes.append(closes[-1] + (1 if i % 2 == 0 else -0.5))
    assert ts.rsi(closes, 14)[14] == pytest.approx(100 - 100 / 3)


def test_pct_return():
    assert ts.pct_return([100, 101, 110], 2) == pytest.approx(10.0)
    assert ts.pct_return([100, 110], 5) is None


def test_volatility_zero_for_constant_growth():
    closes = [100 * (1.01 ** i) for i in range(30)]
    assert ts.annualized_volatility(closes, 20) == pytest.approx(0.0, abs=1e-9)
    assert ts.annualized_volatility([1, 2, 3], 20) is None


def test_ma_state():
    assert ts.ma_state(12, 11, 10) == "多头排列"
    assert ts.ma_state(9, 10, 11) == "空头排列"
    assert ts.ma_state(10.5, 11, 10) == "震荡"
    assert ts.ma_state(10, None, 10) == "数据不足"


def test_summarize_on_uptrend():
    closes = [100.0 + i for i in range(80)]
    s = ts.summarize(closes)
    assert s["close"] == 179.0
    assert s["ma5"] == 177.0          # (175+...+179)/5
    assert s["ma20"] == 169.5
    assert s["ma60"] == 149.5
    assert s["ma_state"] == "多头排列"
    assert s["rsi14"] == 100.0
    assert s["return_5d"] == pytest.approx((179 / 174 - 1) * 100, abs=0.01)


def test_summarize_short_series_has_none():
    s = ts.summarize([10.0, 10.5, 10.2])
    assert s["ma60"] is None and s["rsi14"] is None and s["ma_state"] == "数据不足"


def test_series_lengths_match():
    bars = [{"date": f"2024-01-{i + 1:02d}", "close": 10 + math.sin(i)} for i in range(25)]
    out = ts.series(bars)
    assert all(len(v) == 25 for v in out.values())
