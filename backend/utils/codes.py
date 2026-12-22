"""A 股代码规范化。"""
from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class StockCode:
    code: str      # 600519
    exchange: str  # SH / SZ / BJ
    market: str    # 沪A / 深A / 北A

    @property
    def secucode(self) -> str:  # 600519.SH
        return f"{self.code}.{self.exchange}"

    @property
    def secid(self) -> str:  # 东方财富行情用：1.600519 / 0.000001
        return f"{'1' if self.exchange == 'SH' else '0'}.{self.code}"

    @property
    def tencent(self) -> str:  # 腾讯行情用：sh600519
        return f"{self.exchange.lower()}{self.code}"


def parse_code(raw: str) -> StockCode:
    """把 '600519'、'600519.SH'、'sh600519' 统一成 StockCode。非法输入抛 ValueError。"""
    text = (raw or "").strip().upper()
    m = re.search(r"(\d{6})", text)
    if not m:
        raise ValueError("股票代码应为 6 位数字，例如 600519")
    code = m.group(1)
    if code.startswith(("60", "68", "90")):
        return StockCode(code, "SH", "沪A")
    if code.startswith(("00", "30", "20")):
        return StockCode(code, "SZ", "深A")
    if code.startswith(("4", "8", "92")):
        return StockCode(code, "BJ", "北A")
    raise ValueError(f"无法识别代码 {code} 所属的交易所")
