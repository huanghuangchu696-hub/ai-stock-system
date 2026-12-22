"""打分逻辑单元测试：固定输入，不联网。"""
from backend.models import scoring


def test_trend_all_conditions():
    it = scoring.score_trend(12, 11, 10)
    assert it["score"] == 20 and it["max"] == 20
    assert "收盘价高于 MA20" in it["reason"]


def test_trend_none_and_partial():
    assert scoring.score_trend(9, 10, 11)["score"] == 0
    assert scoring.score_trend(10.5, 10, 11)["score"] == 7  # 只有“高于 MA20”成立
    assert scoring.score_trend(10, None, 11)["score"] is None


def test_macd():
    assert scoring.score_macd(1.0, 0.5)["score"] == 10
    assert scoring.score_macd(-1.0, -1.5)["score"] == 6
    assert scoring.score_macd(0.5, 1.0)["score"] == 4
    assert scoring.score_macd(-1.0, -0.5)["score"] == 0


def test_rsi_bands():
    assert scoring.score_rsi(85)["score"] == 2
    assert scoring.score_rsi(75)["score"] == 5
    assert scoring.score_rsi(55)["score"] == 10
    assert scoring.score_rsi(35)["score"] == 6
    assert scoring.score_rsi(20)["score"] == 4
    assert scoring.score_rsi(None)["score"] is None


def test_debt_bands_and_financial():
    assert scoring.score_debt(11.9)["score"] == 20
    assert scoring.score_debt(45)["score"] == 16
    assert scoring.score_debt(55)["score"] == 12
    assert scoring.score_debt(65)["score"] == 8
    assert scoring.score_debt(80)["score"] == 3
    fin = scoring.score_debt(90.6, is_financial=True)
    assert fin["score"] is None and "不适用" in fin["reason"]


def test_roe_bands():
    assert scoring.score_roe(25)["score"] == 25
    assert scoring.score_roe(16)["score"] == 20
    assert scoring.score_roe(12)["score"] == 14
    assert scoring.score_roe(6)["score"] == 8
    assert scoring.score_roe(1)["score"] == 3
    assert scoring.score_roe(-3)["score"] == 0


def test_growth():
    assert scoring.score_growth(20, 20)["score"] == 15
    assert scoring.score_growth(5, -3)["score"] == 4.5
    assert scoring.score_growth(None, None)["score"] is None


def test_every_item_has_reason():
    out = scoring.score_stock(
        {"close": 12, "ma20": 11, "ma60": 10, "macd_dif": 1, "macd_dea": 0.5, "rsi14": 55},
        {"debt_ratio": 20, "is_financial": False, "roe": 25, "revenue_yoy": 20, "profit_yoy": 20},
    )
    assert out["total"] == 100.0 and out["raw_max"] == 100
    assert len(out["items"]) == 6
    assert all(i["reason"] for i in out["items"])
    assert out["skipped"] == []


def test_missing_items_are_skipped_and_total_rescaled():
    out = scoring.score_stock(
        {"close": 12, "ma20": 11, "ma60": 10, "macd_dif": 1, "macd_dea": 0.5, "rsi14": 55},
        {"debt_ratio": 90, "is_financial": True, "roe": 9, "revenue_yoy": 2, "profit_yoy": 2},
    )
    assert "财务安全（资产负债率）" in out["skipped"]
    assert out["raw_max"] == 80                      # 100 - 20（负债率不计分）
    assert out["raw_score"] == 20 + 10 + 10 + 8 + 9  # 趋势+MACD+RSI+ROE+成长
    assert out["total"] == round(57 / 80 * 100, 1)


def test_no_data_at_all():
    out = scoring.score_stock({}, {})
    assert out["total"] is None and len(out["skipped"]) == 6
