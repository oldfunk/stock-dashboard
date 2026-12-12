#!/usr/bin/env python3
"""价值策略/H-003 初步研究（只读，2026-12-12）。

从 screening_result + daily_close + benchmark_daily 直接算前瞻超额，
不依赖 analysis_outcome（避免只覆盖 AI 分析过的选择偏差）。

用法：
  python scripts/value_strategy_study.py --json
  python scripts/value_strategy_study.py --db data/snapshots/study-....db
"""
from __future__ import annotations

import argparse
import bisect
import json
import math
import random
import sqlite3
import statistics
from collections import defaultdict
from pathlib import Path

DEFAULT_DB = Path(__file__).resolve().parents[1] / "data" / "db" / "stock_dashboard.db"
HORIZONS = (20, 60, 120, 250)
SCORE_BUCKETS = (("<70", -1e9, 70), ("70-80", 70, 80),
                 ("80-90", 80, 90), (">=90", 90, 1e9))
CAP_BUCKETS = (("<100", 0, 100), ("100-300", 100, 300),
               ("300-500", 300, 500), ("500-1000", 500, 1000),
               (">=1000", 1000, 1e9))


def _bucket(value, buckets):
    if value is None:
        return "unknown"
    for name, lo, hi in buckets:
        if lo <= value < hi:
            return name
    return "unknown"


def _mean(values):
    return round(statistics.mean(values), 6) if values else None


def _pearson(xs, ys):
    if len(xs) < 3:
        return None
    mx, my = statistics.mean(xs), statistics.mean(ys)
    cov = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    vx = math.sqrt(sum((x - mx) ** 2 for x in xs))
    vy = math.sqrt(sum((y - my) ** 2 for y in ys))
    return round(cov / (vx * vy), 4) if vx and vy else None


def _chunks(values, size=500):
    for i in range(0, len(values), size):
        yield values[i:i + size]


def _load_prices(conn, codes):
    """加载研究用价格：kline_daily 的 close_adj 优先（历史更长）。"""
    prices = defaultdict(list)
    for chunk in _chunks(sorted(set(codes))):
        marks = ",".join("?" * len(chunk))
        for row in conn.execute(
                f"SELECT code, trade_date, COALESCE(close_adj, close) "
                f"FROM kline_daily WHERE code IN ({marks}) "
                f"AND close_adj IS NOT NULL ORDER BY code, trade_date",
                tuple(chunk)):
            code, day, close = row
            if code and day and close is not None:
                prices[code].append((str(day)[:10], float(close)))
    benches = {}
    for row in conn.execute(
            "SELECT trade_date, close FROM benchmark_daily "
            "WHERE code = 'sh000300' ORDER BY trade_date"):
        benches[str(row[0])[:10]] = float(row[1])
    return prices, benches


def _forward_excess(prices, benches, code, run_date, horizons,
                    max_gap_days=10):
    series = prices.get(code) or []
    dates = [d for d, _ in series]
    rd = str(run_date)[:10]
    idx = bisect.bisect_right(dates, rd)
    if idx >= len(series):
        return {}
    entry_date, entry = series[idx]
    try:
        from datetime import date
        gap = (date.fromisoformat(entry_date)
               - date.fromisoformat(rd)).days
    except ValueError:
        gap = max_gap_days + 1
    if gap > max_gap_days:
        return {}
    out = {}
    for h in horizons:
        j = idx + int(h)
        if j >= len(series):
            out[f"excess_{h}"] = None
            continue
        exit_date, exit_ = series[j]
        b0, b1 = benches.get(entry_date), benches.get(exit_date)
        if not b0 or not b1:
            out[f"excess_{h}"] = None
            continue
        ret = exit_ / entry - 1.0
        bench = b1 / b0 - 1.0
        out[f"excess_{h}"] = round(ret - bench, 6)
    return out


def _bootstrap_diff(rows, group_a, group_b, horizon, *,
                    key="leader_rel", n_boot=1000, seed=42):
    """按 run_date 分块 bootstrap 两组均值差；返回 95% CI。"""
    by_date = defaultdict(list)
    for r in rows:
        v = r.get(f"excess_{horizon}")
        if v is None:
            continue
        by_date[r["run_date"]].append(r)
    dates = sorted(by_date)
    if len(dates) < 3:
        return None
    rnd = random.Random(seed)
    diffs = []
    for _ in range(int(n_boot)):
        sample = []
        for _ in dates:
            sample.extend(by_date[rnd.choice(dates)])
        a = [r[f"excess_{horizon}"] for r in sample
             if r[key] == group_a and r.get(f"excess_{horizon}") is not None]
        b = [r[f"excess_{horizon}"] for r in sample
             if r[key] == group_b and r.get(f"excess_{horizon}") is not None]
        if not a or not b:
            continue
        diffs.append(statistics.mean(a) - statistics.mean(b))
    if not diffs:
        return None
    diffs.sort()
    return [round(diffs[int(0.025 * len(diffs))], 6),
            round(diffs[int(0.975 * len(diffs)) - 1], 6)]


def run(db_path: Path = DEFAULT_DB, start: str = "2000-01-01",
        end: str = "2099-12-31", horizons=HORIZONS) -> dict:
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        screening = [dict(r) for r in conn.execute(
            "SELECT run_id, run_date, code, name, score, market_cap, "
            "COALESCE(selected_for_ai,1) AS selected_for_ai "
            "FROM screening_result WHERE run_date BETWEEN ? AND ? "
            "ORDER BY run_date, code", (start, end))]
        prices, benches = _load_prices(
            conn, [r["code"] for r in screening])
    finally:
        conn.close()

    # 同轮市值前 1/3 = relative leader（只看有市值的）
    run_caps = defaultdict(list)
    for r in screening:
        if r.get("market_cap") is not None:
            run_caps[r["run_id"]].append(float(r["market_cap"]))
    cut = {}
    for run_id, caps in run_caps.items():
        caps.sort()
        cut[run_id] = caps[int(len(caps) * 2 / 3)] if caps else None

    rows = []
    for r in screening:
        r = dict(r)
        r["score_bucket"] = _bucket(r.get("score"), SCORE_BUCKETS)
        r["cap_bucket"] = _bucket(r.get("market_cap"), CAP_BUCKETS)
        c = cut.get(r["run_id"])
        r["leader_rel"] = (bool(c is not None and r.get("market_cap") is not None
                                and float(r["market_cap"]) >= c))
        r["leader_abs"] = bool(r.get("market_cap") is not None
                               and float(r["market_cap"]) >= 500)
        r.update(_forward_excess(prices, benches, r["code"],
                                 r["run_date"], horizons))
        rows.append(r)

    out = {"db": str(db_path), "start": start, "end": end,
           "n_screening": len(rows), "horizons": list(horizons),
           "score_buckets": {}, "cap_buckets": {},
           "leader_rel": {}, "leader_abs": {}, "correlations": {}}

    for h in horizons:
        out["score_buckets"][h] = {}
        for label, _, _ in SCORE_BUCKETS:
            vals = [r[f"excess_{h}"] for r in rows
                    if r["score_bucket"] == label and r.get(f"excess_{h}") is not None]
            out["score_buckets"][h][label] = {
                "n": len(vals), "mean_excess": _mean(vals),
                "positive_rate": round(sum(1 for v in vals if v > 0) / len(vals), 4)
                if vals else None}
        out["cap_buckets"][h] = {}
        for label, _, _ in CAP_BUCKETS:
            vals = [r[f"excess_{h}"] for r in rows
                    if r["cap_bucket"] == label and r.get(f"excess_{h}") is not None]
            out["cap_buckets"][h][label] = {
                "n": len(vals), "mean_excess": _mean(vals)}
        for key in ("leader_rel", "leader_abs"):
            a = [r[f"excess_{h}"] for r in rows
                 if r[key] and r.get(f"excess_{h}") is not None]
            b = [r[f"excess_{h}"] for r in rows
                 if not r[key] and r.get(f"excess_{h}") is not None]
            out[key][h] = {"leader_n": len(a), "leader_mean": _mean(a),
                           "other_n": len(b), "other_mean": _mean(b),
                           "diff": (round(statistics.mean(a) - statistics.mean(b), 6)
                                    if a and b else None)}
        pairs = [(r["score"], r[f"excess_{h}"]) for r in rows
                 if r.get("score") is not None and r.get(f"excess_{h}") is not None]
        if pairs:
            out["correlations"][f"score_excess_{h}"] = _pearson(
                [p[0] for p in pairs], [p[1] for p in pairs])
        pc = [(r["market_cap"], r[f"excess_{h}"]) for r in rows
              if r.get("market_cap") is not None and r.get(f"excess_{h}") is not None]
        if pc:
            out["correlations"][f"cap_excess_{h}"] = _pearson(
                [p[0] for p in pc], [p[1] for p in pc])

    out["leader_rel_ci_60"] = _bootstrap_diff(
        rows, True, False, 60, key="leader_rel")
    out["leader_abs_ci_60"] = _bootstrap_diff(
        rows, True, False, 60, key="leader_abs")
    out["caveats"] = [
        "market_cap/score 来自 screening_result（PIT 近似）",
        "价格用 kline_daily.close_adj（最新复权，可能含未来公司行动影响，H-003 需 PIT 复核）",
        "未做行业/市值中性化；未处理退市/停牌缺失",
        "样本为历史候选池，不是全市场；结论仅作 H-003 线索",
    ]
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="价值策略/H-003 初步研究")
    ap.add_argument("--db", default=str(DEFAULT_DB))
    ap.add_argument("--start", default="2000-01-01")
    ap.add_argument("--end", default="2099-12-31")
    ap.add_argument("--horizons", default="20,60,120,250")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    horizons = tuple(int(x) for x in args.horizons.split(",") if x.strip())
    rep = run(Path(args.db), args.start, args.end, horizons)
    if args.json:
        print(json.dumps(rep, ensure_ascii=False, indent=2))
    else:
        print(f"# screening={rep['n_screening']} db={rep['db']}")
        for h in horizons:
            print(f"\n## excess_{h}")
            for label, v in rep["score_buckets"][h].items():
                print(f"score {label:>5} n={v['n']:>4} mean={v['mean_excess']}")
            for label, v in rep["cap_buckets"][h].items():
                print(f"cap   {label:>7} n={v['n']:>4} mean={v['mean_excess']}")
            lr = rep["leader_rel"][h]
            print(f"leader_rel diff={lr['diff']} (n={lr['leader_n']}/{lr['other_n']})")
        print("corr", rep["correlations"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
