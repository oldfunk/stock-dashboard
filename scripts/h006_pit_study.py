#!/usr/bin/env python3
"""H-006 Phase 2：预注册的 PIT 面板首轮实证（只读快照，2026-12-19）。

只读 `h006_pit_panel` 派生快照；不改业务库/策略/纸盘。检验：
- H-006a 小盘（剔除最小 10% 微盘壳）vs 大盘、size 控制回归；
- H-006b 深度回撤（dd_250d 最深 20%）vs 浅回撤，质量完好（quality_intact）子组；
- H-006c 小盘内质量+价值复合分位多空；
- H-006d 换手/成本/流动性/涨停-like 可执行性压力。

统计：Fama-MacBeth 横截面回归（日期聚类 bootstrap）与组合多空（按再平衡日
block bootstrap）；报告 95% CI 与 Bonferroni（3 个主假设）CI；样本内两半
（2016-2020 / 2021-2025）同号检查。由于快照仅含当前 active/st 股票（退市
缺失），任何结果只能是 shadow/inconclusive，不能据此 adopt 或改 S-BASE-v1。
"""
from __future__ import annotations

import argparse
import json
import math
import sqlite3
import statistics
from collections import defaultdict
from pathlib import Path
from random import Random

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SNAPSHOT_DIR = ROOT / "data" / "snapshots"
HORIZONS = (60, 120, 250)
PRIMARY_H = 250
N_BOOT = 500
SEED = 42
ALPHA_BONF = 0.05 / 3.0

CONTROLS_A = ("r_ep", "r_bp", "r_roe", "r_gross", "r_low_debt",
              "r_log_amount", "r_ret250", "r_dd_depth")
CONTROLS_B = ("r_size", "r_ep", "r_bp", "r_roe", "r_gross",
              "r_low_debt", "r_log_amount", "r_ret250")


def _finite(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) \
        and math.isfinite(float(v))


def _mean(vals):
    vals = [float(v) for v in vals if _finite(v)]
    return sum(vals) / len(vals) if vals else None


def _median(vals):
    vals = [float(v) for v in vals if _finite(v)]
    return statistics.median(vals) if vals else None


def _round(v, nd=6):
    if v is None or not _finite(v):
        return None
    return round(float(v), nd)


def _pct_ranks(values: list):
    """0..1 百分位（并列取平均位次；None 保持 None）。"""
    valid = sorted((float(v), i) for i, v in enumerate(values) if _finite(v))
    out = [None] * len(values)
    n = len(valid)
    if not n:
        return out
    i = 0
    while i < n:
        j = i
        while j + 1 < n and valid[j + 1][0] == valid[i][0]:
            j += 1
        rank = ((i + j) / 2.0) / (n - 1) if n > 1 else 0.5
        for k in range(i, j + 1):
            out[valid[k][1]] = rank
        i = j + 1
    return out


def _winsorize(values: list, lo=0.01, hi=0.99):
    valid = sorted(float(v) for v in values if _finite(v))
    out = [None] * len(values)
    if not valid:
        return out
    a = valid[int(lo * (len(valid) - 1))]
    b = valid[int(hi * (len(valid) - 1))]
    for i, v in enumerate(values):
        if _finite(v):
            out[i] = min(max(float(v), a), b)
    return out


def _quantile(sorted_vals, q):
    if not sorted_vals:
        return None
    i = int(q * (len(sorted_vals) - 1))
    i = min(max(i, 0), len(sorted_vals) - 1)
    return sorted_vals[i]


def _ci(draws, qlo=0.025, qhi=0.975):
    vals = sorted(d for d in draws if _finite(d))
    if len(vals) < 20:
        return None
    return [_round(_quantile(vals, qlo), 6), _round(_quantile(vals, qhi), 6)]


def _solve_ols(y, cols):
    k = len(cols)
    n = len(y)
    if k == 0 or n < k + 2:
        return None
    A = [[sum(a * b for a, b in zip(cols[i], cols[j])) for j in range(k)]
         for i in range(k)]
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


def _demean(vals):
    m = _mean(vals)
    return [v - m for v in vals]


def _load_snapshot(path: str | Path):
    p = Path(path)
    conn = sqlite3.connect(f"file:{p.as_posix()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        rows = [dict(r) for r in conn.execute(
            """SELECT rebalance_date, rebalance_year, code, name, sector,
                      is_st_current, market_cap, log_cap, ep, bp, fcf_yield,
                      roe, gross_margin, net_margin, debt_ratio, ocf_ni,
                      accruals, revenue_growth, profit_growth, roe_3y_avg,
                      roe_3y_std, intcov, ret_60d, ret_120d, ret_250d,
                      dd_250d, dd_750d, vol_120d, amount_60d,
                      log_amount_60d, bar_coverage_250d, entry_ret_raw,
                      entry_limit_like, fwd_ret_60, fwd_ret_120, fwd_ret_250
               FROM h006_panel_snapshot ORDER BY rebalance_date, code""")]
        bench = {(r["rebalance_date"], int(r["horizon"])): r["hs300_fwd_ret"]
                 for r in conn.execute(
                     "SELECT rebalance_date, horizon, hs300_fwd_ret "
                     "FROM h006_panel_benchmark")}
        meta = {}
        try:
            meta = {r["key"]: r["value"] for r in conn.execute(
                "SELECT key, value FROM h006_panel_meta")}
        except sqlite3.OperationalError:
            pass
        audit = {}
        try:
            row = conn.execute(
                "SELECT value_json FROM h006_panel_audit WHERE metric=?",
                ("audit",)).fetchone()
            if row:
                audit = json.loads(row[0] or "{}")
        except sqlite3.OperationalError:
            pass
        return rows, bench, meta, audit
    finally:
        conn.close()


def _prepare(rows: list[dict]) -> list[str]:
    by_date = defaultdict(list)
    for r in rows:
        by_date[r["rebalance_date"]].append(r)
    dates = sorted(by_date)
    for d in dates:
        g = by_date[d]
        maps = {
            "r_size": "log_cap", "r_ep": "ep", "r_bp": "bp",
            "r_fcf": "fcf_yield", "r_roe": "roe", "r_gross": "gross_margin",
            "r_net": "net_margin", "r_debt": "debt_ratio",
            "r_ocf_ni": "ocf_ni", "r_accruals": "accruals",
            "r_rev_growth": "revenue_growth", "r_prof_growth": "profit_growth",
            "r_log_amount": "log_amount_60d", "r_ret250": "ret_250d",
            "r_dd": "dd_250d", "r_vol": "vol_120d",
        }
        for key, col in maps.items():
            ranks = _pct_ranks([r.get(col) for r in g])
            for r, v in zip(g, ranks):
                r[key] = v
        for r in g:
            r["r_low_debt"] = (1.0 - r["r_debt"]) if r["r_debt"] is not None else None
            r["r_dd_depth"] = (1.0 - r["r_dd"]) if r["r_dd"] is not None else None
            comps = ("r_ep", "r_bp", "r_fcf", "r_roe", "r_gross",
                     "r_low_debt", "r_ocf_ni")
            r["qv_score"] = (sum(r[c] for c in comps) / len(comps)
                             if all(r[c] is not None for c in comps) else None)
            r["quality_intact"] = bool(
                all(_finite(r.get(k)) for k in
                    ("roe", "ocf_ni", "debt_ratio", "profit_growth"))
                and r["roe"] >= 8.0 and r["ocf_ni"] >= 0.7
                and r["debt_ratio"] <= 65.0 and r["profit_growth"] >= 0.0)
            r["micro_cap"] = bool(r["r_size"] is not None and r["r_size"] <= 0.10)
            r["small_ex_micro"] = bool(
                r["r_size"] is not None and 0.10 < r["r_size"] <= 0.40)
            r["small_all"] = bool(r["r_size"] is not None and r["r_size"] <= 0.30)
            r["large"] = bool(r["r_size"] is not None and r["r_size"] >= 0.70)
            r["deep_dd"] = bool(
                r["r_dd_depth"] is not None and r["r_dd_depth"] >= 0.80)
            r["shallow_dd"] = bool(
                r["r_dd_depth"] is not None and r["r_dd_depth"] <= 0.20)
            r["r_qv_small"] = None
    # 小盘内高/低质量价值复合分位：平均分位易集中在 0.5 附近，需在小盘内再分位。
    for d in dates:
        g = by_date[d]
        small = [r for r in g if r["small_ex_micro"]]
        ranks = _pct_ranks([r.get("qv_score") for r in small])
        for r, v in zip(small, ranks):
            r["r_qv_small"] = v
        for r in g:
            r["qv_top"] = bool(r["r_qv_small"] is not None
                               and r["r_qv_small"] >= 0.80)
            r["qv_bottom"] = bool(r["r_qv_small"] is not None
                                  and r["r_qv_small"] <= 0.20)
        for h in HORIZONS:
            wr = _winsorize([r.get(f"fwd_ret_{h}") for r in g])
            for r, v in zip(g, wr):
                r[f"w_fwd_{h}"] = v
    return dates


def _port_diff(rows, dates, pred_a, pred_b, horizon, bench,
               n_boot=N_BOOT, seed=SEED):
    by_date = defaultdict(list)
    for r in rows:
        by_date[r["rebalance_date"]].append(r)
    per = []
    for d in dates:
        g = by_date[d]
        a = [r for r in g if pred_a(r) and _finite(r.get(f"fwd_ret_{horizon}"))]
        b = [r for r in g if pred_b(r) and _finite(r.get(f"fwd_ret_{horizon}"))]
        if len(a) < 5 or len(b) < 5:
            continue
        va = [r[f"fwd_ret_{horizon}"] for r in a]
        vb = [r[f"fwd_ret_{horizon}"] for r in b]
        bm = bench.get((d, horizon))
        ma, mb = _mean(va), _mean(vb)
        per.append({
            "date": d, "year": int(d[:4]), "diff": ma - mb,
            "n_a": len(a), "n_b": len(b),
            "a_mean": ma, "b_mean": mb,
            "a_excess": (ma - bm) if bm is not None else None,
            "b_excess": (mb - bm) if bm is not None else None,
            "a_codes": {r["code"] for r in a},
            "b_codes": {r["code"] for r in b},
            "a_limit_share": _mean([1.0 if r.get("entry_limit_like") else 0.0
                                    for r in a]),
            "b_limit_share": _mean([1.0 if r.get("entry_limit_like") else 0.0
                                    for r in b]),
            "a_amount_median": _median([r.get("amount_60d") for r in a]),
            "b_amount_median": _median([r.get("amount_60d") for r in b]),
        })
    if not per:
        return {"diff": None, "ci95": None, "ci_bonf": None, "n_dates": 0,
                "by_date": [], "halves": None, "turnover_long": None,
                "turnover_short": None, "avg_n_long": None, "avg_n_short": None}
    diffs = [p["diff"] for p in per]
    rnd = Random(seed)
    draws = []
    for _ in range(n_boot):
        sample = [rnd.choice(per) for _ in per]
        draws.append(_mean([p["diff"] for p in sample]))
    h1 = [p["diff"] for p in per if p["year"] <= 2020]
    h2 = [p["diff"] for p in per if p["year"] >= 2021]

    def _turn(key):
        vals = []
        for i in range(1, len(per)):
            prev, cur = per[i - 1][key], per[i][key]
            if prev:
                vals.append(1.0 - len(prev & cur) / max(len(prev), 1))
        return _mean(vals)

    return {
        "diff": _round(_mean(diffs), 6),
        "ci95": _ci(draws),
        "ci_bonf": _ci(draws, ALPHA_BONF / 2, 1 - ALPHA_BONF / 2),
        "n_dates": len(per),
        "avg_n_long": _round(_mean([p["n_a"] for p in per]), 2),
        "avg_n_short": _round(_mean([p["n_b"] for p in per]), 2),
        "a_mean_excess_vs_hs300": _round(_mean([p["a_excess"] for p in per]), 6),
        "b_mean_excess_vs_hs300": _round(_mean([p["b_excess"] for p in per]), 6),
        "halves": {
            "2016_2020": _round(_mean(h1), 6) if h1 else None,
            "2021_2025": _round(_mean(h2), 6) if h2 else None,
        },
        "turnover_long": _round(_turn("a_codes"), 4),
        "turnover_short": _round(_turn("b_codes"), 4),
        "avg_limit_like_long": _round(_mean([p["a_limit_share"] for p in per]), 4),
        "avg_limit_like_short": _round(_mean([p["b_limit_share"] for p in per]), 4),
        "median_amount_long": _median([p["a_amount_median"] for p in per]),
        "median_amount_short": _median([p["b_amount_median"] for p in per]),
        "by_date": [{"date": p["date"], "diff": _round(p["diff"], 6),
                     "n_a": p["n_a"], "n_b": p["n_b"]} for p in per],
    }


def _fama_macbeth(rows, dates, outcome_key, target, controls, *,
                  row_filter=None, n_boot=N_BOOT, seed=SEED):
    by_date = defaultdict(list)
    for r in rows:
        if row_filter is None or row_filter(r):
            by_date[r["rebalance_date"]].append(r)
    per = []
    for d in dates:
        g = [r for r in by_date[d]
             if _finite(r.get(outcome_key)) and _finite(r.get(target))
             and all(_finite(r.get(c)) for c in controls)]
        if len(g) < 30:
            continue
        y = _demean([float(r[outcome_key]) for r in g])
        cols = [_demean([float(r[target]) for r in g])]
        cols += [_demean([float(r[c]) for r in g]) for c in controls]
        beta = _solve_ols(y, cols)
        if beta is not None and all(_finite(b) for b in beta):
            per.append((d, int(d[:4]), beta, len(g)))
    if len(per) < 3:
        return {"coef": None, "ci95": None, "ci_bonf": None,
                "n_dates": len(per), "n_obs": sum(p[3] for p in per),
                "halves": None}
    coefs = [p[2][0] for p in per]
    rnd = Random(seed)
    draws = []
    for _ in range(n_boot):
        sample = [rnd.choice(per) for _ in per]
        draws.append(_mean([p[2][0] for p in sample]))
    h1 = [p[2][0] for p in per if p[1] <= 2020]
    h2 = [p[2][0] for p in per if p[1] >= 2021]
    names = [target] + list(controls)
    return {
        "coef": _round(_mean(coefs), 6),
        "ci95": _ci(draws),
        "ci_bonf": _ci(draws, ALPHA_BONF / 2, 1 - ALPHA_BONF / 2),
        "n_dates": len(per),
        "n_obs": sum(p[3] for p in per),
        "coefs_avg_controls": {
            name: _round(_mean([p[2][i] for p in per]), 6)
            for i, name in enumerate(names) if i > 0
        },
        "halves": {
            "2016_2020": _round(_mean(h1), 6) if h1 else None,
            "2021_2025": _round(_mean(h2), 6) if h2 else None,
        },
    }


def _cost_view(port):
    diff = port.get("diff")
    tl = port.get("turnover_long")
    ts = port.get("turnover_short")
    if diff is None or tl is None or ts is None:
        return None
    return {
        "gross_diff": diff,
        "turnover_long": tl, "turnover_short": ts,
        "net_base_15bp": _round(diff - 0.0015 * (tl + ts), 6),
        "net_stress_30bp": _round(diff - 0.0030 * (tl + ts), 6),
        "avg_limit_like_long": port.get("avg_limit_like_long"),
        "avg_limit_like_short": port.get("avg_limit_like_short"),
        "median_amount_long": port.get("median_amount_long"),
        "median_amount_short": port.get("median_amount_short"),
    }


def _verdict(port, cost):
    lo_hi = port.get("ci_bonf")
    diff = port.get("diff")
    if diff is None or lo_hi is None:
        return "inconclusive_insufficient_sample"
    lo, hi = lo_hi
    if hi < 0:
        return "rejected_opposite_direction"
    halves = port.get("halves") or {}
    h1, h2 = halves.get("2016_2020"), halves.get("2021_2025")
    same_pos = (h1 is not None and h2 is not None and h1 > 0 and h2 > 0)
    if lo > 0 and same_pos:
        if cost and cost.get("net_base_15bp") is not None \
                and cost.get("net_stress_30bp") is not None \
                and cost["net_base_15bp"] > 0 and cost["net_stress_30bp"] > 0:
            return "shadow_candidate_survivorship_biased"
        return "inconclusive_cost_or_robustness"
    return "inconclusive"


def run_study(snapshot_path: str | Path, n_boot: int = N_BOOT,
              seed: int = SEED) -> dict:
    rows, bench, meta, audit = _load_snapshot(snapshot_path)
    dates = _prepare(rows)
    by_date = defaultdict(list)
    for r in rows:
        by_date[r["rebalance_date"]].append(r)
    cohorts = []
    for d in dates:
        g = by_date[d]
        cohorts.append({
            "date": d, "n": len(g),
            "annual": sum(1 for r in g if r.get("roe") is not None),
            "market_cap": sum(1 for r in g if r.get("market_cap") is not None),
            "fwd_250": sum(1 for r in g if _finite(r.get("fwd_ret_250"))),
            "qv_complete": sum(1 for r in g if r.get("qv_score") is not None),
            "quality_intact": sum(1 for r in g if r.get("quality_intact")),
        })

    res_a = {"portfolio": {}, "regression": {}}
    res_b = {"portfolio": {}, "secondary_deep_quality": {}, "regression": {}}
    res_c = {"portfolio": {}}
    for h in HORIZONS:
        res_a["portfolio"][str(h)] = _port_diff(
            rows, dates, lambda r: r["small_ex_micro"], lambda r: r["large"],
            h, bench, n_boot=n_boot, seed=seed)
        res_a["portfolio"][f"{h}_all_small_vs_large"] = _port_diff(
            rows, dates, lambda r: r["small_all"], lambda r: r["large"],
            h, bench, n_boot=n_boot, seed=seed)
        res_a["regression"][str(h)] = _fama_macbeth(
            rows, dates, f"w_fwd_{h}", "r_size", CONTROLS_A,
            n_boot=n_boot, seed=seed)
        res_b["portfolio"][str(h)] = _port_diff(
            rows, dates, lambda r: r["deep_dd"], lambda r: r["shallow_dd"],
            h, bench, n_boot=n_boot, seed=seed)
        res_b["secondary_deep_quality"][str(h)] = _port_diff(
            rows, dates,
            lambda r: r["deep_dd"] and r["quality_intact"],
            lambda r: (not r["deep_dd"]) and r["quality_intact"],
            h, bench, n_boot=n_boot, seed=seed)
        res_b["regression"][str(h)] = _fama_macbeth(
            rows, dates, f"w_fwd_{h}", "r_dd_depth", CONTROLS_B,
            n_boot=n_boot, seed=seed)
        res_c["portfolio"][str(h)] = _port_diff(
            rows, dates, lambda r: r["qv_top"], lambda r: r["qv_bottom"],
            h, bench, n_boot=n_boot, seed=seed)
    res_c["regression"] = {}
    for h in HORIZONS:
        res_c["regression"][str(h)] = _fama_macbeth(
            rows, dates, f"w_fwd_{h}", "r_qv_small",
            ("r_size", "r_log_amount", "r_ret250", "r_dd_depth"),
            row_filter=lambda r: r["small_ex_micro"],
            n_boot=n_boot, seed=seed)

    costs = {}
    verdicts = {}
    for key, res in (("H-006a", res_a), ("H-006b", res_b), ("H-006c", res_c)):
        p = res["portfolio"][str(PRIMARY_H)]
        c = _cost_view(p)
        costs[key] = c
        verdicts[key] = _verdict(p, c)

    return {
        "study": "H-006 Phase 2 first-pass PIT panel study",
        "prereg": {
            "primary_horizon": PRIMARY_H,
            "horizons": list(HORIZONS),
            "bonferroni_alpha": ALPHA_BONF,
            "sample": "2016-2025 June-first-trading-day cohorts; active codes with kline; annual report notice_date<=asof; fail-closed missing outcomes",
            "sources": "derived h006_pit_panel snapshot only",
        },
        "snapshot": {
            "path": str(snapshot_path),
            "meta": meta,
            "n_rows": len(rows),
            "n_dates": len(dates),
            "dates": dates,
            "survivorship_bias": meta.get("survivorship_bias") == "1",
            "audit_delisted_in_db": meta.get("delisted_codes_in_db"),
        },
        "cohorts": cohorts,
        "results": {
            "H-006a": res_a,
            "H-006b": res_b,
            "H-006c": res_c,
            "H-006d": {"cost_assumptions": {"one_way_bps": [15, 30],
                                            "formula": "gross_ls - one_way*(turnover_long+turnover_short)"},
                       "by_hypothesis": costs},
        },
        "verdicts_250d": verdicts,
        "decision": {
            "phase2": "shadow_or_inconclusive_only",
            "adopt_allowed": False,
            "reason": "快照不含退市样本（survivorship bias；instrument.delist_date=0）；按预注册只能 shadow/inconclusive，不改 S-BASE-v1；需补齐退市/PIT 行业/ST 后再复核。",
        },
    }


def _fmt_pct(v):
    return f"{v * 100:+.2f}%" if _finite(v) else "NA"


def _human(rep: dict) -> str:
    lines = ["# H-006 Phase 2 first-pass PIT study", ""]
    snap = rep["snapshot"]
    lines.append(f"snapshot={snap['path']} rows={snap['n_rows']} dates={snap['n_dates']} "
                 f"survivorship_bias={snap['survivorship_bias']} "
                 f"delisted_in_db={snap['audit_delisted_in_db']}")
    lines.append("")
    for key in ("H-006a", "H-006b", "H-006c"):
        p = rep["results"][key]["portfolio"]["250"]
        lines.append(
            f"- {key} 250d LS={_fmt_pct(p.get('diff'))} CI95={p.get('ci95')} "
            f"CIbonf={p.get('ci_bonf')} halves={p.get('halves')} "
            f"turnover=({p.get('turnover_long')},{p.get('turnover_short')}) "
            f"verdict={rep['verdicts_250d'][key]}")
    lines.append("")
    for key, c in rep["results"]["H-006d"]["by_hypothesis"].items():
        if c:
            lines.append(f"- {key} cost: gross={_fmt_pct(c['gross_diff'])} "
                         f"net15bp={_fmt_pct(c['net_base_15bp'])} "
                         f"net30bp={_fmt_pct(c['net_stress_30bp'])} "
                         f"limit_like=({c['avg_limit_like_long']},{c['avg_limit_like_short']})")
    lines.append("")
    lines.append(f"decision: {rep['decision']['phase2']} (adopt_allowed={rep['decision']['adopt_allowed']})")
    return "\n".join(lines)


def _default_snapshot() -> Path | None:
    files = sorted(DEFAULT_SNAPSHOT_DIR.glob("h006-pit-*.db"))
    return files[-1] if files else None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="H-006 Phase 2 PIT 面板研究")
    ap.add_argument("--snapshot", default="")
    ap.add_argument("--boot", type=int, default=N_BOOT)
    ap.add_argument("--seed", type=int, default=SEED)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    sp = args.snapshot or _default_snapshot()
    if not sp:
        raise SystemExit("未找到 h006-pit-*.db 快照；先运行 scripts/h006_pit_panel.py")
    rep = run_study(sp, n_boot=args.boot, seed=args.seed)
    if args.json:
        print(json.dumps(rep, ensure_ascii=False, indent=2))
    else:
        print(_human(rep))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
