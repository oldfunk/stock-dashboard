"""CNInfo 公司概况 -> CSRC 行业兜底（2026-12-06 S3）。

只用于 `stock_snapshot.sector` 为空时的**独立字段** `sector_csrc`，不覆盖
S8/SW 原口径。实测 920 号段 12/12 个空值样本有“所属行业”；停牌 920305 为空。
"""
from __future__ import annotations

import logging

logger = logging.getLogger(__name__)


def fetch_cninfo_sector(code: str, ak_module=None) -> dict | None:
    """返回 {code, sector_csrc, source, level}；失败/空返回 None。"""
    try:
        import akshare as ak
        ak = ak_module or ak
        df = ak.stock_profile_cninfo(symbol=code)
    except Exception as e:  # noqa: BLE001 - 单只失败不拖垮批量
        logger.warning(f"[CNInfo行业] {code} 拉取失败: {e}")
        return None
    if df is None or len(df) == 0:
        return None
    try:
        raw = df.iloc[0].get("所属行业")
    except Exception:
        return None
    if raw is None:
        return None
    sector = str(raw).strip()
    if not sector or sector.lower() in ("nan", "none", "null"):
        return None
    return {"code": code, "sector_csrc": sector,
            "source": "cninfo_csrc", "level": "csrc大类"}
