"""数据源回退策略的唯一事实源（2026-12-05）。

为什么需要它：过去“北交所该走哪个源”散落在 `fetch_kline_data` 的 if、
`_fetch_kline_tx` 的能力边界、测试和运维探针里，四处各写一遍。一个样本
（920305）就能让整段北交所被误判，且改一处不会同步另一处。

现在把“市场 -> 有序源链”集中在这里：
- 代码按链回退；
- 测试按链断言；
- 运维探针按链检查能力；
- 新增市场/源只改这一张表，不再在各调用点补 if。

注意：链只表达**源的结构能力**（如腾讯不支持 BJ），不表达“这只票今天有没有
数据”。单只空壳仍由源适配器返回空/能力边界，不能升级成整个市场结论。
"""
from __future__ import annotations

from src.utils import market_of

#: 有序回退链；只放结构上可能出数的源。
#: qfq 与 raw 分开，是因为 qfq 需要“不复权+后复权”三列模型，源适配器不同。
KLINE_CHAINS: dict[str, dict[str, tuple[str, ...]]] = {
    "qfq": {
        "SH": ("em", "tx"),
        "SZ": ("em", "tx"),
        "BJ": ("em", "sina"),
    },
    "raw": {
        "SH": ("em", "tx"),
        "SZ": ("em", "tx"),
        "BJ": ("em", "sina"),
    },
}

#: 已确认的结构能力边界；探针/文档引用同一份，不再各写一句。
SOURCE_CAPABILITY_NOTES = {
    ("kline", "tx", "BJ"): "腾讯 fqkline 不支持北交所（实测 0 根）",
    ("kline", "sina", "BJ"): "新浪 920 号段可用；停牌票单只空壳",
    ("index", "sina", "sh000922"): "新浪 sh000922 只到 2019-01-30，标 stale",
}


def kline_chain(code: str, adjust: str = "qfq") -> tuple[str, ...]:
    """按代码市场与复权口径返回有序源链；未知市场按深市处理（保守）。"""
    mode = "qfq" if adjust == "qfq" else "raw"
    market = market_of(code)
    return KLINE_CHAINS[mode].get(market, KLINE_CHAINS[mode]["SZ"])
