# ai-stock-system：A 股股票分析系统（学习用）

一个可以直接运行的 A 股分析小系统：Python（FastAPI）后端 + 纯 HTML/CSS/JS 前端。
数据全部来自公开接口，项目里没有任何编造的行情或财务数字。

> **免责声明**：本项目仅供学习，不构成投资建议。打分只是规则检查，预测只是一个基线，预测能力有限。
> 数据可能有延迟或错误，请以交易所和公司公告为准。

## 能做什么

| 页面 | 地址 | 内容 |
| --- | --- | --- |
| 股票首页 | `/dashboard/` | 三大指数、30 只股票池的最新日线行情、按名称或代码搜索 |
| 股票详情 | `/stock/?code=600519` | 行情、走势图与均线、MACD、RSI、资产负债表（验算 资产 = 负债 + 权益）、主要财务指标、近期公告 |
| 智能选股 | `/screener/` | 在股票池里按负债率、ROE、涨跌幅、均线状态、RSI 筛选，逐条给出理由 |
| AI分析 | `/analysis/?code=600519` | 规则打分（每项有理由）、基线预测（带样本外命中率）、文字总结 |
| 投资报告 | `/reports/` | 生成 Markdown 报告，保存到 `reports/`，可在页面查看 |

接口文档（自动生成）：启动后打开 `/docs`。

## 目录说明

```
ai-stock-system/
├── frontend/                 前端页面（无需构建，由后端直接托管）
│   ├── dashboard/ stock/ screener/ analysis/ reports/   五个页面，各一个 index.html
│   ├── common.css            公共样式
│   └── common.js             公共函数（请求、格式化、搜索框、折线图）
├── backend/
│   ├── main.py               入口：注册接口、托管前端、统一中文报错
│   ├── api/                  market.py / analysis.py / screener.py / reports.py
│   ├── services/
│   │   ├── market_service.py       公司列表、日 K 线、行情
│   │   ├── technical_service.py    均线、MACD、RSI 等（纯 Python 自己算）
│   │   ├── fundamental_service.py  资产负债表、负债率、主要财务指标
│   │   ├── ai_service.py           文字总结（可接入大模型，没接入时用规则）
│   │   └── news_service.py         公司公告
│   ├── models/
│   │   ├── scoring.py        透明的规则打分
│   │   └── prediction.py     动量/反转基线 + 样本外回测
│   ├── database/db.py        SQLite 缓存（运行后生成 cache.db）
│   └── utils/                HTTP 封装（超时、重试、中文报错）、代码解析
├── data/                     运行时自动保存的日线 CSV（kline_代码.csv）
├── models/                   运行时保存的基线回测结果（baseline_代码.json）
├── reports/                  生成的 Markdown 报告
├── tests/                    pytest 测试
├── requirements.txt
└── README.md
```

另有三个辅助文件：`pytest.ini`（测试配置）、`.gitignore`、`.replit`（Replit 启动命令）。

## 启动

需要 Python 3.10 或更高版本。

### 本地

```bash
cd ai-stock-system
python -m venv .venv
source .venv/bin/activate        # Windows 用：.venv\Scripts\activate
pip install -r requirements.txt
uvicorn backend.main:app --host 0.0.0.0 --port 8000
```

浏览器打开 <http://localhost:8000>。

### Replit

1. 新建一个 Python Repl，把本项目的全部文件上传到根目录（或从 GitHub 导入）。
2. 在 Shell 里执行：
   ```bash
   pip install -r requirements.txt
   uvicorn backend.main:app --host 0.0.0.0 --port 8000
   ```
   项目自带的 `.replit` 已经把 Run 按钮设为同样的命令。如果 Replit 提示配置不兼容，以 Shell 里的命令为准。
3. 在 Webview 里打开页面。

注意：数据源是国内的公开接口，从海外服务器（包括 Replit）访问可能较慢或偶尔失败，页面会显示具体的中文原因。

## 接入大模型（可选）

不配置也能用：文字总结会用固定规则生成，并明确标注“未接入大模型”。

要接入任何 OpenAI 兼容的接口，设置环境变量后重启服务：

| 环境变量 | 说明 | 默认值 |
| --- | --- | --- |
| `LLM_API_KEY` | 接口密钥（必填才会启用） | 无 |
| `LLM_BASE_URL` | 接口地址，写到 `/v1` 为止 | `https://api.openai.com/v1` |
| `LLM_MODEL` | 模型名 | `gpt-4o-mini` |

- 本地：`export LLM_API_KEY=你的key`（Windows PowerShell：`$env:LLM_API_KEY="你的key"`）
- Replit：在 **Secrets** 里添加，不要写进代码。

密钥只从环境变量读取。**不要把密钥写进代码或提交到 GitHub。**
大模型只拿到本系统算出的数据，并被要求不得补充数据以外的事实；但它仍可能出错，请对照页面上的原始数据。

## 数据来源

| 数据 | 来源 |
| --- | --- |
| 公司列表 | 东方财富数据中心 `RPT_F10_ORG_BASICINFO` |
| 日 K 线（前复权） | 东方财富 `push2his`；失败时自动改用腾讯财经 |
| 资产负债表、主要财务指标 | 东方财富数据中心 `RPT_F10_FINANCE_*` |
| 公司公告 | 东方财富公告接口 |

都是不需要密钥的公开接口，不是官方授权的数据服务，可能随时变更或限流。
结果缓存在 `backend/database/cache.db`：日线和公告 30 分钟，财报 24 小时，公司列表 7 天。
数据源失败时如果有旧缓存，会显示旧数据并注明。

## 打分规则（backend/models/scoring.py）

满分 100：趋势 20、MACD 10、RSI 10、资产负债率 20、年报 ROE 25、成长 15。
每一项都返回得分和理由。缺数据或不适用的项不计分（例如银行的负债率），总分按已计分项折算。
阈值都写在代码里，可以自己改。分数不是买卖信号。

## 基线预测（backend/models/prediction.py）

- 规则：用过去 k 日涨跌幅的正负，猜未来 5 个交易日的方向（顺势或反转）。
- k 和方向在前 70% 的样本上挑选，在后 30% 的样本上检验，样本互不重叠。
- 页面同时显示：样本外命中率、95% 置信区间、以及“永远猜一个方向”的对照命中率。
- 这类规则通常和抛硬币差不多。它的用处是演示**怎样检验一个预测**，不是用来交易。

## 测试

```bash
pytest               # 单元测试，不联网（指标、打分、预测、资产负债表验算等）
pytest -m network    # 联网测试，访问真实数据源
```

## 已知限制

- 价格是最近一个交易日的日线收盘价（前复权），**不是实时行情**。
- 选股和首页只覆盖固定的 30 只大市值股票（列表在 `market_service.py` 的 `STOCK_POOL`），不是全市场。股票池是人工挑的，不代表推荐。
- 搜索支持名称和代码，不支持拼音。
- 第一次打开首页或选股需要取几十只股票的数据，可能要十几秒到半分钟；之后有缓存。
- 公开接口偶尔会超时或限流。单次请求超时为 10 秒并重试一次，失败会显示中文原因。
- 基本面目前只有资产负债表和几项主要指标，没有完整的利润表、现金流量表和估值（DCF）。
- “新闻”目前只有交易所公告标题，没有媒体新闻和情绪分析。
- 回测没有计入交易成本、涨跌停和停牌；样本量小（约 57 个测试样本），结论不稳定。
- 走势图是简单折线，不是蜡烛图。
- 没有登录和权限控制，请不要直接暴露在公网上长期运行。
