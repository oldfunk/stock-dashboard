#!/usr/bin/env python3
"""QFQ 调整价 PIT 审计（只读，2026-12-13）。

H-003 用 `kline_daily.close_adj` 算前瞻收益。本脚本检查持有窗口内的复权因子：

- 无因子跳变：`close_adj` 区间收益应与 raw close 完全一致（未来因子约掉）；
- 有因子跳变：区间收益含分红/拆股，是总收益口径，单独统计；
- 可选：剔除跳变窗口后重算行业/市值/日期中性系数，看 H-003 结论是否变化。

用法：
  python scripts/qfq_pit_audit.py --db data/snapshots/study-....db --json
  python scripts/qfq_pit_audit.py --db ... --threshold 0.001 --n-boot 200
"""
from __future__ import annotations

import argparse
import bisect
import json
import math
import sqlite3
import statistics
import sys
from collections import defaultdict
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import value_strategy_study as study  # noqa: E402

DEFAULT_DB = ROOT / "data" / "db" / "stock_dashboard.db"
HORIZONS = (20, 60)


def _chunks(values, size=500):
    for i in range(0, len(values), size):
        yield values[i:i + size]


def _load_series(conn, codes):
    """code -> [(date, close, close_adj, factor)]；只保留两列都有效的行。"""
    series = defaultdict(list)
    for chunk in _chunks(sorted(set(codes))):
        marks = ",".join("?" * len(chunk))
        for row in conn.execute(
                f"SELECT code, trade_date, close, close_adj "
                f"FROM kline_daily WHERE code IN ({marks}) "
                f"AND close > 0 AND close_adj > 0 "
                f"ORDER BY code, trade_date", tuple(chunk)):
            code, day, close, adj = row
            if code and day:
                series[code].append((str(day)[:10], float(close),
                                     float(adj), float(adj) / float(close)))
    return series


def _window(series, code, run_date, horizon, *,
            threshold=0.001, max_gap_days=10):
    """返回持有窗口的 adj/raw 收益、因子跳变；数据不足返回 None。"""
    rows = series.get(code) or []
    if not rows:
        return None
    dates = [r[0] for r in rows]
    rd = str(run_date)[:10]
    idx = bisect.bisect_right(dates, rd)
    if idx >= len(rows) or idx + int(horizon) >= len(rows):
        return None
    entry, exit_ = rows[idx], rows[idx + int(horizon)]
    try:
        gap = (date.fromisoformat(entry[0]) - date.fromisoformat(rd)).days
    except ValueError:
        gap = max_gap_days + 1
    if gap > max_gap_days:
        return None
    jumps = []
    for i in range(idx + 1, idx + int(horizon) + 1):
        prev_f, cur_f = rows[i - 1][3], rows[i][3]
        if prev_f > 0:
            change = cur_f / prev_f - 1.0
            if abs(change) > threshold:
                jumps.append({"date": rows[i][0],
                              "factor_change": round(change, 6)})
    adj_ret = exit_[2] / entry[2] - 1.0
    raw_ret = exit_[1] / entry[1] - 1.0
    return {"entry": entry[0], "exit": exit_[0],
            "adj_ret": adj_ret, "raw_ret": raw_ret,
            "ret_diff": adj_ret - raw_ret, "jumps": jumps}


def run_audit(db_path: Path = DEFAULT_DB, start: str = "2000-01-01",
              end: str = "2099-12-31", horizons=HORIZONS, *,
              threshold=0.001, max_ret_diff=0.005, n_boot=200) -> dict:
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        has_snapshot = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' "
            "AND name='stock_snapshot'").fetchone() is not None
        sector_expr = "k.sector" if has_snapshot else "NULL"
        join = ("LEFT JOIN stock_snapshot k ON s.code = k.code"
                if has_snapshot else "")
        screening = [dict(r) for r in conn.execute(
            f"SELECT s.run_id, s.run_date, s.code, s.score, s.market_cap, "
            f"{sector_expr} AS sector FROM screening_result s {join} "
            f"WHERE s.run_date BETWEEN ? AND ? "
            f"ORDER BY s.run_date, s.code", (start, end))]
        series = _load_series(conn, [r["code"] for r in screening])
        benches = {}
        for row in conn.execute(
                "SELECT trade_date, close FROM benchmark_daily "
                "WHERE code = 'sh000300' ORDER BY trade_date"):
            benches[str(row[0])[:10]] = float(row[1])
    finally:
        conn.close()

    rows = []
    for r in screening:
        out = dict(r)
        for h in horizons:
            w = _window(series, r["code"], r["run_date"], h,
                        threshold=threshold)
            if w is None:
                out[f"excess_{h}"] = None
                out[f"action_{h}"] = None
                continue
            b0, b1 = benches.get(w["entry"]), benches.get(w["exit"])
            excess = None
            if b0 and b1:
                excess = w["adj_ret"] - (b1 / b0 - 1.0)
            out[f"excess_{h}"] = excess
            out[f"action_{h}"] = bool(w["jumps"])
            out[f"ret_diff_{h}"] = w["ret_diff"]
            out[f"jump_detail_{h}"] = w["jumps"]
        rows.append(out)

    report = {"db": str(db_path), "start": start, "end": end,
              "threshold": threshold, "max_ret_diff": max_ret_diff,
              "n_screening": len(rows), "horizons": {}, "neutral": {}}
    for h in horizons:
        valid = [r for r in rows if r.get(f"action_{h}") is not None]
        action = [r for r in valid if r[f"action_{h}"]]
        clean = [r for r in valid if not r[f"action_{h}"]]
        consistent = [r for r in valid
                      if abs(r[f"ret_diff_{h}"]) <= max_ret_diff]
        clean_diffs = [abs(r[f"ret_diff_{h}"]) for r in clean]
        action_diffs = [r[f"ret_diff_{h}"] for r in action]
        jumps = []
        seen = set()
        for r in action:
            for j in r[f"jump_detail_{h}"]:
                key = (r["code"], j["date"], j["factor_change"])
                if key not in seen:
                    seen.add(key)
                    jumps.append({"code": r["code"], "date": j["date"],
                                  "factor_change": j["factor_change"]})
        jumps.sort(key=lambda x: abs(x["factor_change"]), reverse=True)
        report["horizons"][h] = {
            "windows": len(valid),
            "action_windows": len(action),
            "action_share": round(len(action) / len(valid), 4) if valid else None,
            "clean_windows": len(clean),
            "clean_max_abs_ret_diff": (round(max(clean_diffs), 10)
                                       if clean_diffs else None),
            "clean_mean_abs_ret_diff": (round(statistics.mean(clean_diffs), 10)
                                        if clean_diffs else None),
            "consistent_windows": len(consistent),
            "consistent_share": (round(len(consistent) / len(valid), 4)
                                 if valid else None),
            "excluded_windows": len(valid) - len(consistent),
            "action_mean_ret_diff": (round(statistics.mean(action_diffs), 6)
                                     if action_diffs else None),
            "action_positive": sum(1 for x in action_diffs if x > 0),
            "action_negative": sum(1 for x in action_diffs if x < 0),
            "top_jumps": jumps[:8],
        }

        score_rows = [r for r in valid
                      if r.get(f"excess_{h}") is not None
                      and r.get("score") is not None
                      and (r.get("market_cap") or 0) > 0
                      and r.get("sector")]
        if score_rows:
            score_sd = statistics.pstdev(
                [float(r["score"]) for r in score_rows]) or None
            cap_sd = statistics.pstdev(
                [math.log(float(r["market_cap"])) for r in score_rows]) or None
        else:
            score_sd = cap_sd = None
        if score_sd and cap_sd:
            all_beta, n_all, _, _ = study._neutral_beta(
                score_rows, h, score_sd, cap_sd, date_fe=True)
            clean_rows = [r for r in score_rows if not r[f"action_{h}"]]
            clean_beta, n_clean, _, _ = study._neutral_beta(
                clean_rows, h, score_sd, cap_sd, date_fe=True)
            consistent_rows = [r for r in score_rows
                               if abs(r[f"ret_diff_{h}"]) <= max_ret_diff]
            consistent_beta, n_consistent, _, _ = study._neutral_beta(
                consistent_rows, h, score_sd, cap_sd, date_fe=True)
            report["neutral"][h] = {
                "all_beta_per_sd": (round(all_beta, 4)
                                    if all_beta is not None else None),
                "all_n": n_all,
                "clean_beta_per_sd": (round(clean_beta, 4)
                                      if clean_beta is not None else None),
                "clean_n": n_clean,
                "consistent_beta_per_sd": (round(consistent_beta, 4)
                                           if consistent_beta is not None
                                           else None),
                "consistent_n": n_consistent,
                "all_ci95": study._neutral_bootstrap(
                    score_rows, h, score_sd, cap_sd, date_fe=True,
                    n_boot=n_boot),
                "clean_ci95": study._neutral_bootstrap(
                    clean_rows, h, score_sd, cap_sd, date_fe=True,
                    n_boot=n_boot),
                "consistent_ci95": study._neutral_bootstrap(
                    consistent_rows, h, score_sd, cap_sd, date_fe=True,
                    n_boot=n_boot),
            }
        else:
            report["neutral"][h] = {
                "all_beta_per_sd": None, "all_n": 0,
                "clean_beta_per_sd": None, "clean_n": 0,
                "consistent_beta_per_sd": None, "consistent_n": 0,
                "all_ci95": None, "clean_ci95": None,
                "consistent_ci95": None}
    return report


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="QFQ 调整价 PIT 审计")
    ap.add_argument("--db", default=str(DEFAULT_DB))
    ap.add_argument("--start", default="2000-01-01")
    ap.add_argument("--end", default="2099-12-31")
    ap.add_argument("--horizons", default="20,60")
    ap.add_argument("--threshold", type=float, default=0.001)
    ap.add_argument("--max-ret-diff", type=float, default=0.005)
    ap.add_argument("--n-boot", type=int, default=200)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    horizons = tuple(int(x) for x in args.horizons.split(",") if x.strip())
    rep = run_audit(Path(args.db), args.start, args.end, horizons,
                    threshold=args.threshold,
                    max_ret_diff=args.max_ret_diff, n_boot=args.n_boot)
    if args.json:
        print(json.dumps(rep, ensure_ascii=False, indent=2))
    else:
        print(f"# screening={rep['n_screening']} db={rep['db']} "
              f"threshold={rep['threshold']}")
        for h in horizons:
            v = rep["horizons"][h]
            print(f"\n## {h}d windows={v['windows']} "
                  f"action={v['action_windows']} ({v['action_share']})")
            print(f"clean max|adj-raw|={v['clean_max_abs_ret_diff']} "
                  f"mean={v['clean_mean_abs_ret_diff']}")
            print(f"action mean diff={v['action_mean_ret_diff']} "
                  f"(+{v['action_positive']}/-{v['action_negative']})")
            print(f"consistent={v['consistent_windows']} "
                  f"({v['consistent_share']}) excluded={v['excluded_windows']}")
            nt = rep["neutral"][h]
            print(f"neutral all={nt['all_beta_per_sd']} {nt['all_ci95']} "
                  f"clean={nt['clean_beta_per_sd']} {nt['clean_ci95']}")
            print(f"neutral consistent={nt['consistent_beta_per_sd']} "
                  f"{nt['consistent_ci95']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
