"""投资报告：生成某只股票的 Markdown 分析报告，保存到项目根目录的 reports/。"""
import re
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, HTTPException

from backend.api.analysis import full_analysis
from backend.utils.codes import parse_code
from backend.utils.http import DataSourceError

router = APIRouter(prefix="/api/reports", tags=["报告"])

REPORTS_DIR = Path(__file__).resolve().parents[2] / "reports"
FILENAME_RE = re.compile(r"^\d{6}_\d{8}-\d{6}\.md$")


def yi(v) -> str:
    """元 → 亿元。"""
    return "缺失" if v is None else f"{v / 1e8:,.2f} 亿"


def num(v, suffix="") -> str:
    return "缺失" if v is None else f"{v}{suffix}"


def render_markdown(a: dict, generated_at: datetime) -> str:
    """纯函数：把 full_analysis 的结果渲染成 Markdown。"""
    L: list[str] = []
    title = f"{a.get('name') or ''}（{a['code']}）分析报告".strip()
    L += [f"# {title}", "",
          f"- 生成时间：{generated_at:%Y-%m-%d %H:%M:%S}",
          f"- 行情数据日期：{a.get('latest_date') or '未取到'}",
          "- 数据来源：东方财富公开接口（行情、财报、公告）；行情备用源为腾讯财经",
          "", "> 仅供学习，不构成投资建议。打分是规则检查，预测只是基线，预测能力有限。", ""]

    if a.get("errors"):
        L += ["## 未能获取的部分", ""] + [f"- {e}" for e in a["errors"]] + [""]

    L += ["## 一、资产负债表", ""]
    bal = (a.get("fundamental") or {}).get("balance")
    if bal:
        s = bal["latest"]
        idn = s["identity"]
        L += [f"报告期：{s['report_name']}（披露日 {s['notice_date']}），报表类型：{bal['statement_type']}", "",
              "| 项目 | 金额 |", "| --- | --- |",
              f"| 资产合计 | {yi(s['total_assets'])} |",
              f"| 负债合计 | {yi(s['total_liabilities'])} |",
              f"| 所有者权益合计 | {yi(s['total_equity'])} |", "",
              f"验算：资产 − （负债 + 权益） = {idn['difference']} 元，"
              f"{'等式成立 ✓' if idn['balanced'] else '等式不成立 ✗，请核对数据'}", "",
              f"- 资产负债率：{num(s['ratios']['debt_ratio'], '%')}",
              f"- 权益乘数：{num(s['ratios']['equity_multiplier'])}",
              f"- 流动比率：{num(s['ratios']['current_ratio'])}", ""]
        if bal.get("note"):
            L += [f"注意：{bal['note']}", ""]
        L += ["最近几期：", "", "| 报告期 | 资产 | 负债 | 权益 | 负债率 |", "| --- | --- | --- | --- | --- |"]
        for st in bal["statements"]:
            L.append(f"| {st['report_name']} | {yi(st['total_assets'])} | {yi(st['total_liabilities'])} | "
                     f"{yi(st['total_equity'])} | {num(st['ratios']['debt_ratio'], '%')} |")
        L.append("")
    else:
        L += ["没有取到资产负债表。", ""]

    L += ["## 二、主要财务指标", ""]
    ind = (a.get("fundamental") or {}).get("indicators")
    if ind:
        L += ["| 报告期 | 加权ROE | 毛利率 | 净利率 | 营收同比 | 净利润同比 | 每股收益 |",
              "| --- | --- | --- | --- | --- | --- | --- |"]
        for h in ind["history"][:6]:
            f2 = lambda v: "—" if v is None else f"{v:.2f}%"
            L.append(f"| {h['report_name']} | {f2(h['roe'])} | {f2(h['gross_margin'])} | {f2(h['net_margin'])} | "
                     f"{f2(h['revenue_yoy'])} | {f2(h['profit_yoy'])} | {num(h['eps'])} |")
        L += ["", "说明：季报的 ROE 是年初至今的累计值，不能直接和年报比。", ""]
    else:
        L += ["没有取到主要财务指标。", ""]

    L += ["## 三、技术指标", ""]
    t = a.get("technical")
    if t:
        L += [f"- 收盘价：{num(t['close'])}",
              f"- MA5 / MA20 / MA60：{num(t['ma5'])} / {num(t['ma20'])} / {num(t['ma60'])}（{t['ma_state']}）",
              f"- MACD：DIF {num(t['macd_dif'])}，DEA {num(t['macd_dea'])}，柱 {num(t['macd_hist'])}"
              + (f"，当日{t['macd_cross']}" if t.get("macd_cross") else ""),
              f"- RSI14：{num(t['rsi14'])}",
              f"- 近 5 / 20 / 60 日涨跌幅：{num(t['return_5d'], '%')} / {num(t['return_20d'], '%')} / {num(t['return_60d'], '%')}",
              f"- 20 日年化波动率：{num(t['volatility_20d'], '%')}",
              "", f"计算方法：{a.get('technical_method')}", ""]
    else:
        L += ["没有取到日线数据。", ""]

    L += ["## 四、规则打分", ""]
    sc = a["score"]
    if sc["total"] is None:
        L += ["数据不足，没有打分。", ""]
    else:
        L += [f"总分：**{sc['total']} / 100**（原始 {sc['raw_score']} / {sc['raw_max']}）", ""]
    L += ["| 项目 | 得分 | 满分 | 理由 |", "| --- | --- | --- | --- |"]
    for it in sc["items"]:
        L.append(f"| {it['name']} | {'不计分' if it['score'] is None else it['score']} | {it['max']} | {it['reason']} |")
    L += ["", sc["explain"], ""]

    L += ["## 五、基线预测（仅供学习）", ""]
    p = a.get("prediction")
    if p and p.get("available"):
        b = p["backtest"]
        L += [f"- 规则：{p['rule']}",
              f"- 当前输出：未来 {p['horizon_days']} 个交易日{p['signal']['direction']}",
              f"- 样本外命中率：{b['test_hit_rate'] * 100:.1f}%（{b['test_hits']} / {b['test_samples']}），"
              f"95% 置信区间 {b['test_ci95'][0] * 100:.1f}%–{b['test_ci95'][1] * 100:.1f}%",
              f"- 对照：测试段里“永远猜一个方向”最高能到 {b['naive_best_hit_rate'] * 100:.1f}%",
              f"- 结论：{p['verdict']}",
              f"- 说明：{b['note']}", "", f"**{p['disclaimer']}**", ""]
    elif p:
        L += [f"没有给出预测。{p.get('reason', '')}", "", f"**{p['disclaimer']}**", ""]
    else:
        L += ["没有取到日线数据，无法回测。", ""]

    L += ["## 六、近期公告", ""]
    news = a.get("news") or {}
    if news.get("items"):
        for n in news["items"]:
            L.append(f"- {n['date']} [{n['title']}]({n['url']})" if n.get("url") else f"- {n['date']} {n['title']}")
        L.append("")
    else:
        L += [news.get("reason") or "没有公告数据。", ""]

    L += ["## 七、文字总结", ""]
    ai = a.get("ai") or {}
    L += [f"*{ai.get('label', '')}*", "", ai.get("text", ""), "",
          "---", "免责声明：本报告由程序根据公开数据自动生成，可能有错误或延迟，仅供学习，不构成投资建议。", ""]
    return "\n".join(L)


@router.get("")
def list_reports():
    REPORTS_DIR.mkdir(exist_ok=True)
    items = []
    for p in sorted(REPORTS_DIR.glob("*.md"), key=lambda x: x.stat().st_mtime, reverse=True):
        if not FILENAME_RE.match(p.name):
            continue
        with open(p, encoding="utf-8") as f:
            title = f.readline().lstrip("# ").strip()
        items.append({"filename": p.name, "title": title, "code": p.name[:6],
                      "created_at": p.stat().st_mtime, "size": p.stat().st_size})
    return {"items": items}


@router.post("/{code}")
def create_report(code: str):
    sc = parse_code(code)
    a = full_analysis(sc.code, with_ai=True)
    if a["technical"] is None and not a["fundamental"]["balance"] and not a["fundamental"]["indicators"]:
        raise DataSourceError("行情和财报都没有取到，无法生成报告：" + "；".join(a["errors"]))
    now = datetime.now()
    filename = f"{sc.code}_{now:%Y%m%d-%H%M%S}.md"
    REPORTS_DIR.mkdir(exist_ok=True)
    content = render_markdown(a, now)
    (REPORTS_DIR / filename).write_text(content, encoding="utf-8")
    return {"filename": filename, "title": content.splitlines()[0].lstrip("# "), "content": content,
            "errors": a["errors"]}


@router.get("/file/{filename}")
def read_report(filename: str):
    if not FILENAME_RE.match(filename):
        raise HTTPException(status_code=400, detail="报告文件名不合法")
    path = REPORTS_DIR / filename
    if not path.is_file():
        raise HTTPException(status_code=404, detail="没有找到这份报告")
    return {"filename": filename, "content": path.read_text(encoding="utf-8")}


@router.delete("/file/{filename}")
def delete_report(filename: str):
    if not FILENAME_RE.match(filename):
        raise HTTPException(status_code=400, detail="报告文件名不合法")
    path = REPORTS_DIR / filename
    if not path.is_file():
        raise HTTPException(status_code=404, detail="没有找到这份报告")
    path.unlink()
    return {"ok": True}
