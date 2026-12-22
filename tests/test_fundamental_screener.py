"""基本面计算、选股条件、代码解析、报告渲染、无 key 时的 AI 回退：不联网。"""
from datetime import datetime

import pytest

from backend.api import reports, screener
from backend.models import scoring
from backend.services import ai_service
from backend.services import fundamental_service as fs
from backend.utils.codes import parse_code


def test_identity_holds():
    assert fs.check_identity(150, 50, 100)["balanced"] is True
    assert fs.check_identity(150.004, 50, 100)["balanced"] is True   # 四舍五入误差
    bad = fs.check_identity(170, 50, 100)
    assert bad["balanced"] is False and bad["difference"] == 20


def test_balance_ratios():
    r = fs.balance_ratios(150, 50, 100, current_assets=90, current_liabilities=30)
    assert r["debt_ratio"] == 33.33 and r["equity_ratio"] == 66.67
    assert r["equity_multiplier"] == 1.5 and r["debt_to_equity"] == 0.5 and r["current_ratio"] == 3.0
    assert fs.balance_ratios(150, 50, 100)["current_ratio"] is None
    assert fs.balance_ratios(0, 0, 0)["debt_ratio"] is None


def test_build_statement():
    st = fs.build_statement({"REPORT_DATE": "2024-12-31 00:00:00", "REPORT_DATE_NAME": "测试年报",
                             "NOTICE_DATE": "2025-03-30 00:00:00", "TOTAL_ASSETS": 180000.0,
                             "TOTAL_LIABILITIES": 0.0, "TOTAL_EQUITY": 180000.0})
    assert st["report_date"] == "2024-12-31" and st["identity"]["balanced"]
    assert st["ratios"]["debt_ratio"] == 0.0


def test_build_indicators_picks_latest_annual():
    rows = [
        {"ORG_TYPE": "通用", "REPORT_TYPE": "三季报", "REPORT_DATE_NAME": "X三季报", "ROEJQ": 9.0, "ZCFZL": 40.0},
        {"ORG_TYPE": "通用", "REPORT_TYPE": "年报", "REPORT_DATE_NAME": "X年报", "ROEJQ": 12.0, "ZCFZL": 42.0},
    ]
    out = fs.build_indicators(rows)
    assert out["latest"]["report_name"] == "X三季报" and out["latest_annual"]["roe"] == 12.0
    assert out["is_financial"] is False


def test_parse_code():
    assert parse_code("600519").secucode == "600519.SH" and parse_code("600519").secid == "1.600519"
    assert parse_code("000001.SZ").secid == "0.000001" and parse_code("sz300750").market == "深A"
    assert parse_code("688981").exchange == "SH" and parse_code("920001").exchange == "BJ"
    with pytest.raises(ValueError):
        parse_code("茅台")


ROW = {"debt_ratio": 35.0, "roe": 18.0, "return_20d": 4.0, "ma_state": "多头排列", "rsi14": 58.0,
       "is_financial": False, "org_type": "通用"}


def test_screener_match_all_pass_with_reasons():
    ok, reasons = screener.match(ROW, max_debt_ratio=50, min_roe=15, min_return_20d=0, ma_state="多头排列",
                                 max_rsi=70, exclude_financial=True)
    assert ok and len(reasons) == 6 and all(r.startswith("✓") for r in reasons)


def test_screener_match_fail_and_missing():
    ok, reasons = screener.match(ROW, max_debt_ratio=30)
    assert not ok and reasons[0].startswith("✗")
    ok, reasons = screener.match({"roe": None}, min_roe=10)
    assert not ok and "缺数据" in reasons[0]
    ok, reasons = screener.match(ROW)
    assert ok and "没有设置任何条件" in reasons[0]


def test_ai_fallback_without_key(monkeypatch):
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    out = ai_service.summarize({"code": "000000", "name": "测试公司", "latest_date": "2024-01-02",
                                "technical": {"close": 10, "ma20": 9, "ma60": 8, "ma_state": "多头排列"},
                                "fundamental": {"debt_ratio": 30.0, "roe": 12.0}, "score": {}, "prediction": None})
    assert out["mode"] == "rule" and ai_service.NOT_CONNECTED in out["label"]
    assert "测试公司" in out["text"] and "不构成投资建议" in out["text"]


def test_report_markdown_render():
    score = scoring.score_stock({"close": 12, "ma20": 11, "ma60": 10}, {"debt_ratio": 20})
    a = {"code": "000000", "name": "测试公司", "latest_date": "2024-01-02", "errors": ["基线预测：测试用的错误"],
         "fundamental": {"balance": None, "indicators": None}, "technical": None, "technical_method": None,
         "score": score, "prediction": None, "news": {"items": [], "reason": "测试：没有公告"},
         "ai": {"label": "未接入大模型", "text": "规则总结"}}
    md = reports.render_markdown(a, datetime(2024, 1, 2, 3, 4, 5))
    assert md.startswith("# 测试公司（000000）分析报告")
    assert "不构成投资建议" in md and "测试用的错误" in md and "测试：没有公告" in md
    assert "| 趋势（均线位置） | 20 | 20 |" in md
    assert reports.FILENAME_RE.match("000000_20240102-030405.md")
    assert not reports.FILENAME_RE.match("../etc/passwd")
