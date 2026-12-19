#!/usr/bin/env python3
"""H-006 Phase 0：A 股小盘/非龙头潜力——现有 7 门漏斗只读诊断（2026-12-19）。

只读生产库或研究快照，不改策略/阈值/生产数据。输出：
1. 当前交易日初筛候选（stock_snapshot.snapshot_date=asof）的 7 门漏斗，
   按市值分档统计通过率、首个失败门归因；
2. 与当日 screening_result 实际通过名单做一致性校验（精确复现才可信）；
3. 历史筛选台账（screening_result）的市值/行业/评分-市值相关性；
4. H-006 下一阶段 PIT 数据就绪度（财务公告日、K 线、退市样本等）。

财务字段口径（fail-closed，不插值）：
- 5/10 年汇总用 financial_summary（由年报重建）；
- 当前毛利率/净利率/OCF/股在快照中未持久化，按快照当前 roe/营收增速/净利增速
  匹配 financial_history 中同一披露口径的报告期后取该期值；匹配失败回退最新
  已披露报告（notice_date<=asof），仍缺则保持 None（门规按生产逻辑跳过或失败）。

用法：
  python scripts/h006_funnel_diagnostics.py --db data/db/stock_dashboard.db
  python scripts/h006_funnel_diagnostics.py --db data/db/stock_dashboard.db --json
"""
from __future__ import annotations

import argparse
import json
import math
import sqlite3
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

try:
    ROOT = Path(__file__).resolve().parents[1]
except NameError:  # pragma: no cover - 仅从 stdin 运行时
    ROOT = Path.cwd()

DEFAULT_DB = ROOT / "data" / "db" / "stock_dashboard.db"
DEFAULT_CONFIG = ROOT / "config" / "config.yaml"

CAP_BUCKETS = (
    ("30-100", 30.0, 100.0),
    ("100-300", 100.0, 300.0),
    ("300-500", 300.0, 500.0),
    ("500-1000", 500.0, 1000.0),
    (">=1000", 1000.0, 1e18),
)
GATE_LABELS = {
    "ST": "ST/退市",
    "PE": "PE",
    "ROE_CURRENT": "当前ROE",
    "ROE_LONG": "长期ROE",
    "OCF_PROXY": "OCF/股",
    "OCF_POS_YEARS": "OCF为正年份",
    "OCF_NI": "OCF/NI",
    "NET_MARGIN": "5/10年净利率",
    "GROSS_MARGIN": "5年毛利率",
    "REV_GROWTH": "营收增长",
    "PROFIT_GROWTH": "净利增长",
    "DEBT": "负债率",
    "INTCOV": "利息覆盖",
    "FCF": "5年FCF",
    "DILUTION": "股本稀释",
    "MARKET_CAP": "市值",
    "PB": "PB",
}
_EMBED_KEYS = (
    "roe_5y_avg", "roe_5y_count", "gross_margin_5y_avg",
    "net_margin_5y_avg", "ocf_5y_trend", "ocf_latest",
    "ocf_positive_years", "debt_ratio_latest", "data_years",
    "roe_10y_avg", "net_margin_10y_avg", "fcf_10y_sum",
    "fcf_positive_years_10", "roe_volatility", "roe_improvement",
    "intcov_10y_avg", "share_dilution_10y", "roic_10y_avg",
    "ocf_5y_sum", "net_profit_5y_sum", "fcf_5y_sum", "net_profit",
)


def load_config(path: str | Path | None = None) -> dict:
    import yaml

    p = Path(path) if path else DEFAULT_CONFIG
    with p.open(encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def _data_years_span(data_years) -> int | None:
    try:
        a, b = str(data_years).split("-")
        return int(b) - int(a)
    except (ValueError, AttributeError):
        return None


def _cap_bucket(value):
    if value is None:
        return "unknown"
    v = float(value)
    if v < 30:
        return "<30"
    for name, lo, hi in CAP_BUCKETS:
        if lo <= v < hi:
            return name
    return "unknown"


def _exempt_b(row: dict) -> bool:
    gm = row.get("gross_margin") or 0
    rev_g = row.get("revenue_growth") or 0
    prof_g = row.get("profit_growth") or 0
    return gm >= 30 and rev_g >= 20 and prof_g > 0


def prefilter_reason(stock: dict, cfg: dict) -> str | None:
    """复刻 collector.pre_filter_stocks 的初筛，返回跳过原因或 None。"""
    screen = cfg.get("screener", {}) if isinstance(cfg, dict) else {}
    conditions = screen.get("conditions", {}) or {}
    min_pe = conditions.get("min_pe", 1)
    max_pe = conditions.get("max_pe", 20)
    max_pb = conditions.get("max_pb", 3.5)
    min_mc = conditions.get("min_market_cap", 30)
    max_mc = conditions.get("max_market_cap", 50000)
    exclude_keys = [
        k.strip() for k in conditions.get("exclude_keywords", "ST,退").split(",")
        if k.strip()
    ]
    min_price = conditions.get("min_price", 0.5)

    name = (stock.get("name") or "").upper()
    if any(k.upper() in name for k in exclude_keys):
        return "ST/退市"
    pe = stock.get("pe")
    pe_ttm = stock.get("pe_ttm")
    pb = stock.get("pb")
    mc = stock.get("market_cap")
    price = stock.get("current_price")
    if pe is None and pe_ttm is None:
        return "无PE"
    pe_val = pe if pe is not None else pe_ttm
    if mc is None or mc < min_mc or mc > max_mc:
        return "市值"
    if pb is None or pb > max_pb:
        return "PB"
    if pe_val < min_pe or pe_val > max_pe:
        return "PE"
    if price is not None and price < min_price:
        return "低价"
    return None


def evaluate_gates(stock: dict, cfg: dict) -> tuple[bool, str | None]:
    """按生产 _check_7_gates 顺序评估；返回 (是否通过, 首个失败门标签)。

    仅用于诊断归因；不修改生产代码。通过/拒绝结论与 value_screener 兼容。
    """
    screen = cfg.get("screener", {}).get("conditions", {}) if isinstance(cfg, dict) else {}
    if screen.get("exclude_st", True) and stock.get("is_st"):
        return False, "ST"

    pe = stock.get("pe")
    if pe is None:
        return False, "PE"
    max_pe = screen.get("max_pe", 20)
    min_pe = screen.get("min_pe", 3)
    if pe < min_pe or pe > max_pe:
        return False, "PE"

    min_roe = screen.get("min_roe", 5)
    roe = stock.get("roe")
    if roe is not None and roe < min_roe:
        return False, "ROE_CURRENT"

    roe_10y = stock.get("roe_10y_avg")
    roe_5y = stock.get("roe_5y_avg")
    roe_to_check = roe_10y if roe_10y is not None else roe_5y
    if roe_to_check is not None and roe_to_check < 8:
        rev_g = stock.get("revenue_growth") or 0
        ocf_l = stock.get("ocf_latest")
        ocf_tr = stock.get("ocf_5y_trend", 0) or 0
        span = _data_years_span(stock.get("data_years"))
        data_span = span if span is not None else 5
        effective_span = min(data_span, 10)
        ocf_to_check = (ocf_l if ocf_l is not None
                        else stock.get("ocf_per_share"))
        exempt = (rev_g >= 20 and ocf_to_check is not None
                  and ocf_to_check > 0 and ocf_tr >= 0
                  and effective_span < 10)
        if not exempt:
            return False, "ROE_LONG"

    ocf_ni_ratio = None
    ocf_5y_sum = stock.get("ocf_5y_sum")
    net_profit_5y_sum = stock.get("net_profit_5y_sum")
    if (ocf_5y_sum is not None and net_profit_5y_sum is not None
            and ocf_5y_sum > 0 and net_profit_5y_sum > 0):
        ocf_ni_ratio = ocf_5y_sum / net_profit_5y_sum

    ocf = stock.get("ocf_per_share")
    if ocf is not None:
        if ocf <= 0:
            if not _exempt_b(stock):
                return False, "OCF_PROXY"
        else:
            ocf_pos_years = stock.get("ocf_positive_years")
            if (ocf_pos_years is not None and ocf_pos_years < 3
                    and stock.get("roe_5y_count", 0) >= 4):
                return False, "OCF_POS_YEARS"
    if ocf_ni_ratio is not None and ocf_ni_ratio < 0.7:
        if not _exempt_b(stock):
            return False, "OCF_NI"

    min_nm = screen.get("min_net_margin", 5)
    nm_10y = stock.get("net_margin_10y_avg")
    nm_5y = stock.get("net_margin_5y_avg")
    nm_to_check = nm_10y if nm_10y is not None else nm_5y
    if nm_to_check is not None and nm_to_check < min_nm:
        gm_current = stock.get("gross_margin")
        rev_g = stock.get("revenue_growth") or 0
        prof_g = stock.get("profit_growth") or 0
        exempt = (gm_current and gm_current >= 30 and rev_g > 0 and prof_g > 0)
        if not exempt:
            return False, "NET_MARGIN"

    min_gm = screen.get("min_gross_margin", 15)
    gm_5y = stock.get("gross_margin_5y_avg")
    gm_current = stock.get("gross_margin")
    gm_to_check = gm_5y if gm_5y is not None else gm_current
    if gm_to_check is not None and gm_to_check < min_gm:
        roe_now = stock.get("roe") or 0
        ocf_py = stock.get("ocf_positive_years")
        nm_5y_d = stock.get("net_margin_5y_avg")
        exempt = (roe_now >= 20 and ocf is not None and ocf > 0
                  and ocf_py is not None and ocf_py >= 3
                  and nm_5y_d is not None and nm_5y_d > 0)
        if not exempt:
            return False, "GROSS_MARGIN"

    min_rev = screen.get("min_revenue_growth", 0)
    rev_growth = stock.get("revenue_growth")
    if rev_growth is not None and rev_growth < min_rev:
        return False, "REV_GROWTH"
    min_prof = screen.get("min_profit_growth", 0)
    prof_growth = stock.get("profit_growth")
    if prof_growth is not None and prof_growth < min_prof:
        return False, "PROFIT_GROWTH"

    max_debt = screen.get("max_debt_ratio", 65)
    debt = stock.get("debt_ratio")
    if debt is not None and debt > max_debt:
        return False, "DEBT"

    intcov = stock.get("intcov_5y_avg")
    if intcov is not None and intcov < 2:
        return False, "INTCOV"

    fcf_5y = stock.get("fcf_5y_sum")
    if fcf_5y is not None and fcf_5y <= 0 and abs(fcf_5y) > 100_000_000:
        return False, "FCF"

    dilution = stock.get("share_dilution_5y")
    if dilution is not None and dilution > 20:
        return False, "DILUTION"

    min_mc = screen.get("min_market_cap", 30)
    max_mc = screen.get("max_market_cap", 50000)
    mc = stock.get("market_cap")
    if mc is not None and (mc < min_mc or mc > max_mc):
        return False, "MARKET_CAP"

    max_pb = screen.get("max_pb", 3.5)
    pb = stock.get("pb")
    if pb is not None and pb > max_pb:
        return False, "PB"
    return True, None


def _match_report(snapshot_row: dict, reports: list[dict]) -> dict:
    """按快照当前 roe/营收增速/净利增速匹配同口径报告期，失败取最新。"""
    sr = snapshot_row.get("roe")
    sg = snapshot_row.get("revenue_growth")
    sp = snapshot_row.get("profit_growth")

    def _eq(a, b) -> bool:
        if a is None or b is None:
            return False
        try:
            return abs(float(a) - float(b)) <= 0.06
        except (TypeError, ValueError):
            return False

    for r in reports:
        if (_eq(r.get("roe"), sr) and _eq(r.get("revenue_growth"), sg)
                and _eq(r.get("profit_growth"), sp)):
            return r
    return reports[0] if reports else {}


def _pearson(xs: list[float], ys: list[float]) -> float | None:
    if len(xs) < 3:
        return None
    mx, my = statistics.mean(xs), statistics.mean(ys)
    cov = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    vx = math.sqrt(sum((x - mx) ** 2 for x in xs))
    vy = math.sqrt(sum((y - my) ** 2 for y in ys))
    return round(cov / (vx * vy), 4) if vx and vy else None


def _latest_snapshot_date(conn: sqlite3.Connection) -> str | None:
    row = conn.execute(
        "SELECT MAX(snapshot_date) FROM stock_snapshot").fetchone()
    return row[0] if row else None


def _load_fresh_rows(conn: sqlite3.Connection, asof: str) -> list[dict]:
    snap = [dict(r) for r in conn.execute(
        "SELECT * FROM stock_snapshot WHERE snapshot_date = ?", (asof,))]
    summary = {}
    if _table_exists(conn, "financial_summary"):
        summary = {r["stock_code"]: dict(r)
                   for r in conn.execute("SELECT * FROM financial_summary")}
    reports_by_code = defaultdict(list)
    if _table_exists(conn, "financial_history"):
        for r in conn.execute(
                "SELECT * FROM financial_history "
                "WHERE (notice_date IS NULL OR notice_date <= ?) "
                "AND report_date <= ? "
                "ORDER BY stock_code, report_date DESC", (asof, asof)):
            reports_by_code[r["stock_code"]].append(dict(r))

    rows = []
    for s in snap:
        r = dict(s)
        f = summary.get(s["code"], {})
        for k in _EMBED_KEYS:
            if f.get(k) is not None:
                r[k] = f.get(k)
        reports = reports_by_code.get(s["code"], [])
        h = _match_report(s, reports)
        for k in ("gross_margin", "net_margin", "ocf_per_share"):
            if r.get(k) is None and h.get(k) is not None:
                r[k] = h.get(k)
        for k in ("roe", "revenue_growth", "profit_growth", "debt_ratio"):
            if r.get(k) is None and h.get(k) is not None:
                r[k] = h.get(k)
        r["_matched_report_date"] = h.get("report_date")
        latest = reports[0] if reports else {}
        r["_latest_report_date"] = latest.get("report_date")
        r["_latest_values"] = latest
        rows.append(r)
    return rows


def _table_exists(conn: sqlite3.Connection, name: str) -> bool:
    return conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
        (name,)).fetchone() is not None


def _ledger_stats(conn: sqlite3.Connection) -> dict:
    if not _table_exists(conn, "screening_result"):
        return {"available": False}
    has_snap = _table_exists(conn, "stock_snapshot")
    sector_expr = "k.sector" if has_snap else "NULL"
    join = ("LEFT JOIN stock_snapshot k ON k.code = s.code"
            if has_snap else "")
    rows = [dict(r) for r in conn.execute(
        f"SELECT s.run_id, s.run_date, s.code, s.name, s.score, s.market_cap, "
        f"COALESCE(s.selected_for_ai, 1) AS selected_for_ai, "
        f"{sector_expr} AS sector "
        f"FROM screening_result s {join} "
        f"ORDER BY s.run_date, s.code")]
    if not rows:
        return {"available": True, "rows": 0}
    cap_rows = Counter(_cap_bucket(r["market_cap"]) for r in rows)
    cap_codes = defaultdict(set)
    for r in rows:
        cap_codes[_cap_bucket(r["market_cap"])].add(r["code"])
    scores = [float(r["score"]) for r in rows if r.get("score") is not None]
    caps = [float(r["market_cap"]) for r in rows
            if r.get("score") is not None and r.get("market_cap") is not None]
    pairs = [(float(r["score"]), float(r["market_cap"])) for r in rows
             if r.get("score") is not None and r.get("market_cap") is not None]
    corr = _pearson([p[0] for p in pairs], [p[1] for p in pairs]) if pairs else None
    sector_counts = Counter(r.get("sector") or "未知" for r in rows)
    return {
        "available": True,
        "rows": len(rows),
        "runs": len({r["run_id"] for r in rows}),
        "dates": len({r["run_date"] for r in rows}),
        "stocks": len({r["code"] for r in rows}),
        "start": min(r["run_date"] for r in rows),
        "end": max(r["run_date"] for r in rows),
        "selected_rows": sum(1 for r in rows if r["selected_for_ai"]),
        "score_cap_pearson": corr,
        "cap_bucket_rows": dict(sorted(cap_rows.items())),
        "cap_bucket_stocks": {k: len(v) for k, v in sorted(cap_codes.items())},
        "sector_top10": sector_counts.most_common(10),
        "top5_sector_share_pct": round(
            100 * sum(n for _, n in sector_counts.most_common(5)) / len(rows), 2),
        "score_median": round(statistics.median(scores), 2) if scores else None,
        "cap_median": round(statistics.median(caps), 2) if caps else None,
    }


def _readiness(conn: sqlite3.Connection, asof: str, fresh_count: int) -> dict:
    out = {"asof": asof}
    if _table_exists(conn, "stock_snapshot"):
        total = conn.execute("SELECT COUNT(*) FROM stock_snapshot").fetchone()[0]
        min_d, max_d = conn.execute(
            "SELECT MIN(snapshot_date), MAX(snapshot_date) FROM stock_snapshot"
        ).fetchone()
        out["stock_snapshot"] = {
            "rows": total,
            "min_snapshot_date": min_d,
            "max_snapshot_date": max_d,
            "fresh_rows": fresh_count,
            "stale_rows": total - fresh_count,
            "fresh_pct": round(100 * fresh_count / total, 2) if total else None,
        }
    if _table_exists(conn, "financial_summary"):
        total = conn.execute("SELECT COUNT(*) FROM financial_summary").fetchone()[0]
        cov = {}
        for col in ("roe_5y_avg", "gross_margin_5y_avg", "ocf_5y_sum",
                    "fcf_5y_sum", "intcov_5y_avg", "share_dilution_5y"):
            try:
                cov[col] = conn.execute(
                    f"SELECT COUNT({col}) FROM financial_summary").fetchone()[0]
            except sqlite3.OperationalError:
                cov[col] = None
        out["financial_summary"] = {"rows": total, "coverage": cov}
    if _table_exists(conn, "financial_history"):
        info = conn.execute(
            "SELECT COUNT(*), COUNT(DISTINCT stock_code), MIN(report_date), "
            "MAX(report_date), "
            "SUM(CASE WHEN notice_date IS NOT NULL THEN 1 ELSE 0 END) "
            "FROM financial_history").fetchone()
        types = {r[0]: r[1] for r in conn.execute(
            "SELECT report_type, COUNT(*) FROM financial_history "
            "GROUP BY report_type")}
        annual_codes = conn.execute(
            "SELECT COUNT(DISTINCT stock_code) FROM financial_history "
            "WHERE report_type='A'").fetchone()[0]
        out["financial_history"] = {
            "rows": info[0],
            "codes": info[1],
            "min_report_date": info[2],
            "max_report_date": info[3],
            "notice_date_rows": info[4] or 0,
            "notice_date_pct": round(100 * (info[4] or 0) / info[0], 2)
            if info[0] else None,
            "report_types": types,
            "annual_codes": annual_codes,
        }
    if _table_exists(conn, "kline_daily"):
        info = conn.execute(
            "SELECT COUNT(*), COUNT(DISTINCT code), MIN(trade_date), "
            "MAX(trade_date) FROM kline_daily").fetchone()
        out["kline_daily"] = {
            "rows": info[0], "codes": info[1],
            "min_trade_date": info[2], "max_trade_date": info[3],
        }
    if _table_exists(conn, "daily_close"):
        info = conn.execute(
            "SELECT COUNT(*), COUNT(DISTINCT code), MIN(trade_date), "
            "MAX(trade_date) FROM daily_close").fetchone()
        out["daily_close"] = {
            "rows": info[0], "codes": info[1],
            "min_trade_date": info[2], "max_trade_date": info[3],
        }
    if _table_exists(conn, "instrument"):
        status = {r[0]: r[1] for r in conn.execute(
            "SELECT status, COUNT(*) FROM instrument GROUP BY status")}
        delisted = conn.execute(
            "SELECT COUNT(*) FROM instrument WHERE delist_date IS NOT NULL"
        ).fetchone()[0]
        out["instrument"] = {
            "rows": sum(status.values()),
            "status": status,
            "delisted_rows": delisted,
        }
    return out


def run_diagnostics(db_path: str | Path = DEFAULT_DB,
                    asof: str | None = None,
                    config: dict | None = None,
                    config_path: str | Path | None = None) -> dict:
    if config is None:
        config = load_config(config_path)
    db_path = Path(db_path)
    conn = sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        asof = asof or _latest_snapshot_date(conn)
        if not asof:
            raise ValueError("stock_snapshot 为空，无法确定 asof")
        fresh = _load_fresh_rows(conn, asof)
        eligible = []
        prefilter_skips = Counter()
        for row in fresh:
            reason = prefilter_reason(row, config)
            if reason:
                prefilter_skips[reason] += 1
            else:
                eligible.append(row)

        by_bucket = {}
        overall_fail = Counter()
        passers = []
        for name, _, _ in CAP_BUCKETS + (("<30", 0, 30),):
            by_bucket[name] = {
                "candidates": 0, "passed": 0, "first_failure": Counter(),
            }
        for row in eligible:
            b = _cap_bucket(row.get("market_cap"))
            if b not in by_bucket:
                by_bucket[b] = {
                    "candidates": 0, "passed": 0, "first_failure": Counter()}
            by_bucket[b]["candidates"] += 1
            ok, fail = evaluate_gates(row, config)
            if ok:
                by_bucket[b]["passed"] += 1
                passers.append({
                    "code": row["code"], "name": row.get("name"),
                    "market_cap": row.get("market_cap"),
                    "sector": row.get("sector"),
                })
            else:
                by_bucket[b]["first_failure"][fail] += 1
                overall_fail[fail] += 1
        bucket_out = {}
        for name, d in by_bucket.items():
            if d["candidates"] == 0 and d["passed"] == 0:
                continue
            cand = d["candidates"]
            bucket_out[name] = {
                "candidates": cand,
                "passed": d["passed"],
                "pass_rate_pct": round(100 * d["passed"] / cand, 2)
                if cand else None,
                "first_failure": dict(d["first_failure"].most_common()),
            }

        # 一致性校验：当日 screening_result 实际通过名单
        actual = set()
        if _table_exists(conn, "screening_result"):
            actual = {r[0] for r in conn.execute(
                "SELECT DISTINCT code FROM screening_result WHERE run_date=?",
                (asof,))}
        pred = {p["code"] for p in passers}
        validation = {
            "screening_result_rows": len(actual),
            "predicted_passers": len(pred),
            "matched": len(pred & actual),
            "extra": sorted(pred - actual),
            "missing": sorted(actual - pred),
            "exact": pred == actual,
        }

        sector_candidates = Counter(r.get("sector") or "未知" for r in eligible)
        sector_passers = Counter(p.get("sector") or "未知" for p in passers)
        sector_out = {
            "candidates_top10": sector_candidates.most_common(10),
            "passers_top10": sector_passers.most_common(10),
            "candidates_top5_share_pct": round(
                100 * sum(n for _, n in sector_candidates.most_common(5))
                / len(eligible), 2) if eligible else None,
            "passers_top5_share_pct": round(
                100 * sum(n for _, n in sector_passers.most_common(5))
                / len(passers), 2) if passers else None,
        }

        # 字段期间敏感性：快照当前字段匹配到的报告期 vs 最新已披露报告期。
        # 仅诊断，不代表生产结果/不改策略。若最新期有缺失字段保持原值（fail-closed）。
        matched_dates = Counter(
            r.get("_matched_report_date") or "none" for r in eligible)
        latest_dates = Counter(
            r.get("_latest_report_date") or "none" for r in eligible)
        sens_pass = set()
        sens_buckets = Counter()
        sens_fail = Counter()
        for r in eligible:
            q = dict(r)
            latest = r.get("_latest_values") or {}
            for k in ("roe", "gross_margin", "net_margin", "ocf_per_share",
                      "revenue_growth", "profit_growth", "debt_ratio"):
                if latest.get(k) is not None:
                    q[k] = latest.get(k)
            ok, fail = evaluate_gates(q, config)
            if ok:
                sens_pass.add(r["code"])
                sens_buckets[_cap_bucket(q.get("market_cap"))] += 1
            else:
                sens_fail[fail] += 1
        vintage_out = {
            "matched_report_dates_top": matched_dates.most_common(5),
            "latest_report_dates_top": latest_dates.most_common(5),
            "latest_field_sensitivity": {
                "passed": len(sens_pass),
                "overlap_with_production": len(sens_pass & pred),
                "new_passers": len(sens_pass - pred),
                "by_cap_bucket": dict(sorted(sens_buckets.items())),
                "first_failure": dict(sens_fail.most_common()),
                "note": "用最新已披露报告期当前字段替换的只读敏感性；"
                        "季度累计口径（Q1 vs Q3）不可直接比较，不是策略建议。",
            },
        }

        result = {
            "asof": asof,
            "fresh_snapshot_rows": len(fresh),
            "prefilter_passers": len(eligible),
            "prefilter_skips": dict(prefilter_skips.most_common()),
            "funnel": {
                "candidates": len(eligible),
                "passed": len(passers),
                "pass_rate_pct": round(100 * len(passers) / len(eligible), 2)
                if eligible else None,
                "by_cap_bucket": bucket_out,
                "first_failure": dict(overall_fail.most_common()),
                "passers": sorted(passers, key=lambda x: (
                    x.get("market_cap") or 1e18, x["code"])),
            },
            "validation": validation,
            "sector": sector_out,
            "vintage": vintage_out,
            "ledger": _ledger_stats(conn),
            "data_readiness": _readiness(conn, asof, len(fresh)),
            "notes": [
                "只读诊断，不改策略/阈值/生产数据。",
                "当前毛利率/净利率/OCF股按快照 roe/增速匹配到同口径报告期；"
                "匹配失败回退最新已披露报告；仍缺保持 None。",
                "stock_snapshot 仅 snapshot_date=asof 的当日初筛候选为新鲜；"
                "其余行可能是旧快照（用 stale_rows 标注）。",
                "历史 screening_result 仅覆盖 7 门通过者，不能代表全市场预筛漏斗。",
                "当前字段报告期敏感性是只读诊断；季度累计 ROE 口径不可直接比较，"
                "不构成阈值调整建议。",
            ],
        }
        return result
    finally:
        conn.close()


def format_report(rep: dict) -> str:
    lines = []
    asof = rep["asof"]
    lines.append(f"# H-006 Phase 0 漏斗诊断（{asof}）")
    lines.append("")
    lines.append("> 只读脚本 `scripts/h006_funnel_diagnostics.py`；"
                 "不改策略/阈值/生产数据。")
    lines.append("")
    v = rep["validation"]
    lines.append("## 1. 时点与校验")
    lines.append("")
    lines.append(
        f"- 当日新鲜快照 {rep['fresh_snapshot_rows']} 只；初筛通过 "
        f"{rep['prefilter_passers']} 只；7 门通过 "
        f"{rep['funnel']['passed']} 只（"
        f"{rep['funnel']['pass_rate_pct']}%）。")
    lines.append(
        f"- 与当日 `screening_result` 实际通过名单校验：pred "
        f"{v['predicted_passers']} / actual {v['screening_result_rows']}，"
        f"matched {v['matched']}，extra={v['extra']}，missing={v['missing']}，"
        f"exact={v['exact']}。")
    if rep["prefilter_skips"]:
        lines.append(f"- 新鲜快照中初筛跳过：{rep['prefilter_skips']}。")
    lines.append("")
    lines.append("## 2. 当前 7 门漏斗（按市值，亿元）")
    lines.append("")
    lines.append("| 市值档 | 初筛候选 | 7门通过 | 通过率 | 首个失败门前3 |")
    lines.append("|---|---:|---:|---:|---|")
    for b, d in rep["funnel"]["by_cap_bucket"].items():
        top = ", ".join(
            f"{GATE_LABELS.get(k, k)} {n}"
            for k, n in list(d["first_failure"].items())[:3])
        lines.append(
            f"| {b} | {d['candidates']} | {d['passed']} | "
            f"{d['pass_rate_pct']}% | {top or '-'} |")
    lines.append("")
    lines.append("## 3. 首个失败门总览")
    lines.append("")
    lines.append("| 门 | 拒绝只数 | 占候选 |")
    lines.append("|---|---:|---:|")
    cand = rep["funnel"]["candidates"] or 1
    for k, n in rep["funnel"]["first_failure"].items():
        lines.append(
            f"| {GATE_LABELS.get(k, k)} ({k}) | {n} | "
            f"{round(100 * n / cand, 2)}% |")
    lines.append("")
    lines.append("## 4. 行业集中度")
    lines.append("")
    sc = rep["sector"]
    lines.append(
        f"- 初筛候选前5行业占比：{sc['candidates_top5_share_pct']}%；"
        f"7门通过前5行业占比：{sc['passers_top5_share_pct']}%。")
    lines.append(f"- 候选前10：{sc['candidates_top10']}")
    lines.append(f"- 通过前10：{sc['passers_top10']}")
    lines.append("")
    vt = rep["vintage"]
    lines.append("## 4.1 当前字段报告期与敏感性（只读诊断）")
    lines.append("")
    lines.append(
        f"- 快照当前字段匹配到的报告期：{vt['matched_report_dates_top']}；"
        f"最新已披露报告期：{vt['latest_report_dates_top']}。")
    ls = vt["latest_field_sensitivity"]
    lines.append(
        f"- 若用最新已披露报告期当前字段替换（不是生产结果）：7门通过 "
        f"{ls['passed']} 只，与生产重叠 {ls['overlap_with_production']}，"
        f"新增 {ls['new_passers']}；分档 {ls['by_cap_bucket']}。")
    lines.append(
        f"- 最新字段口径首个失败门：{list(ls['first_failure'].items())[:8]}")
    lines.append("")
    lines.append("## 5. 历史筛选台账（仅 7 门通过者）")
    lines.append("")
    led = rep["ledger"]
    if led.get("available") and led.get("rows"):
        lines.append(
            f"- {led['start']} → {led['end']}，{led['runs']} runs / "
            f"{led['dates']} 日期 / {led['rows']} 行 / "
            f"{led['stocks']} 只股票；TopN 选中 {led['selected_rows']} 行。")
        lines.append(
            f"- 评分中位 {led['score_median']}；市值中位 "
            f"{led['cap_median']} 亿；score 与市值 Pearson "
            f"{led['score_cap_pearson']}；前5行业占 "
            f"{led['top5_sector_share_pct']}%。")
        lines.append(f"- 分档行数：{led['cap_bucket_rows']}")
        lines.append(f"- 分档股票数：{led['cap_bucket_stocks']}")
        lines.append(f"- 行业前10：{led['sector_top10']}")
    else:
        lines.append("- 无历史筛选台账数据。")
    lines.append("")
    lines.append("## 6. 数据就绪度（H-006 下一阶段）")
    lines.append("")
    for name in ("stock_snapshot", "financial_summary", "financial_history",
                 "kline_daily", "daily_close", "instrument"):
        if name in rep["data_readiness"]:
            lines.append(f"- `{name}`：{rep['data_readiness'][name]}")
    lines.append("")
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="H-006 Phase 0 漏斗只读诊断")
    ap.add_argument("--db", default=str(DEFAULT_DB))
    ap.add_argument("--asof", default=None)
    ap.add_argument("--config", default=str(DEFAULT_CONFIG))
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    rep = run_diagnostics(args.db, asof=args.asof,
                          config_path=args.config)
    if args.json:
        print(json.dumps(rep, ensure_ascii=False, indent=2))
    else:
        print(format_report(rep))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
