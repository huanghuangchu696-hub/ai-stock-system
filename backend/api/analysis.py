"""分析相关接口：技术面、基本面、公告、打分、基线预测、AI 总结。"""
from fastapi import APIRouter, Query

from backend.models import prediction, scoring
from backend.services import ai_service, fundamental_service, news_service, technical_service
from backend.utils.http import DataSourceError

router = APIRouter(prefix="/api/analysis", tags=["分析"])


def fund_facts(fund: dict) -> dict:
    """从基本面数据里取出打分和总结要用的几个数。"""
    bal, ind = fund.get("balance"), fund.get("indicators")
    facts: dict = {}
    if bal:
        facts["debt_ratio"] = bal["latest"]["ratios"]["debt_ratio"]
        facts["balance_report"] = bal["latest"]["report_name"]
        facts["is_financial"] = bal["statement_type"] != "一般企业"
    if ind:
        facts.setdefault("is_financial", ind["is_financial"])
        facts.setdefault("debt_ratio", ind["latest"]["debt_ratio"])
        annual = ind.get("latest_annual")
        if annual:
            facts["roe"], facts["roe_report"] = annual["roe"], annual["report_name"]
        facts["revenue_yoy"] = ind["latest"]["revenue_yoy"]
        facts["profit_yoy"] = ind["latest"]["profit_yoy"]
        facts["growth_report"] = ind["latest"]["report_name"]
    for key in ("debt_ratio", "roe", "revenue_yoy", "profit_yoy"):
        if facts.get(key) is not None:
            facts[key] = round(facts[key], 2)
    return facts


def full_analysis(code: str, with_ai: bool = True) -> dict:
    """汇总一只股票的全部分析。各部分独立容错，失败的部分写进 errors。"""
    errors: list[str] = []
    tech = None
    try:
        tech = technical_service.analyze(code, 120)
    except DataSourceError as exc:
        errors.append(f"技术面：{exc}")
    fund = fundamental_service.overview(code)
    errors.extend(fund["errors"])
    ff = fund_facts(fund)
    score = scoring.score_stock(tech["summary"] if tech else {}, ff)
    pred = None
    try:
        pred = prediction.predict(code)
    except DataSourceError as exc:
        errors.append(f"基线预测：{exc}")
    news = news_service.announcements(code, 8)
    name = (tech or {}).get("name") or (fund.get("balance") or {}).get("name") \
        or (fund.get("indicators") or {}).get("name")
    from backend.utils.codes import parse_code
    out = {
        "code": parse_code(code).code, "name": name,
        "latest_date": tech["latest_date"] if tech else None,
        "technical": tech["summary"] if tech else None,
        "technical_method": tech["method"] if tech else None,
        "fundamental": fund, "fundamental_facts": ff,
        "score": score, "prediction": pred, "news": news, "errors": errors,
        "disclaimer": "本页所有内容仅供学习，不构成投资建议。打分是规则检查，预测只是基线，预测能力有限。",
    }
    if with_ai:
        out["ai"] = ai_service.summarize({
            "code": out["code"], "name": name, "latest_date": out["latest_date"],
            "technical": out["technical"], "fundamental": ff,
            "score": {k: score[k] for k in ("total", "raw_score", "raw_max", "skipped")},
            "prediction": pred,
        })
    return out


@router.get("/llm-status")
def llm_status():
    cfg = ai_service.llm_config()
    return {"configured": cfg["configured"], "model": cfg["model"] if cfg["configured"] else None,
            "label": "已配置大模型" if cfg["configured"] else ai_service.NOT_CONNECTED}


@router.get("/{code}")
def analysis(code: str, ai: bool = Query(True, description="是否生成文字总结")):
    return full_analysis(code, ai)


@router.get("/{code}/technical")
def technical(code: str, days: int = Query(250, ge=20, le=1000)):
    return technical_service.analyze(code, days)


@router.get("/{code}/fundamental")
def fundamental(code: str):
    return fundamental_service.overview(code)


@router.get("/{code}/news")
def news(code: str, size: int = Query(10, ge=1, le=50)):
    return news_service.announcements(code, size)


@router.get("/{code}/score")
def score(code: str):
    tech = technical_service.analyze(code, 60)
    ff = fund_facts(fundamental_service.overview(code))
    return {"code": tech["code"], "name": tech["name"], "latest_date": tech["latest_date"],
            **scoring.score_stock(tech["summary"], ff)}


@router.get("/{code}/prediction")
def predict(code: str):
    return prediction.predict(code)
