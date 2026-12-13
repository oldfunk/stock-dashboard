"""价值信号成绩单（只读）：母项目 BUY/HOLD/AVOID 的前向 20/60/120 日表现。

用途：价值策略持有期长，不能靠“周交易”快速证明；用母项目已有
`analysis_outcome` 做周度信号 cohort，几周就能看信号有没有信息量。
不写账本、不生成订单。
"""
from __future__ import annotations

from typing import Any, Optional


def _num(v: Any) -> Optional[float]:
    if v is None or v == "":
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if f == f and abs(f) != float("inf") else None


def _mean(xs: list[Optional[float]]) -> Optional[float]:
    vals = [x for x in xs if x is not None]
    return round(sum(vals) / len(vals), 4) if vals else None


def _agg(rows: list[dict], key: str, *, normalizer=None) -> dict:
    groups: dict[str, list[dict]] = {}
    for r in rows:
        k = normalizer(r) if normalizer else str(r.get(key) or "unknown").strip()
        groups.setdefault(k or "unknown", []).append(r)
    out = {}
    for k, rs in sorted(groups.items()):
        ex20 = [_num(r.get("excess_20")) for r in rs]
        ex60 = [_num(r.get("excess_60")) for r in rs]
        ex120 = [_num(r.get("excess_120")) for r in rs]
        have20 = [x for x in ex20 if x is not None]
        have60 = [x for x in ex60 if x is not None]
        have120 = [x for x in ex120 if x is not None]
        out[k] = {
            "n": len(rs),
            "excess_20_mean": _mean(ex20),
            "excess_60_mean": _mean(ex60),
            "excess_120_mean": _mean(ex120),
            "win_rate_20": (round(sum(1 for x in have20 if x > 0) / len(have20), 4)
                            if have20 else None),
            "n_with_20": len(have20),
            "n_with_60": len(have60),
            "n_with_120": len(have120),
            "sufficient_20": len(have20) >= 30,
            "sufficient_60": len(have60) >= 30,
            "sufficient_120": len(have120) >= 30,
        }
    return out


def _verdict_kind(r: dict) -> str:
    v = str(r.get("verdict") or "")
    if v.startswith("通过"):
        return "通过"
    if v.startswith("不通过"):
        return "不通过"
    if v.startswith("灰色"):
        return "灰色"
    return "unknown"


def _mos_bucket(r: dict) -> str:
    x = _num(r.get("mos_at_entry"))
    if x is None:
        return "unknown"
    if x < 0:
        return "<0"
    if x < 10:
        return "0-10"
    if x < 20:
        return "10-20"
    if x < 30:
        return "20-30"
    return ">=30"


def build_value_scorecard(*, since: Optional[str] = None,
                          benchmark: str = "sh000300",
                          mother=None) -> dict:
    """母项目信号成绩单：按 signal/confidence/verdict 聚合前向超额。"""
    try:
        if mother is None:
            from paper_trading.integration import mother as mother
        block = mother.outcome_samples(benchmark=benchmark, since=since)
    except Exception as exc:                    # noqa: BLE001
        return {"available": False, "reason": f"{type(exc).__name__}: {exc}"}
    if not block.get("available"):
        return {"available": False, "reason": block.get("note") or "无成绩样本"}
    try:
        scr = mother.screening_detail()
    except Exception as exc:                    # noqa: BLE001
        scr = {"available": False, "reason": f"{type(exc).__name__}: {exc}"}
    rows = (block.get("data") or {}).get("rows") or []
    if not rows:
        return {"available": False, "reason": "成绩样本为空"}
    # 同一 stock/date/signal 只留一行：母库可能因多次 analysis_id 或
    # benchmark 行产生重复，直接聚合会把个别样本放大。
    best: dict[tuple, dict] = {}
    for r in rows:
        key = (r.get("stock_code"), r.get("analysis_date"),
               str(r.get("signal") or "").upper())
        best.setdefault(key, r)
    raw_n = len(rows)
    rows = list(best.values())
    by_signal = _agg(rows, "signal")
    warnings = []
    buy = by_signal.get("BUY") or {}
    if (buy.get("n_with_20") or 0) < 30:
        warnings.append("BUY 20日样本少于30，胜率/超额只能作观察，不能当结论")
    if not any((v.get("n_with_120") or 0) > 0 for v in by_signal.values()):
        warnings.append("120日样本为0：6–12个月价值周期目前无法验证")
    months = _agg(rows, "analysis_date",
                  normalizer=lambda r: str(r.get("analysis_date") or "")[:7])
    if len(months) >= 2:
        warnings.append("按月分组分散度大：短窗口收益受市场阶段影响，须看 cohort")
    latest = {}
    if scr.get("available"):
        srows = (scr.get("data") or {}).get("rows") or []
        signals = {}
        ai_failed = 0
        with_zone = 0
        for r in srows:
            raw = r.get("ai_trade_strategy")
            sig = ""
            if isinstance(raw, dict):
                sig = str(raw.get("signal") or "").upper()
            elif isinstance(raw, str) and raw.strip():
                try:
                    import json
                    sig = str((json.loads(raw) or {}).get("signal") or "").upper()
                except ValueError:
                    sig = ""
            signals[sig or "EMPTY"] = signals.get(sig or "EMPTY", 0) + 1
            if r.get("ai_failed"):
                ai_failed += 1
            if isinstance(raw, str) and raw.strip():
                try:
                    import json
                    with_zone += 1 if (json.loads(raw) or {}).get("buy_zone") else 0
                except ValueError:
                    pass
            elif isinstance(raw, dict) and raw.get("buy_zone"):
                with_zone += 1
        latest = {"n": len(srows), "signals": signals,
                  "ai_failed": ai_failed, "with_buy_zone": with_zone,
                  "asof": scr.get("asof")}
    return {
        "available": True,
        "asof": block.get("asof"),
        "since": since,
        "benchmark": benchmark,
        "source": block.get("source"),
        "n": len(rows),
        "raw_n": raw_n,
        "duplicates_removed": raw_n - len(rows),
        "unit": "percent_points",
        "by_signal": by_signal,
        "by_confidence": _agg(rows, "confidence"),
        "by_verdict": _agg(rows, "verdict", normalizer=_verdict_kind),
        "by_mos": _agg(rows, "mos_at_entry", normalizer=_mos_bucket),
        "by_month": months,
        "latest_signal_shape": latest,
        "warnings": warnings,
        "basis": ("母库 analysis_outcome 的 ret/excess 20/60/120（单位：百分点）；"
                  "同一 stock/date/signal 去重；excess 为相对 benchmark 的超额；"
                  "n_with_* 是有效样本数，<30 标 insufficient，不填 0"),
        "note": "只读信号 cohort；不写账本、不生成订单",
    }
