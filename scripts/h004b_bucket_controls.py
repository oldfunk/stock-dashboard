#!/usr/bin/env python3
"""H-004b：80-90 分档是否只是价值/质量/规模代理（只读，2026-12-19）。

在 H-003 分桶固定效应（行业 + log 市值 + run_date FE）基础上，加入
run 内横截面排名的估值/质量控制：
- 价值：EP=1/PE、BP=1/PB（run 内 rank，z-score；负 EP 自然排低）；
- 质量：ROE、毛利率、净利率、低负债（-debt_ratio，run 内 rank，z-score）。
报告 <70 基准下 70-80 / 80-90 / >=90 的系数与按 run_date 聚类 bootstrap CI。
控制变量为缺失即剔除（完整案例），不插值。
"""
from __future__ import annotations

import argparse
import json
import math
import sqlite3
import statistics
import sys
from collections import defaultdict
from pathlib import Path
from random import Random

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import value_strategy_study as study  # noqa: E402

DEFAULT_DB = Path("data/snapshots/study-20261213T000736.db")
HORIZONS = (20, 60)
FEATURES = {
    "ep": ("pe", lambda v: 1.0 / v if v not in (None, 0) else None),
    "bp": ("pb", lambda v: 1.0 / v if v not in (None, 0) else None),
    "roe": ("roe", lambda v: v),
    "gross": ("gross_margin", lambda v: v),
    "net": ("net_margin", lambda v: v),
    "low_debt": ("debt_ratio", lambda v: -v if v is not None else None),
}
MODELS = {
    "base": [],
    "value": ["ep", "bp"],
    "quality": ["roe", "gross", "net", "low_debt"],
    "value_quality": ["ep", "bp", "roe", "gross", "net", "low_debt"],
}


def _rank_features(rows):
    """在每个 run_date 内对特征做 0..1 横截面百分位（缺失保持 None）。"""
    by_run = defaultdict(lambda: defaultdict(list))
    for i, r in enumerate(rows):
        for name, (col, fn) in FEATURES.items():
            v = fn(r.get(col))
            if v is not None and math.isfinite(float(v)):
                by_run[r["run_date"]][name].append((float(v), i))
                r[f"_raw_{name}"] = float(v)
            else:
                r[f"_raw_{name}"] = None
    for r in rows:
        for name in FEATURES:
            r[f"_rank_{name}"] = None
    for run, feats in by_run.items():
        for name, vals in feats.items():
            vals.sort()
            n = len(vals)
            for pos, (_, idx) in enumerate(vals):
                rows[idx][f"_rank_{name}"] = pos / (n - 1) if n > 1 else 0.5
    return rows


def _fit(rows, horizon, controls, *, date_fe=True, date_key="run_date",
         labels=None):
    """返回 bucket 系数、控制系数、n；输入行已含 _rank_* 特征。"""
    valid = []
    for r in rows:
        if r.get(f"excess_{horizon}") is None:
            continue
        if r.get("score") is None or (r.get("market_cap") or 0) <= 0:
            continue
        if not r.get("sector") or not r.get(date_key):
            continue
        if any(r.get(f"_rank_{c}") is None for c in controls):
            continue
        label = study._bucket(r["score"], study.SCORE_BUCKETS)
        if label not in study.BUCKET_LABELS + ("<70",):
            continue
        valid.append(r)
    if len(valid) < 12:
        return None
    labels = labels or [lab for lab in study.BUCKET_LABELS
                        if sum(1 for r in valid
                               if study._bucket(r["score"], study.SCORE_BUCKETS) == lab) >= 3]
    if not labels or not any(study._bucket(r["score"], study.SCORE_BUCKETS) == "<70"
                             for r in valid):
        return None
    cap_vals = [math.log(float(r["market_cap"])) for r in valid]
    cm, csd = statistics.mean(cap_vals), statistics.pstdev(cap_vals) or 1.0
    feat_stats = {}
    for c in controls:
        xs = [float(r[f"_rank_{c}"]) for r in valid]
        feat_stats[c] = (statistics.mean(xs), statistics.pstdev(xs) or 1.0)
    recs = []
    for r in valid:
        label = study._bucket(r["score"], study.SCORE_BUCKETS)
        rec = {"run_date": r.get(date_key), "sector": r["sector"],
               "y": float(r[f"excess_{horizon}"]),
               "cap": (math.log(float(r["market_cap"])) - cm) / csd}
        for c in controls:
            m, sd = feat_stats[c]
            rec[f"x_{c}"] = (float(r[f"_rank_{c}"]) - m) / sd
        for lab in labels:
            rec[f"d_{lab}"] = 1.0 if label == lab else 0.0
        recs.append(rec)
    keys = ("run_date", "sector")
    fields = ["y", "cap"] + [f"x_{c}" for c in controls] \
        + [f"d_{lab}" for lab in labels]
    for _ in range(20):
        changed = 0.0
        for key in keys:
            groups = defaultdict(list)
            for rec in recs:
                groups[rec[key]].append(rec)
            for group in groups.values():
                for f in fields:
                    m = statistics.mean(x[f] for x in group)
                    for x in group:
                        x[f] -= m
                    changed = max(changed, abs(m))
        if changed < 1e-10:
            break
    cols = [[r["cap"] for r in recs]] \
        + [[r[f"x_{c}"] for r in recs] for c in controls] \
        + [[r[f"d_{lab}"] for r in recs] for lab in labels]
    beta = study._solve_ols([r["y"] for r in recs], cols)
    if beta is None:
        return None
    bcoef = {lab: beta[1 + len(controls) + i] for i, lab in enumerate(labels)}
    ccoef = {c: beta[1 + i] for i, c in enumerate(controls)}
    return {"n": len(recs), "labels": labels,
            "bucket_coef": bcoef, "control_coef": ccoef}


def _bootstrap(rows, horizon, controls, *, n_boot=120, seed=42):
    by_date = defaultdict(list)
    for r in rows:
        if r.get(f"excess_{horizon}") is not None:
            by_date[r["run_date"]].append(r)
    dates = sorted(by_date)
    if len(dates) < 3 or n_boot <= 0:
        return {}
    rnd = Random(seed)
    out = defaultdict(list)
    for draw in range(n_boot):
        sample = []
        for k in range(len(dates)):
            d = rnd.choice(dates)
            for r in by_date[d]:
                rr = dict(r)
                rr["_boot_date"] = f"{d}#{draw}-{k}"
                sample.append(rr)
        fit = _fit(sample, horizon, controls, date_key="_boot_date")
        if not fit:
            continue
        for lab, coef in fit["bucket_coef"].items():
            out[lab].append(coef)
    cis = {}
    for lab, vals in out.items():
        if len(vals) < n_boot * 0.5:
            continue
        vals.sort()
        cis[lab] = [round(vals[int(0.025 * len(vals))], 4),
                    round(vals[int(0.975 * len(vals)) - 1], 4)]
    return cis


def run(db_path: Path, start: str = "2000-01-01", end: str = "2099-12-31",
        *, n_boot: int = 120) -> dict:
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    cols = {r[1] for r in conn.execute("PRAGMA table_info(screening_result)")}
    opt = [c for c in ("pe", "pb", "roe", "gross_margin", "net_margin",
                       "debt_ratio") if c in cols]
    extra = "".join(f", s.{c} AS {c}" for c in opt)
    missing_extra = "".join(f", NULL AS {c}" for c in
                            ("pe", "pb", "roe", "gross_margin", "net_margin",
                             "debt_ratio") if c not in opt)
    has_snap = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='stock_snapshot'"
    ).fetchone() is not None
    sector = "k.sector" if has_snap else "NULL"
    join = "LEFT JOIN stock_snapshot k ON s.code = k.code" if has_snap else ""
    rows = [dict(r) for r in conn.execute(
        f"SELECT s.run_id, s.run_date, s.code, s.score, s.market_cap, "
        f"{sector} AS sector, COALESCE(s.selected_for_ai,1) AS selected_for_ai"
        f"{extra}{missing_extra} "
        f"FROM screening_result s {join} WHERE s.run_date BETWEEN ? AND ? "
        f"ORDER BY s.run_date, s.code", (start, end))]
    prices, benches = study._load_prices(conn, [r["code"] for r in rows])
    conn.close()
    for r in rows:
        r.update(study._forward_excess(prices, benches, r["code"],
                                       r["run_date"], HORIZONS))
    rows = _rank_features(rows)
    out = {"db": str(db_path), "start": start, "end": end,
           "n_rows": len(rows), "models": {}}
    for model, controls in MODELS.items():
        out["models"][model] = {"controls": controls, "horizons": {}}
        for h in HORIZONS:
            fit = _fit(rows, h, controls)
            if not fit:
                out["models"][model]["horizons"][h] = None
                continue
            cis = _bootstrap(rows, h, controls, n_boot=n_boot) \
                if model in ("base", "value_quality") else {}
            out["models"][model]["horizons"][h] = {
                "n": fit["n"], "labels": fit["labels"],
                "bucket_coef": {k: round(v, 4)
                                for k, v in fit["bucket_coef"].items()},
                "bucket_ci95": cis,
                "control_coef": {k: round(v, 4)
                                 for k, v in fit["control_coef"].items()},
            }
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="H-004b 分档控制研究")
    ap.add_argument("--db", default=str(DEFAULT_DB))
    ap.add_argument("--start", default="2000-01-01")
    ap.add_argument("--end", default="2099-12-31")
    ap.add_argument("--boot", type=int, default=120)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    rep = run(Path(args.db), args.start, args.end, n_boot=args.boot)
    if args.json:
        print(json.dumps(rep, ensure_ascii=False, indent=2))
    else:
        for model, m in rep["models"].items():
            print(f"\n## {model} controls={m['controls']}")
            for h, v in m["horizons"].items():
                if not v:
                    print(f"  {h}d: no sample")
                    continue
                print(f"  {h}d n={v['n']} coef={v['bucket_coef']} "
                      f"ci95={v['bucket_ci95']} controls={v['control_coef']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
