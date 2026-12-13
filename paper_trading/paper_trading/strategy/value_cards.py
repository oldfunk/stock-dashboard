"""价值研究卡（只读）：给 :8081 母价值策略做证据，不直接下单。

数据全部来自母库只读接口；缺失/过期显式标注，不填 0、不猜。
PE/PB 分位是**当前筛选池横截面分位**（不是历史分位；母库暂无稳定的
历史估值序列时，不冒充“历史分位”）。
"""
from __future__ import annotations

import re
from typing import Any, Iterable, Optional

from paper_trading.agent.mother_strategy import parse_price_zone, refs_from_screening


def _num(v: Any) -> Optional[float]:
    if v is None or v == "":
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if f == f and abs(f) != float("inf") else None


def _pct_rank(value: Optional[float], pool: list[float]) -> Optional[float]:
    """升序分位（0=最低/最便宜，1=最高）；样本 <3 返回 None。"""
    if value is None or len(pool) < 3:
        return None
    s = sorted(x for x in pool if x is not None)
    if len(s) < 3:
        return None
    try:
        return round(sum(1 for x in s if x < value) / (len(s) - 1), 4)
    except ZeroDivisionError:
        return None


def _first_num(text: Any) -> Optional[float]:
    if text is None:
        return None
    m = re.search(r"(-?\d+(?:\.\d+)?)", str(text))
    return float(m.group(1)) if m else None


def _pct_num(text: Any) -> Optional[float]:
    """'-45.8%' -> -0.458；纯数字按已是小数处理。"""
    if text is None:
        return None
    s = str(text).strip()
    m = re.search(r"(-?\d+(?:\.\d+)?)\s*%", s)
    if m:
        return round(float(m.group(1)) / 100.0, 4)
    return _num(s)


def _tier_position(price: Optional[float], tiers: dict) -> Optional[str]:
    if price is None or not isinstance(tiers, dict):
        return None
    order = ("conservative", "moderate", "aggressive")
    for i, key in enumerate(order):
        t = tiers.get(key)
        if not isinstance(t, dict):
            continue
        z = parse_price_zone(t.get("range"))
        if not z:
            continue
        lo, hi = z
        if (lo is None or price >= lo) and (hi is None or price <= hi):
            return key
    # 不在任何档：用最激进档的上沿判断“高于/低于”
    for key in reversed(order):
        t = tiers.get(key) or {}
        z = parse_price_zone(t.get("range")) if isinstance(t, dict) else None
        if z:
            hi = z[1]
            if hi is not None and price > hi:
                return "above_aggressive"
    return "below_all"


def _div_latest(block: Optional[dict]) -> dict:
    data = (block or {}).get("data") or []
    if not isinstance(data, list) or not data:
        return {"available": False}
    row = data[0]
    return {"available": True,
            "asof": row.get("report_date"),
            "cash_per_share": _num(row.get("cash_per_share")),
            "reported_yield": _num(row.get("reported_yield")),
            "source": (block or {}).get("source"),
            "stale": bool((block or {}).get("stale"))}


def build_value_cards(codes: Iterable[str], *, mother=None) -> dict:
    """构建价值研究卡；不写账本、不改配置。"""
    codes = sorted({str(c).strip().zfill(6) for c in (codes or []) if str(c).strip()})
    if not codes:
        return {"available": False, "reason": "无代码", "items": []}
    try:
        if mother is None:
            from paper_trading.integration import mother as mother
        scr = mother.screening_detail()
        if not scr.get("available"):
            return {"available": False, "reason": scr.get("note") or "母库筛选不可用",
                    "items": []}
        snap = mother.value_snapshot(codes)
        fin = mother.financial_summary(codes)
        div = mother.dividend(codes)
        reports = (mother.analysis_reports(codes)
                   if hasattr(mother, "analysis_reports")
                   else {"available": False, "data": {}})
    except Exception as exc:                    # noqa: BLE001
        return {"available": False, "reason": f"{type(exc).__name__}: {exc}",
                "items": []}
    rows = (scr.get("data") or {}).get("rows") or scr.get("rows") or []
    by_code = {str(r.get("code") or "").zfill(6): r for r in rows}
    refs = refs_from_screening(scr)
    snap_data = snap.get("data") or {}
    pe_pool = [_num(r.get("pe")) for r in rows]
    pb_pool = [_num(r.get("pb")) for r in rows]
    pe_pool = [x for x in pe_pool if x is not None]
    pb_pool = [x for x in pb_pool if x is not None]
    items = []
    counts = {"n": len(codes), "buy": 0, "hold": 0, "avoid": 0,
              "empty": 0, "ai_failed": 0, "zone_missing": 0,
              "zone_far": 0, "quality_ok": 0, "analysis_available": 0,
              "negative_mos": 0}
    for code in codes:
        row = by_code.get(code) or {}
        ref = refs.get(code) or {}
        sv = snap_data.get(code) or {}
        fb = fin.get(code) or {}
        fd = fb.get("data") or {}
        dv = _div_latest(div.get(code))
        price = _num(sv.get("current_price"))
        if price is None:
            price = _num(ref.get("current_price"))
        pe = _num(row.get("pe")) or _num(sv.get("pe"))
        pb = _num(row.get("pb")) or _num(sv.get("pb"))
        roe = _num(row.get("roe")) or _num(fd.get("roe_5y_avg"))
        div_yield = _num(row.get("dividend_yield"))
        if div_yield is None:
            div_yield = dv.get("reported_yield")
        signal = str(ref.get("signal") or "").upper()
        zone = parse_price_zone(ref.get("buy_zone"))
        target = _first_num(ref.get("target_price"))
        zone_low, zone_high = zone if zone else (None, None)
        zone_pos = None
        if price and zone:
            if zone_low is not None and price < zone_low:
                zone_pos = "below"
            elif zone_high is not None and price > zone_high:
                zone_pos = "above"
            else:
                zone_pos = "in"
        target_discount = None
        if target and price and target > 0:
            target_discount = round((target - price) / target, 4)
        zone_gap = None
        if zone_high and price:
            zone_gap = round(price / zone_high - 1, 4)
        rr = (reports.get("data") or {}).get(code) or {}
        iv = rr.get("intrinsic_value") or {}
        mos = _pct_num(iv.get("margin_of_safety"))
        tiers = rr.get("price_tiers") or {}
        tier_pos = _tier_position(price, tiers)
        analysis_flags = []
        if mos is not None and mos < 0:
            analysis_flags.append("negative_margin_of_safety")
        if rr.get("moat_avg") is not None and rr.get("moat_avg") < 2.5:
            analysis_flags.append("moat_weak")
        if str(rr.get("info_grade") or "").upper() == "C":
            analysis_flags.append("info_grade_C")
        if rr.get("veto_flags"):
            analysis_flags.append("veto_triggered")
        if rr.get("mirror_test_passed") is False:
            analysis_flags.append("mirror_failed")
        quality_flags = []
        if _num(fd.get("roe_5y_avg")) is not None and _num(fd.get("roe_5y_avg")) < 8:
            quality_flags.append("ROE5y<8")
        if _num(fd.get("debt_ratio_latest")) is not None and _num(fd.get("debt_ratio_latest")) > 70:
            quality_flags.append("负债率>70")
        if _num(fd.get("ocf_latest")) is not None and _num(fd.get("ocf_latest")) <= 0:
            quality_flags.append("OCF<=0")
        if not fb.get("available"):
            quality_flags.append("财务不可用")
        flags = []
        if not signal:
            flags.append("signal_missing")
        if row.get("ai_failed"):
            flags.append("ai_failed")
        if not zone:
            flags.append("buy_zone_missing")
        elif zone_gap is not None and zone_gap > 0.5:
            flags.append("price_above_zone_50pct")
        if target_discount is not None and target_discount < 0:
            flags.append("negative_margin_of_safety")
        if quality_flags:
            flags.append("quality_below_bar")
        flags.extend(analysis_flags)
        if dv.get("stale") or fb.get("stale"):
            flags.append("stale")
        if signal == "BUY":
            counts["buy"] += 1
        elif signal == "HOLD":
            counts["hold"] += 1
        elif signal == "AVOID":
            counts["avoid"] += 1
        else:
            counts["empty"] += 1
        if row.get("ai_failed"):
            counts["ai_failed"] += 1
        if not zone:
            counts["zone_missing"] += 1
        elif zone_gap is not None and zone_gap > 0.5:
            counts["zone_far"] += 1
        if not quality_flags:
            counts["quality_ok"] += 1
        if rr.get("available"):
            counts["analysis_available"] += 1
        if mos is not None and mos < 0:
            counts["negative_mos"] += 1
        items.append({
            "symbol": code,
            "name": row.get("name"),
            "sector": sv.get("sector"),
            "score": _num(row.get("score")),
            "price": price,
            "pe": pe, "pb": pb, "roe_5y_avg": roe,
            "dividend_yield": div_yield,
            "pe_pct_pool": _pct_rank(pe, pe_pool),
            "pb_pct_pool": _pct_rank(pb, pb_pool),
            "signal": signal or None,
            "buy_zone": ref.get("buy_zone") or None,
            "zone_position": zone_pos,
            "zone_gap_pct": zone_gap,
            "target_price": target,
            "target_discount_pct": target_discount,
            "stop_loss": ref.get("stop_loss") or None,
            "analysis_available": bool(rr.get("available")),
            "analysis": {
                "verdict": rr.get("verdict"),
                "investment_strategy": rr.get("investment_strategy"),
                "margin_of_safety": mos,
                "price_tiers": tiers,
                "price_tier_position": tier_pos,
                "moat_avg": rr.get("moat_avg"),
                "moat_scores": rr.get("moat_scores"),
                "management": rr.get("management"),
                "info_grade": rr.get("info_grade"),
                "info_basis": rr.get("info_basis"),
                "veto_flags": rr.get("veto_flags"),
                "mirror_test_passed": rr.get("mirror_test_passed"),
                "reverse_thinking": rr.get("reverse_thinking"),
                "asof": rr.get("asof"),
                "stale": bool(rr.get("stale")),
            },
            "quality_flags": quality_flags,
            "flags": flags,
            "dividend": dv,
            "financial_available": bool(fb.get("available")),
            "sources": {"screening": scr.get("source"),
                        "snapshot": snap.get("source"),
                        "financial": fb.get("source"),
                        "dividend": div.get(code, {}).get("source")},
        })
    return {
        "available": True,
        "asof": scr.get("asof"),
        "source": "mother:screening_result+stock_snapshot+financial_summary+dividend_annual",
        "items": items,
        "summary": counts,
        "basis": ("PE/PB 分位=当前筛选池横截面（0=最便宜，1=最贵），"
                  "不是历史分位；目标价折价 = (target-price)/target；"
                  "margin_of_safety/verdict/moat/price_tiers 取自母库 "
                  "ai_analysis；缺失显式 unavailable，不填 0"),
        "note": "只读研究卡；不写账本、不改配置、不自动下单",
    }
