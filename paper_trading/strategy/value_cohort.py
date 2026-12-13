"""价值信号 cohort（只读）：自算 20/60/90/120 日前向收益 + 同日横截面。

为什么需要它：母库 `analysis_outcome` 只有 20/60/120，且 120 尚未积累；
只比沪深300会把“筛选池/风格 beta”误当成选股 alpha。本模块从母库日线
自算前向收益，并在同一分析日内比较 BUY/全池/AVOID，剔除市场 beta。
"""
from __future__ import annotations

from datetime import date, timedelta
from statistics import mean
from typing import Any, Iterable, Optional


def _num(v: Any) -> Optional[float]:
    if v is None or v == "":
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if f == f else None


def _panel_map(block: dict) -> dict:
    out = {}
    for code, rows in (block.get("data") or {}).items():
        d = {}
        for r in rows or []:
            day = str(r.get("date") or "")[:10]
            if day:
                d[day] = {"open": _num(r.get("open")),
                          "close": _num(r.get("close"))}
        out[str(code)] = d
    return out


def _bench_map(block: dict) -> dict:
    return {str(r.get("date"))[:10]: _num(r.get("close"))
            for r in (block.get("data") or []) if r.get("date")}


def _dates(panel: dict) -> list[str]:
    return sorted({d for m in panel.values() for d in m})


def _next_day(days: list[str], day: str) -> Optional[int]:
    for i, d in enumerate(days):
        if d > day:
            return i
    return None


def _ret(panel: dict, code: str, day: str, horizon: int,
         days: list[str]) -> Optional[float]:
    m = panel.get(str(code)) or {}
    idx = _next_day(days, day)
    if idx is None:
        return None
    # 从分析日次日开盘进，持有 horizon 个交易日后收盘出
    entry_day = days[idx]
    exit_idx = idx + horizon
    if exit_idx >= len(days):
        return None
    e = m.get(entry_day) or {}
    x = m.get(days[exit_idx]) or {}
    op = _num(e.get("open"))
    cp = _num(x.get("close"))
    if op is None or cp is None or op <= 0:
        return None
    return cp / op - 1.0


def _bench_ret(bench: dict, bench_days: list[str], day: str,
               horizon: int) -> Optional[float]:
    idx = _next_day(bench_days, day)
    if idx is None or idx + horizon >= len(bench_days):
        return None
    a = bench.get(bench_days[idx])
    b = bench.get(bench_days[idx + horizon])
    if a is None or b is None or a <= 0:
        return None
    return b / a - 1.0


def _agg(rs: list[dict], horizon: int) -> dict:
    vals = [x["_ex"][horizon] for x in rs if x.get("_ex", {}).get(horizon) is not None]
    return {"n": len(vals),
            "mean_pp": round(mean(vals) * 100, 2) if vals else None,
            "win": round(sum(1 for v in vals if v > 0) / len(vals), 3)
            if vals else None}


def classify_value_cohort(out: dict, *,
                          min_n: int = 6,
                          target_pp: float = 2.0,
                          target_win: float = 0.55) -> dict:
    """预注册的快速门禁：用同日横截面 spread 决定“能不能加暴露”。

    这不是“策略有效”的最终证明，而是**避免等 120 天**的早期刹车：
    - 60/90 日同日 BUY−全池 在足够日期上 <=0 → reject（不再加仓）；
    - 60 日 >=target_pp 且胜率 >=target_win、90 日不为负 → candidate；
    - 其他 → watch/insufficient。
    """
    if not out or not out.get("available"):
        return {"decision": "insufficient",
                "reasons": ["cohort 不可用"],
                "thresholds": {"min_n": min_n, "target_pp": target_pp,
                               "target_win": target_win}}
    cs = out.get("cross_section") or {}

    def _m(h: str) -> dict:
        return ((cs.get(str(h)) or {}).get("buy_minus_all") or {})

    m60, m90 = _m(60), _m(90)
    n60, n90 = int(m60.get("n_dates") or 0), int(m90.get("n_dates") or 0)
    s60, s90 = m60.get("mean_pp"), m90.get("mean_pp")
    w60 = m60.get("win")
    reasons = []
    if n60 < min_n and n90 < min_n:
        reasons.append(f"横截面有效日期不足（60d={n60}, 90d={n90} < {min_n}）")
        decision = "insufficient"
    elif n60 >= min_n and s60 is not None and s60 <= 0:
        decision = "reject"
        reasons.append(f"60日 BUY−全池 {s60}pp <= 0（{n60} 个日期）")
    elif (n60 >= min_n and s60 is not None and s60 >= target_pp
          and w60 is not None and w60 >= target_win):
        decision = "candidate"
        reasons.append(f"60日 BUY−全池 {s60}pp、胜率 {w60}（{n60} 个日期）")
        if s90 is not None and s90 < 0:
            decision = "watch"
            reasons.append(f"但 90日 {s90}pp 转负，需继续观察")
    elif n90 >= min_n and s90 is not None and s90 <= 0:
        decision = "reject"
        reasons.append(f"90日 BUY−全池 {s90}pp <= 0（{n90} 个日期）")
    else:
        decision = "watch"
        reasons.append(f"60日 BUY−全池 {s60}pp、胜率 {w60}；未达 candidate 门槛")
    return {"decision": decision, "reasons": reasons,
            "metrics": {"n60": n60, "mean60_pp": s60, "win60": w60,
                        "n90": n90, "mean90_pp": s90},
            "thresholds": {"min_n": min_n, "target_pp": target_pp,
                           "target_win": target_win},
            "asof": out.get("asof"),
            "note": "早期门禁，不是最终策略结论；reject 只表示暂不加暴露"}


def build_value_cohort(*, since: Optional[str] = None,
                       benchmark: str = "sh000300",
                       horizons: Iterable[int] = (20, 60, 90, 120),
                       mother=None) -> dict:
    horizons = tuple(sorted({int(h) for h in horizons if int(h) > 0}))
    try:
        if mother is None:
            from paper_trading.integration import mother as mother
        block = mother.outcome_samples(benchmark=benchmark, since=since)
    except Exception as exc:                    # noqa: BLE001
        return {"available": False, "reason": f"{type(exc).__name__}: {exc}"}
    if not block.get("available"):
        return {"available": False, "reason": block.get("note") or "无分析样本"}
    rows = (block.get("data") or {}).get("rows") or []
    best: dict[tuple, dict] = {}
    for r in rows:
        key = (str(r.get("stock_code") or "").zfill(6),
               str(r.get("analysis_date") or "")[:10],
               str(r.get("signal") or "").upper())
        best.setdefault(key, r)
    rows = list(best.values())
    if not rows:
        return {"available": False, "reason": "无去重样本"}
    codes = sorted({r["stock_code"] for r in rows})
    start = str(since or min(r["analysis_date"] for r in rows))[:10]
    end = (date.today() + timedelta(days=1)).isoformat()
    try:
        panel = _panel_map(mother.price_panel(codes, start, end))
        bblock = mother.benchmark_bars(benchmark, start, end)
        bench = _bench_map(bblock)
    except Exception as exc:                    # noqa: BLE001
        return {"available": False, "reason": f"价格面板：{exc}"}
    if not panel or not bench:
        return {"available": False, "reason": "价格面板为空"}
    days = _dates(panel)
    bench_days = sorted(bench)
    for r in rows:
        ex = {}
        for h in horizons:
            sr = _ret(panel, r["stock_code"], r["analysis_date"], h, days)
            br = _bench_ret(bench, bench_days, r["analysis_date"], h)
            ex[h] = (sr - br) if (sr is not None and br is not None) else None
        r["_ex"] = ex
    by_signal = {}
    for s in ("BUY", "HOLD", "AVOID"):
        rs = [r for r in rows if str(r.get("signal") or "").upper() == s]
        by_signal[s] = {str(h): _agg(rs, h) for h in horizons}
    # 同日横截面：BUY 与全池/AVOID 的 raw return 差（不扣基准）
    by_date: dict[str, list[dict]] = {}
    for r in rows:
        by_date.setdefault(str(r["analysis_date"])[:10], []).append(r)

    def _raw(r: dict, h: int) -> Optional[float]:
        return _ret(panel, r["stock_code"], r["analysis_date"], h, days)

    cross = {}
    for h in horizons:
        buy_all, buy_avoid, hold_all = [], [], []
        for day, rs in by_date.items():
            vals = [(str(x.get("signal") or "").upper(), _raw(x, h)) for x in rs]
            vals = [(s, v) for s, v in vals if v is not None]
            allv = [v for _, v in vals]
            buys = [v for s, v in vals if s == "BUY"]
            avoids = [v for s, v in vals if s == "AVOID"]
            holds = [v for s, v in vals if s == "HOLD"]
            if buys and len(allv) >= 2:
                buy_all.append(mean(buys) - mean(allv))
            if buys and avoids:
                buy_avoid.append(mean(buys) - mean(avoids))
            if holds and len(allv) >= 2:
                hold_all.append(mean(holds) - mean(allv))
        def _s(v):
            return {"n_dates": len(v),
                    "mean_pp": round(mean(v) * 100, 2) if v else None,
                    "win": round(sum(1 for x in v if x > 0) / len(v), 3)
                    if v else None}
        cross[str(h)] = {"buy_minus_all": _s(buy_all),
                         "buy_minus_avoid": _s(buy_avoid),
                         "hold_minus_all": _s(hold_all)}
    cov = {str(h): sum(1 for r in rows if r["_ex"].get(h) is not None)
           for h in horizons}
    warnings = []
    if cov.get("120", 0) == 0:
        warnings.append("120日样本为0：价值周期尚未走完，不能验证")
    if cov.get("20", 0) and cov.get("20", 0) < 100:
        warnings.append("20日有效样本<100，分组只能观察")
    cross_dates = [m.get("n_dates", 0) for v in cross.values()
                   for m in v.values()]
    if cross_dates and max(cross_dates) < 10:
        warnings.append("同日横截面有效日期<10，BUY/AVOID spread 不稳")
    return {
        "available": True,
        "asof": block.get("asof"),
        "since": start,
        "benchmark": benchmark,
        "horizons": list(horizons),
        "n": len(rows),
        "coverage": cov,
        "by_signal": by_signal,
        "cross_section": cross,
        "warnings": warnings,
        "unit": "percent_points",
        "basis": ("T+1 开盘进、N 个交易日后收盘出；by_signal 为相对基准超额；"
                  "cross_section 为同日 raw return 差（剔除市场/基准 beta）；"
                  "样本不足标 warning，不填 0"),
        "note": "只读 cohort；不写账本、不生成订单",
    }
