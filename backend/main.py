"""AI 股票分析系统后端入口。

启动：uvicorn backend.main:app --host 0.0.0.0 --port 8000
前端静态页面由本服务直接托管，打开 http://localhost:8000 即可。
"""
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from backend.api import analysis, market, reports, screener
from backend.utils.http import DataSourceError

FRONTEND_DIR = Path(__file__).resolve().parents[1] / "frontend"

app = FastAPI(
    title="AI 股票分析系统（A 股，学习用）",
    description="行情、技术指标、资产负债表、规则打分、基线预测和报告。仅供学习，不构成投资建议。",
    version="0.1.0",
)


@app.exception_handler(DataSourceError)
async def data_source_error(_: Request, exc: DataSourceError):
    return JSONResponse(status_code=502, content={"detail": str(exc)})


@app.exception_handler(ValueError)
async def value_error(_: Request, exc: ValueError):
    return JSONResponse(status_code=400, content={"detail": str(exc)})


@app.get("/api/health")
def health():
    return {"ok": True}


app.include_router(market.router)
app.include_router(analysis.router)
app.include_router(screener.router)
app.include_router(reports.router)


@app.get("/", include_in_schema=False)
def index():
    return RedirectResponse("/dashboard/")


# 放在最后：/dashboard/、/stock/、/screener/、/analysis/、/reports/ 及公共 css/js
app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")
