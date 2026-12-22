"""行情相关接口。"""
from fastapi import APIRouter, Query

from backend.services import market_service

router = APIRouter(prefix="/api/market", tags=["行情"])


@router.get("/search")
def search(q: str = Query(..., min_length=1, max_length=30, description="公司名称或代码")):
    return market_service.search(q)


@router.get("/overview")
def overview():
    """首页：三大指数 + 固定股票池的最新日线行情。"""
    pool = market_service.pool_quotes()
    return {"indices": market_service.index_quotes(), **pool}


@router.get("/quote/{code}")
def quote(code: str):
    return market_service.quote(code)


@router.get("/kline/{code}")
def kline(code: str, days: int = Query(250, ge=5, le=1000)):
    return market_service.kline(code, days)
