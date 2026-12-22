"""联网测试：访问真实公开数据源。默认不运行，用 `pytest -m network` 运行。"""
import pytest
from fastapi.testclient import TestClient

from backend.main import app

pytestmark = pytest.mark.network
client = TestClient(app)


@pytest.mark.parametrize("code", ["600519", "000001"])
def test_balance_sheet_identity_real_data(code):
    r = client.get(f"/api/analysis/{code}/fundamental")
    assert r.status_code == 200
    bal = r.json()["balance"]
    assert bal is not None
    for st in bal["statements"]:
        assert st["identity"]["balanced"], st
        assert abs(st["total_assets"] - st["total_liabilities"] - st["total_equity"]) <= 1


def test_kline_and_quote():
    k = client.get("/api/market/kline/600519?days=60").json()
    assert len(k["bars"]) == 60 and k["bars"][-1]["close"] > 0
    q = client.get("/api/market/quote/600519").json()
    assert q["price"] == k["bars"][-1]["close"]


def test_search_by_name_and_code():
    r = client.get("/api/market/search", params={"q": "600519"}).json()
    assert r["results"][0]["code"] == "600519"
    name = r["results"][0]["name"]
    r2 = client.get("/api/market/search", params={"q": name}).json()
    assert any(x["code"] == "600519" for x in r2["results"])


def test_analysis_and_prediction_labels():
    a = client.get("/api/analysis/600519").json()
    assert a["score"]["items"] and all(i["reason"] for i in a["score"]["items"])
    assert "不构成投资建议" in a["prediction"]["disclaimer"]


def test_bad_code_is_400():
    assert client.get("/api/market/quote/abc").status_code == 400
