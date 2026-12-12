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
BUCKET_LABELS = tuple(x[0] for x in SCORE_BUCKETS if x[0] != "<70")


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


def _ols2(y, x1, x2):
    """无截距二元 OLS（输入已按行业去均值）。返回 (b1, b2) 或 (None, None)。"""
    s11 = sum(a * a for a in x1)
    s22 = sum(b * b for b in x2)
    s12 = sum(a * b for a, b in zip(x1, x2))
    s1y = sum(a * b for a, b in zip(x1, y))
    s2y = sum(a * b for a, b in zip(x2, y))
    det = s11 * s22 - s12 * s12
    if abs(det) < 1e-12:
        return None, None
    return ((s1y * s22 - s2y * s12) / det,
            (s2y * s11 - s1y * s12) / det)


def _solve_ols(y, cols):
    """正规方程 OLS（无截距；输入已去均值）。返回系数列表或 None。"""
    k = len(cols)
    if k == 0 or len(y) < k + 2:
        return None
    A = [[sum(a * b for a, b in zip(cols[i], cols[j]))
          for j in range(k)] for i in range(k)]
    b = [sum(a * v for a, v in zip(cols[i], y)) for i in range(k)]
    M = [A[i] + [b[i]] for i in range(k)]
    for c in range(k):
        p = max(range(c, k), key=lambda r: abs(M[r][c]))
        if abs(M[p][c]) < 1e-12:
            return None
        M[c], M[p] = M[p], M[c]
        piv = M[c][c]
        for j in range(c, k + 1):
            M[c][j] /= piv
        for r in range(k):
            if r != c and abs(M[r][c]) > 1e-15:
                fac = M[r][c]
                for j in range(c, k + 1):
                    M[r][j] -= fac * M[c][j]
    return [M[i][k] for i in range(k)]


def _neutral_beta(rows, horizon, score_sd, cap_sd, *,
                  date_fe=False, date_key="run_date"):
    """行业/市值中性后的 score 系数（每 1 个 score 标准差）。

    date_fe=True 时再加 run_date 固定效应，只比较同一轮内的候选，
    避免把不同月份的行情差异误当成评分效应。
    """
    by_sector = defaultdict(list)
    for r in rows:
        v = r.get(f"excess_{horizon}")
        sector = r.get("sector")
        day = r.get(date_key)
        if v is None or r.get("score") is None or r.get("market_cap") is None:
            continue
        if not sector or not day or (r.get("market_cap") or 0) <= 0:
            continue
        by_sector[sector].append({
            "sector": sector,
            "run_date": day,
            "y": float(v),
            "x1": float(r["score"]) / score_sd,
            "x2": math.log(float(r["market_cap"])) / cap_sd,
        })
    by_sector = {k: v for k, v in by_sector.items() if len(v) >= 2}
    recs = [x for vals in by_sector.values() for x in vals]
    if not recs:
        return None, 0, 0, 0
    keys = ("run_date", "sector") if date_fe else ("sector",)
    for key in keys:
        if len({r[key] for r in recs}) < 2:
            return None, 0, len(by_sector), 0
    # 交替投影求双向固定效应残差
    for _ in range(20):
        changed = 0.0
        for key in keys:
            groups = defaultdict(list)
            for r in recs:
                groups[r[key]].append(r)
            for group in groups.values():
                for f in ("y", "x1", "x2"):
                    m = statistics.mean(x[f] for x in group)
                    for x in group:
                        x[f] -= m
                    changed = max(changed, abs(m))
        if changed < 1e-10:
            break
    beta, _ = _ols2([r["y"] for r in recs],
                    [r["x1"] for r in recs],
                    [r["x2"] for r in recs])
    return (beta, len(recs), len(by_sector),
            len({r["run_date"] for r in recs}))


def _neutral_bootstrap(rows, horizon, score_sd, cap_sd, *,
                       date_fe=False, n_boot=300, seed=42):
    by_date = defaultdict(list)
    for r in rows:
        if r.get(f"excess_{horizon}") is not None:
            by_date[r["run_date"]].append(r)
    dates = sorted(by_date)
    if len(dates) < 3:
        return None
    rnd = random.Random(seed)
    betas = []
    for draw in range(int(n_boot)):
        sample = []
        for k in range(len(dates)):
            d = rnd.choice(dates)
            for r in by_date[d]:
                rr = dict(r)
                rr["_boot_date"] = f"{d}#{draw}-{k}"
                sample.append(rr)
        beta, n, _, _ = _neutral_beta(
            sample, horizon, score_sd, cap_sd,
            date_fe=date_fe, date_key="_boot_date")
        if beta is not None and n >= 6:
            betas.append(beta)
    if len(betas) < int(n_boot * 0.5):
        return None
    betas.sort()
    return [round(betas[int(0.025 * len(betas))], 4),
            round(betas[int(0.975 * len(betas)) - 1], 4)]


def _neutral_buckets(rows, horizon, cap_sd, *, date_fe=True,
                     date_key="run_date"):
    """分桶 score 系数（<70 为基准），控制行业/市值/日期。"""
    recs = []
    for r in rows:
        v = r.get(f"excess_{horizon}")
        label = _bucket(r.get("score"), SCORE_BUCKETS)
        sector = r.get("sector")
        day = r.get(date_key)
        if v is None or label not in BUCKET_LABELS + ("<70",) \
                or not sector or not day:
            continue
        if (r.get("market_cap") or 0) <= 0:
            continue
        recs.append({"sector": sector, "run_date": day,
                     "label": label, "y": float(v),
                     "cap": math.log(float(r["market_cap"])) / cap_sd})
    if not recs:
        return None
    labels = [lab for lab in BUCKET_LABELS
              if sum(1 for r in recs if r["label"] == lab) >= 3]
    if not labels or not any(r["label"] == "<70" for r in recs):
        return None
    for lab in labels:
        for r in recs:
            r[f"d_{lab}"] = 1.0 if r["label"] == lab else 0.0
    keys = ("run_date", "sector") if date_fe else ("sector",)
    for key in keys:
        if len({r[key] for r in recs}) < 2:
            return None
    fields = ["y", "cap"] + [f"d_{lab}" for lab in labels]
    for _ in range(20):
        changed = 0.0
        for key in keys:
            groups = defaultdict(list)
            for r in recs:
                groups[r[key]].append(r)
            for group in groups.values():
                for f in fields:
                    m = statistics.mean(x[f] for x in group)
                    for x in group:
                        x[f] -= m
                    changed = max(changed, abs(m))
        if changed < 1e-10:
            break
    beta = _solve_ols([r["y"] for r in recs],
                      [[r["cap"] for r in recs]]
                      + [[r[f"d_{lab}"] for r in recs] for lab in labels])
    if beta is None:
        return None
    return {"n": len(recs), "labels": labels,
            "coef": {lab: beta[1 + i] for i, lab in enumerate(labels)}}


def _bucket_bootstrap(rows, horizon, cap_sd, *, n_boot=200, seed=42):
    by_date = defaultdict(list)
    for r in rows:
        if r.get(f"excess_{horizon}") is not None:
            by_date[r["run_date"]].append(r)
    dates = sorted(by_date)
    if len(dates) < 3:
        return {}
    rnd = random.Random(seed)
    out = defaultdict(list)
    for draw in range(int(n_boot)):
        sample = []
        for k in range(len(dates)):
            d = rnd.choice(dates)
            for r in by_date[d]:
                rr = dict(r)
                rr["_boot_date"] = f"{d}#{draw}-{k}"
                sample.append(rr)
        fit = _neutral_buckets(sample, horizon, cap_sd, date_fe=True,
                               date_key="_boot_date")
        if fit:
            for lab, coef in fit["coef"].items():
                out[lab].append(coef)
    cis = {}
    for lab, vals in out.items():
        if len(vals) < n_boot * 0.5:
            continue
        vals.sort()
        cis[lab] = [round(vals[int(0.025 * len(vals))], 4),
                    round(vals[int(0.975 * len(vals)) - 1], 4)]
    return cis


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
        has_snapshot = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' "
            "AND name='stock_snapshot'").fetchone() is not None
        sector_expr = "k.sector" if has_snapshot else "NULL"
        join = ("LEFT JOIN stock_snapshot k ON s.code = k.code"
                if has_snapshot else "")
        screening = [dict(r) for r in conn.execute(
            f"SELECT s.run_id, s.run_date, s.code, s.name, s.score, "
            f"s.market_cap, COALESCE(s.selected_for_ai,1) AS selected_for_ai, "
            f"{sector_expr} AS sector "
            f"FROM screening_result s {join} "
            f"WHERE s.run_date BETWEEN ? AND ? "
            f"ORDER BY s.run_date, s.code", (start, end))]
        price_end = conn.execute(
            "SELECT MAX(trade_date) FROM kline_daily").fetchone()[0]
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
           "first_run": min(r["run_date"] for r in rows) if rows else None,
           "last_run": max(r["run_date"] for r in rows) if rows else None,
           "price_end": str(price_end)[:10] if price_end else None,
           "score_buckets": {}, "cap_buckets": {},
           "leader_rel": {}, "leader_abs": {}, "correlations": {},
           "neutralized": {}, "neutralized_date_fe": {},
           "bucket_neutral": {}}

    for h in horizons:
        out["score_buckets"][h] = {}
        out["bucket_neutral"][h] = {"n": 0, "labels": [],
                                    "coef": {}, "ci95": {}}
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

        valid = [r for r in rows
                 if r.get(f"excess_{h}") is not None
                 and r.get("score") is not None
                 and (r.get("market_cap") or 0) > 0 and r.get("sector")]
        if not valid:
            empty = {"n": 0, "sectors": 0, "dates": 0,
                     "score_beta_per_sd": None, "score_ci95": None}
            out["neutralized"][h] = dict(empty)
            out["neutralized_date_fe"][h] = dict(empty)
            continue
        score_sd = statistics.pstdev(
            [float(r["score"]) for r in valid]) or None
        cap_sd = statistics.pstdev(
            [math.log(float(r["market_cap"])) for r in valid]) or None
        empty = {"n": 0, "sectors": 0, "dates": 0,
                 "score_beta_per_sd": None, "score_ci95": None}
        if not score_sd or not cap_sd:
            out["neutralized"][h] = dict(empty)
            out["neutralized_date_fe"][h] = dict(empty)
            continue
        for key, use_date_fe in (("neutralized", False),
                                 ("neutralized_date_fe", True)):
            beta, n, n_sectors, n_dates = _neutral_beta(
                rows, h, score_sd, cap_sd, date_fe=use_date_fe)
            out[key][h] = {
                "n": n, "sectors": n_sectors, "dates": n_dates,
                "score_beta_per_sd": round(beta, 4) if beta is not None else None,
                "score_ci95": _neutral_bootstrap(
                    rows, h, score_sd, cap_sd, date_fe=use_date_fe)}
        fit = _neutral_buckets(rows, h, cap_sd)
        if fit:
            out["bucket_neutral"][h] = {
                "n": fit["n"], "labels": fit["labels"],
                "coef": {lab: round(v, 4) for lab, v in fit["coef"].items()},
                "ci95": _bucket_bootstrap(rows, h, cap_sd)}

    out["leader_rel_ci_60"] = _bootstrap_diff(
        rows, True, False, 60, key="leader_rel")
    out["leader_abs_ci_60"] = _bootstrap_diff(
        rows, True, False, 60, key="leader_abs")
    out["caveats"] = [
        "market_cap/score 来自 screening_result（PIT 近似）",
        "价格用 kline_daily.close_adj（最新复权，可能含未来公司行动影响，H-003 需 PIT 复核）",
        "行业中性用 stock_snapshot.sector 的当前快照（非 PIT），且行业内样本少的行业被丢弃",
        "neutralized 会把不同月份的行情差异混入评分效应；neutralized_date_fe 加 run_date 固定效应，只做同一轮内比较，应优先看它",
        "120/250 日无样本：候选 run_date 最早 2026-07-08，前瞻窗口需到 2027 年",
        "未处理退市/停牌缺失；样本为历史候选池，不是全市场；结论仅作 H-003 线索",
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
            nt = rep["neutralized"][h]
            print(f"neutral beta/sd={nt['score_beta_per_sd']} "
                  f"ci95={nt['score_ci95']} (n={nt['n']}, sectors={nt['sectors']})")
            nf = rep["neutralized_date_fe"][h]
            print(f"neutral+dateFE beta/sd={nf['score_beta_per_sd']} "
                  f"ci95={nf['score_ci95']} (n={nf['n']}, dates={nf['dates']})")
            bn = rep["bucket_neutral"][h]
            print(f"buckets n={bn['n']} coef={bn['coef']} ci95={bn['ci95']}")
        print("corr", rep["correlations"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
