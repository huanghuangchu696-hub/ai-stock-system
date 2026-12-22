"""AI 文字总结服务（可插拔）。

- 配置了环境变量 LLM_API_KEY 时：调用 OpenAI 兼容的 /chat/completions 接口。
  可选 LLM_BASE_URL（默认 https://api.openai.com/v1）和 LLM_MODEL（默认 gpt-4o-mini）。
- 没有配置时：返回基于规则的文字总结，并明确标注“未接入大模型”。
密钥只从环境变量读取，代码和仓库里不保存任何密钥。
"""
from __future__ import annotations

import json
import os

import httpx

from backend.utils.http import get_client

NOT_CONNECTED = "未接入大模型"
SYSTEM_PROMPT = (
    "你是一名严谨的 A 股分析助教。只能依据用户给出的 JSON 数据做总结，"
    "不得补充或编造数据里没有的数字和事实。用简体中文，分“技术面”“基本面”“风险与局限”三段，"
    "总共不超过 300 字。不给出买卖建议，结尾注明：仅供学习，不构成投资建议。"
)


def llm_config() -> dict:
    key = os.environ.get("LLM_API_KEY", "").strip()
    return {
        "configured": bool(key),
        "base_url": os.environ.get("LLM_BASE_URL", "https://api.openai.com/v1").strip().rstrip("/"),
        "model": os.environ.get("LLM_MODEL", "gpt-4o-mini").strip(),
    }


def _fmt(v, suffix="") -> str:
    return "缺失" if v is None else f"{v}{suffix}"


def rule_based_summary(facts: dict) -> str:
    """不调用任何模型，直接把数据翻译成几句话。"""
    t = facts.get("technical") or {}
    f = facts.get("fundamental") or {}
    s = facts.get("score") or {}
    p = facts.get("prediction") or {}
    lines = [f"{facts.get('name') or ''}（{facts.get('code')}），数据日期 {facts.get('latest_date') or '未知'}。"]
    if t:
        lines.append(
            f"技术面：收盘 {_fmt(t.get('close'))}，MA20 {_fmt(t.get('ma20'))}，MA60 {_fmt(t.get('ma60'))}，"
            f"均线状态为{t.get('ma_state', '未知')}；MACD 的 DIF {_fmt(t.get('macd_dif'))}、DEA {_fmt(t.get('macd_dea'))}；"
            f"RSI14 为 {_fmt(t.get('rsi14'))}；近 20 日涨跌幅 {_fmt(t.get('return_20d'), '%')}。"
        )
    else:
        lines.append("技术面：没有取到日线数据。")
    if f:
        note = "（金融类公司，负债率不能和一般企业比较）" if f.get("is_financial") else ""
        lines.append(
            f"基本面：{f.get('balance_report') or '最新一期'}资产负债率 {_fmt(f.get('debt_ratio'), '%')}{note}；"
            f"{f.get('roe_report') or '最近年报'}加权 ROE {_fmt(f.get('roe'), '%')}；"
            f"{f.get('growth_report') or '最新一期'}营收同比 {_fmt(f.get('revenue_yoy'), '%')}、"
            f"归母净利润同比 {_fmt(f.get('profit_yoy'), '%')}。"
        )
    else:
        lines.append("基本面：没有取到财报数据。")
    if s.get("total") is not None:
        lines.append(f"规则打分：{s['total']} / 100（原始 {s.get('raw_score')} / {s.get('raw_max')}）。"
                     + (f"未计分项：{'、'.join(s['skipped'])}。" if s.get("skipped") else ""))
    if p.get("available"):
        b = p["backtest"]
        lines.append(
            f"基线预测：{p['signal']['direction']}（规则：{p['rule']}）。样本外 {b['test_samples']} 个样本命中率 "
            f"{b['test_hit_rate'] * 100:.1f}%，95% 区间 {b['test_ci95'][0] * 100:.0f}%–{b['test_ci95'][1] * 100:.0f}%。{p['verdict']}"
        )
    elif p:
        lines.append(f"基线预测：未给出。{p.get('reason', '')}")
    lines.append("以上是按固定规则把数据转成的文字，没有经过大模型，也没有任何主观判断。仅供学习，不构成投资建议。")
    return "\n".join(lines)


def summarize(facts: dict) -> dict:
    cfg = llm_config()
    fallback = rule_based_summary(facts)
    if not cfg["configured"]:
        return {"mode": "rule", "label": f"{NOT_CONNECTED}：以下为基于规则的文字总结",
                "text": fallback, "model": None, "error": None}
    try:
        resp = get_client().post(
            f"{cfg['base_url']}/chat/completions",
            headers={"Authorization": f"Bearer {os.environ['LLM_API_KEY'].strip()}",
                     "Content-Type": "application/json"},
            json={
                "model": cfg["model"],
                "temperature": 0.2,
                "messages": [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": json.dumps(facts, ensure_ascii=False)},
                ],
            },
            timeout=30,
        )
        resp.raise_for_status()
        text = resp.json()["choices"][0]["message"]["content"].strip()
        if not text:
            raise ValueError("大模型返回了空内容")
        return {"mode": "llm", "label": f"由大模型生成（{cfg['model']}），内容可能有误，请对照上面的原始数据",
                "text": text, "model": cfg["model"], "error": None}
    except httpx.TimeoutException:
        reason = "大模型接口响应超时（超过 30 秒）"
    except httpx.HTTPStatusError as exc:
        reason = f"大模型接口返回错误（HTTP {exc.response.status_code}），请检查 key、base_url 和模型名"
    except (httpx.HTTPError, KeyError, IndexError, ValueError, TypeError) as exc:
        reason = f"大模型调用失败：{type(exc).__name__}"
    return {"mode": "rule", "label": f"大模型调用失败，已改用基于规则的文字总结（{reason}）",
            "text": fallback, "model": cfg["model"], "error": reason}
