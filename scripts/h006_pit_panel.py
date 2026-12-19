#!/usr/bin/env python3
"""H-006 Phase 1：PIT 全市场年度快照面板与不可变派生快照（2026-12-19）。

输入：只读生产库（或合成库）的 `kline_daily`、`financial_history`（年报）、
`benchmark_daily`、`stock_snapshot`、`instrument`。

规则（fail-closed，不插值、不用未来信息）：
- 再平衡日：每年 6 月首个交易日（年报披露截止 4/30 后；延迟披露按 notice_date 排除）；
- 年报 PIT：`report_type='A'`、`report_date < 再平衡日`、`notice_date` 合法且
  `report_date <= notice_date <= 再平衡日`；同报告期多次披露取 asof 前最后版本；
- 市值/估值：`price_raw * shares`，`shares` 用 kline_daily 当日历史股本（不用
  financial_history.total_shares——它是当前股本回填历史，非 PIT）；缺失保持 NULL；
- 前瞻收益：entry=再平衡日 close_adj，exit=交易日历第 h 个交易日 close_adj；
  目标日无 bar/无有效价格 → NULL（不拿下一日冒充）；
- 快照：写新的 SQLite 派生库 + manifest.json（sha256/行数/参数/审计），不写业务库。

用法：
  python scripts/h006_pit_panel.py --db data/db/stock_dashboard.db \
    --out-dir data/snapshots
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import sqlite3
import statistics
import sys
from bisect import bisect_left
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

DEFAULT_DB = ROOT / "data" / "db" / "stock_dashboard.db"
DEFAULT_OUT = ROOT / "data" / "snapshots"
DEFAULT_YEARS = tuple(range(2016, 2026))
HORIZONS = (60, 120, 250)
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _is_date(text) -> bool:
    if not isinstance(text, str) or not _DATE_RE.match(text):
        return False
    try:
        datetime.strptime(text, "%Y-%m-%d")
        return True
    except ValueError:
        return False


def _finite(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) \
        and math.isfinite(float(value))


def _f(value):
    if value is None or value == "None" or value == "":
        return None
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def _round(v, nd=6):
    if v is None or not _finite(v):
        return None
    return round(float(v), nd)


def _pct(n: int, d: int):
    return round(100.0 * n / d, 2) if d else None


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _first_june_dates(cal: list[str], years) -> dict[int, str]:
    out = {}
    for y in years:
        prefix = f"{y:04d}-06-"
        for d in cal:
            if d.startswith(prefix):
                out[int(y)] = d
                break
    return out


def _load_annual(conn: sqlite3.Connection, start: str, end: str) -> dict:
    rows = conn.execute(
        """SELECT stock_code, report_date, notice_date,
                  roe, gross_margin, net_margin, ocf_per_share, debt_ratio,
                  revenue_growth, profit_growth, net_profit, interest_coverage,
                  fcf, roic, eps, total_assets, total_equity,
                  net_operate_cashflow, capex
           FROM financial_history
           WHERE report_type = 'A' AND report_date >= ? AND report_date <= ?
           ORDER BY stock_code, report_date, notice_date""", (start, end))
    by_code = defaultdict(list)
    for r in rows:
        code, rd, nd = r[0], r[1], r[2]
        if not _is_date(rd) or not _is_date(nd):
            continue
        if not (rd <= nd <= end):
            continue
        by_code[code].append({
            "report_date": rd, "notice_date": nd,
            "roe": _f(r[3]), "gross_margin": _f(r[4]),
            "net_margin": _f(r[5]), "ocf_per_share": _f(r[6]),
            "debt_ratio": _f(r[7]), "revenue_growth": _f(r[8]),
            "profit_growth": _f(r[9]), "net_profit": _f(r[10]),
            "interest_coverage": _f(r[11]), "fcf": _f(r[12]),
            "roic": _f(r[13]), "eps": _f(r[14]),
            "total_assets": _f(r[15]), "total_equity": _f(r[16]),
            "net_operate_cashflow": _f(r[17]), "capex": _f(r[18]),
        })
    return by_code


def _annual_asof(rows: list[dict], asof: str) -> dict | None:
    """返回 asof 时点可见的最新年报及用于 3 年 ROE 的历史年报列表。"""
    if not rows:
        return None
    visible = {}
    for r in rows:
        if r["notice_date"] <= asof and r["report_date"] < asof:
            visible[r["report_date"]] = r
    if not visible:
        return None
    ordered = [visible[d] for d in sorted(visible)]
    return {"latest": ordered[-1], "history": ordered}


def _window_return(arr: list, idx: int, back: int):
    j = idx - back
    if j < 0 or idx >= len(arr):
        return None
    a, b = arr[j], arr[idx]
    if a is None or b is None or a <= 0 or b <= 0:
        return None
    return b / a - 1.0


def _drawdown(arr: list, idx: int, window: int, min_obs: int):
    start = max(0, idx - window + 1)
    vals = [v for v in arr[start:idx + 1] if v is not None and v > 0]
    if len(vals) < min_obs:
        return None
    mx = max(vals)
    cur = arr[idx]
    if cur is None or cur <= 0 or mx <= 0:
        return None
    return cur / mx - 1.0


def _volatility(adj: list, idx: int, window: int, min_obs: int):
    start = max(1, idx - window + 1)
    rets = []
    for i in range(start, idx + 1):
        a, b = adj[i - 1], adj[i]
        if a is None or b is None or a <= 0 or b <= 0:
            continue
        rets.append(b / a - 1.0)
    if len(rets) < min_obs:
        return None
    try:
        return statistics.pstdev(rets) * math.sqrt(252.0)
    except statistics.StatisticsError:
        return None


def _mean(vals):
    vals = [v for v in vals if _finite(v)]
    return sum(vals) / len(vals) if vals else None


def _forward_returns(code_dates, code_adj, reb_date, cal, cal_idx,
                     horizons, target_dates):
    idx = bisect_left(code_dates, reb_date)
    if idx >= len(code_dates) or code_dates[idx] != reb_date:
        return {}, None
    entry = code_adj[idx]
    if entry is None or entry <= 0:
        return {}, idx
    out = {}
    for h in horizons:
        td = target_dates.get(h)
        if td is None:
            out[h] = None
            continue
        j = bisect_left(code_dates, td)
        if j >= len(code_dates) or code_dates[j] != td:
            out[h] = None
            continue
        px = code_adj[j]
        out[h] = (px / entry - 1.0) if (px is not None and px > 0) else None
    return out, idx


def _write_panel_db(out_path: Path, rows: list[dict], universe: list[dict],
                    meta: list[tuple[str, str]]) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if out_path.exists():
        out_path.unlink()
    conn = sqlite3.connect(str(out_path))
    try:
        conn.executescript("""
            CREATE TABLE h006_panel_meta (
                key TEXT PRIMARY KEY, value TEXT
            );
            CREATE TABLE h006_panel_universe (
                code TEXT PRIMARY KEY, name TEXT, sector TEXT,
                is_st_current INTEGER, status TEXT, has_kline INTEGER
            );
            CREATE TABLE h006_panel_snapshot (
                rebalance_date TEXT NOT NULL,
                rebalance_year INTEGER NOT NULL,
                code TEXT NOT NULL,
                name TEXT, sector TEXT, is_st_current INTEGER,
                report_date TEXT, notice_date TEXT,
                price_raw REAL, shares REAL, market_cap REAL, log_cap REAL,
                eps REAL, ep REAL, total_equity REAL, bp REAL,
                fcf REAL, fcf_yield REAL,
                roe REAL, gross_margin REAL, net_margin REAL, debt_ratio REAL,
                ocf_ni REAL, accruals REAL, revenue_growth REAL,
                profit_growth REAL, roe_3y_avg REAL, roe_3y_std REAL,
                intcov REAL,
                ret_60d REAL, ret_120d REAL, ret_250d REAL,
                dd_250d REAL, dd_750d REAL, vol_120d REAL,
                amount_60d REAL, log_amount_60d REAL,
                bar_coverage_250d REAL,
                entry_ret_raw REAL, entry_limit_like INTEGER,
                fwd_ret_60 REAL, fwd_ret_120 REAL, fwd_ret_250 REAL,
                PRIMARY KEY (rebalance_date, code)
            );
            CREATE TABLE h006_panel_benchmark (
                rebalance_date TEXT NOT NULL,
                horizon INTEGER NOT NULL,
                hs300_fwd_ret REAL,
                PRIMARY KEY (rebalance_date, horizon)
            );
            CREATE TABLE h006_panel_audit (
                metric TEXT PRIMARY KEY, value_json TEXT NOT NULL
            );
            CREATE INDEX idx_h006_panel_code ON h006_panel_snapshot(code);
            CREATE INDEX idx_h006_panel_year ON h006_panel_snapshot(rebalance_year);
        """)
        cols = [
            "rebalance_date", "rebalance_year", "code", "name", "sector",
            "is_st_current", "report_date", "notice_date", "price_raw",
            "shares", "market_cap", "log_cap", "eps", "ep", "total_equity",
            "bp", "fcf", "fcf_yield", "roe", "gross_margin", "net_margin",
            "debt_ratio", "ocf_ni", "accruals", "revenue_growth",
            "profit_growth", "roe_3y_avg", "roe_3y_std", "intcov",
            "ret_60d", "ret_120d", "ret_250d", "dd_250d", "dd_750d",
            "vol_120d", "amount_60d", "log_amount_60d", "bar_coverage_250d",
            "entry_ret_raw", "entry_limit_like",
            "fwd_ret_60", "fwd_ret_120", "fwd_ret_250",
        ]
        sql = f"INSERT INTO h006_panel_snapshot ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})"
        conn.executemany(sql, [[r.get(c) for c in cols] for r in rows])
        conn.executemany(
            "INSERT INTO h006_panel_universe VALUES (?,?,?,?,?,?)",
            [(u["code"], u.get("name"), u.get("sector"), u.get("is_st_current"),
              u.get("status"), u.get("has_kline")) for u in universe])
        conn.executemany("INSERT INTO h006_panel_meta VALUES (?,?)", meta)
        conn.commit()
    finally:
        conn.close()


def build_panel(db_path: str | Path = DEFAULT_DB,
                out_dir: str | Path = DEFAULT_OUT,
                snapshot_id: str | None = None,
                years=DEFAULT_YEARS,
                horizons=HORIZONS) -> dict:
    db_path = Path(db_path)
    out_dir = Path(out_dir)
    years = tuple(sorted(int(y) for y in years))
    if not years:
        raise ValueError("years 不能为空")
    horizons = tuple(int(h) for h in horizons)
    if not horizons or any(h <= 0 for h in horizons):
        raise ValueError("horizons 必须为正整数")
    snapshot_id = snapshot_id or ("h006-pit-" + datetime.now().strftime("%Y%m%dT%H%M%S"))
    out_path = out_dir / f"{snapshot_id}.db"
    if out_path.exists():
        raise FileExistsError(f"快照已存在（不覆盖）: {out_path}")

    conn = sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        min_year = min(years)
        # 需要 250 日回看 + 2013 年前年报（3 年 ROE 均值）→ 从 y-2 开始加载价格。
        price_start = f"{min_year - 2}-01-01"
        cal = [r[0] for r in conn.execute(
            "SELECT DISTINCT trade_date FROM kline_daily "
            "WHERE trade_date >= ? ORDER BY trade_date", (price_start,))]
        if not cal:
            raise ValueError("kline_daily 无可用交易日")
        cal_idx = {d: i for i, d in enumerate(cal)}
        rebs = _first_june_dates(cal, years)
        missing_years = [y for y in years if y not in rebs]
        if missing_years:
            raise ValueError(f"缺 6 月交易日: {missing_years}")
        target_dates = {}
        for y, rd in rebs.items():
            j = cal_idx[rd]
            target_dates[rd] = {
                h: (cal[j + h] if j + h < len(cal) else None) for h in horizons
            }

        annual = _load_annual(conn, f"{min_year - 4}-01-01", cal[-1])
        snap = {r["code"]: dict(r) for r in conn.execute(
            "SELECT code, name, sector, is_st FROM stock_snapshot")}
        inst = {}
        if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='instrument'").fetchone():
            for r in conn.execute("SELECT symbol, status, delist_date FROM instrument"):
                inst[r["symbol"]] = dict(r)
        delisted_in_db = sum(1 for v in inst.values() if v.get("delist_date"))

        # 基准（sh000300）前瞻收益
        bm = {}
        try:
            for r in conn.execute(
                    "SELECT trade_date, close FROM benchmark_daily "
                    "WHERE code='sh000300' ORDER BY trade_date"):
                bm[r["trade_date"]] = _f(r["close"])
        except sqlite3.OperationalError:
            bm = {}

        bench_rows = []
        for y, rd in sorted(rebs.items()):
            for h in horizons:
                td = target_dates[rd].get(h)
                a, b = bm.get(rd), bm.get(td) if td else None
                ret = (b / a - 1.0) if (a and b and a > 0 and b > 0) else None
                bench_rows.append((rd, h, _round(ret, 8)))

        rows: list[dict] = []
        universe_map = {}
        # 读取全市场日线，按 code 流式分组，避免 12M 行一次性进内存。
        cur = conn.execute(
            """SELECT code, trade_date, close, close_raw, close_adj, shares, amount
               FROM kline_daily WHERE trade_date >= ? AND trade_date <= ?
               ORDER BY code, trade_date""", (price_start, cal[-1]))
        current_code = None
        dates, close_raws, adj, shares, amounts = [], [], [], [], []

        def _flush(code, ds, raws, adjs, shs, amts):
            if not code or not ds:
                return
            # universe metadata（记录是否在 kline 有数据）
            meta = snap.get(code, {})
            universe_map[code] = {
                "code": code, "name": meta.get("name"),
                "sector": meta.get("sector"),
                "is_st_current": int(meta.get("is_st") or 0),
                "status": (inst.get(code) or {}).get("status"),
                "has_kline": 1,
            }
            for y, rd in sorted(rebs.items()):
                ri = cal_idx[rd]
                fwds, idx = _forward_returns(ds, adjs, rd, cal, cal_idx,
                                             horizons, target_dates[rd])
                if idx is None:
                    continue
                raw = raws[idx]
                if raw is None or raw <= 0:
                    continue
                sh = shs[idx]
                mc = (raw * sh) if (sh is not None and sh > 0) else None
                log_cap = math.log(mc) if mc and mc > 0 else None
                ann = _annual_asof(annual.get(code, []), rd)
                rep = ann["latest"] if ann else None
                hist = ann["history"] if ann else []
                eps = rep.get("eps") if rep else None
                te = rep.get("total_equity") if rep else None
                fcf = rep.get("fcf") if rep else None
                np = rep.get("net_profit") if rep else None
                nocf = rep.get("net_operate_cashflow") if rep else None
                ta = rep.get("total_assets") if rep else None
                roe_vals = [r["roe"] for r in hist[-3:] if _finite(r.get("roe"))]
                roe_avg = statistics.mean(roe_vals) if len(roe_vals) >= 2 else None
                roe_std = statistics.pstdev(roe_vals) if len(roe_vals) >= 2 else None
                ocf_ni = (nocf / np) if (nocf is not None and np is not None
                                         and np > 0) else None
                accruals = ((np - nocf) / ta) if (
                    np is not None and nocf is not None and ta is not None
                    and ta > 0) else None
                start_cal = max(0, ri - 249)
                denom = ri - start_cal + 1
                lo = bisect_left(ds, cal[start_cal])
                # ds 升序且 ds[idx]==rd；区间内 bar 数即 idx-lo+1（避免 O(250) 扫描）。
                cov = idx - lo + 1
                amt60 = _mean(amts[max(0, idx - 59):idx + 1]) if idx >= 59 else None
                entry_ret = None
                if idx > 0 and raws[idx - 1] and raws[idx - 1] > 0 and raw > 0:
                    entry_ret = raw / raws[idx - 1] - 1.0
                # 涨停近似：10% 主板 / 20% 创业科创 / 30% 北交所；仅标记不下结论。
                limit_pct = 0.30 if code.startswith(("8", "4", "92")) else (
                    0.20 if code.startswith(("300", "301", "688")) else 0.10)
                limit_like = (1 if entry_ret is not None
                              and abs(entry_ret) >= limit_pct * 0.98 else 0)
                row = {
                    "rebalance_date": rd, "rebalance_year": y, "code": code,
                    "name": meta.get("name"), "sector": meta.get("sector"),
                    "is_st_current": int(meta.get("is_st") or 0),
                    "report_date": rep.get("report_date") if rep else None,
                    "notice_date": rep.get("notice_date") if rep else None,
                    "price_raw": _round(raw, 6),
                    "shares": _round(sh, 2) if sh else None,
                    "market_cap": _round(mc, 2),
                    "log_cap": _round(log_cap, 6),
                    "eps": _round(eps, 6),
                    "ep": _round(eps / raw, 8) if (eps is not None and raw > 0) else None,
                    "total_equity": _round(te, 2),
                    "bp": _round(te / mc, 8) if (te is not None and mc and mc > 0) else None,
                    "fcf": _round(fcf, 2),
                    "fcf_yield": _round(fcf / mc, 8) if (fcf is not None and mc and mc > 0) else None,
                    "roe": _round(rep.get("roe") if rep else None, 4),
                    "gross_margin": _round(rep.get("gross_margin") if rep else None, 4),
                    "net_margin": _round(rep.get("net_margin") if rep else None, 4),
                    "debt_ratio": _round(rep.get("debt_ratio") if rep else None, 4),
                    "ocf_ni": _round(ocf_ni, 6),
                    "accruals": _round(accruals, 6),
                    "revenue_growth": _round(rep.get("revenue_growth") if rep else None, 4),
                    "profit_growth": _round(rep.get("profit_growth") if rep else None, 4),
                    "roe_3y_avg": _round(roe_avg, 4),
                    "roe_3y_std": _round(roe_std, 4),
                    "intcov": _round(rep.get("interest_coverage") if rep else None, 4),
                    "ret_60d": _round(_window_return(adjs, idx, 60), 6),
                    "ret_120d": _round(_window_return(adjs, idx, 120), 6),
                    "ret_250d": _round(_window_return(adjs, idx, 250), 6),
                    "dd_250d": _round(_drawdown(adjs, idx, 250, 120), 6),
                    "dd_750d": _round(_drawdown(adjs, idx, 750, 250), 6),
                    "vol_120d": _round(_volatility(adjs, idx, 120, 60), 6),
                    "amount_60d": _round(amt60, 2),
                    "log_amount_60d": _round(math.log(max(amt60, 1.0)), 6)
                    if amt60 is not None else None,
                    "bar_coverage_250d": _round(cov / denom if denom else None, 4),
                    "entry_ret_raw": _round(entry_ret, 6),
                    "entry_limit_like": limit_like,
                }
                for h in horizons:
                    row[f"fwd_ret_{h}"] = _round(fwds.get(h), 8)
                rows.append(row)

        for r in cur:
            code, d = r[0], r[1]
            if code != current_code:
                _flush(current_code, dates, close_raws, adj, shares, amounts)
                current_code = code
                dates, close_raws, adj, shares, amounts = [], [], [], [], []
            dates.append(d)
            cr = _f(r[3])
            if cr is None or cr <= 0:
                cr = _f(r[2])
            close_raws.append(cr)
            adj.append(_f(r[4]))
            shares.append(_f(r[5]))
            amounts.append(_f(r[6]))
        _flush(current_code, dates, close_raws, adj, shares, amounts)

        # universe 表包含 stock_snapshot 全部（含无 kline 记录者）
        universe = []
        for code, meta in snap.items():
            universe.append({
                "code": code, "name": meta.get("name"),
                "sector": meta.get("sector"),
                "is_st_current": int(meta.get("is_st") or 0),
                "status": (inst.get(code) or {}).get("status"),
                "has_kline": 1 if code in universe_map else 0,
            })

        # 审计指标
        total = len(rows)
        by_year = {}
        for y in years:
            yr = [r for r in rows if r["rebalance_year"] == y]
            by_year[str(y)] = {
                "rebalance_date": rebs[y],
                "rows": len(yr),
                "stocks_with_annual": sum(1 for r in yr if r.get("report_date")),
                "stocks_with_market_cap": sum(1 for r in yr if r.get("market_cap") is not None),
                **{f"fwd_{h}": sum(1 for r in yr if r.get(f"fwd_ret_{h}") is not None)
                   for h in horizons},
            }
        coverage = {}
        numeric_fields = [
            "market_cap", "log_cap", "ep", "bp", "fcf_yield", "roe",
            "gross_margin", "net_margin", "debt_ratio", "ocf_ni", "accruals",
            "roe_3y_avg", "ret_60d", "ret_250d", "dd_250d", "dd_750d",
            "vol_120d", "amount_60d", "entry_ret_raw",
        ] + [f"fwd_ret_{h}" for h in horizons]
        for f in numeric_fields:
            coverage[f] = {
                "n": sum(1 for r in rows if r.get(f) is not None),
                "pct": _pct(sum(1 for r in rows if r.get(f) is not None), total),
            }
        sector_counts = Counter(r.get("sector") or "未知" for r in rows)
        audit = {
            "snapshot_id": snapshot_id,
            "created_at": datetime.now().isoformat(timespec="seconds"),
            "years": list(years),
            "horizons": list(horizons),
            "rebalance_dates": {str(y): rebs[y] for y in years},
            "source": {
                "db": str(db_path), "price_start": price_start,
                "rows_in_panel": total,
                "universe_codes": len(universe),
                "delisted_codes_in_db": delisted_in_db,
                "survivorship_bias": True,
            },
            "by_year": by_year,
            "coverage": coverage,
            "sector_top10": sector_counts.most_common(10),
            "sector_top5_share_pct": _pct(
                sum(n for _, n in sector_counts.most_common(5)), total),
            "limitations": [
                "退市样本缺失：instrument.delist_date 非空 0；本面板仅含当前 active/st 且 kline 有数据的股票，存在幸存者偏差。",
                "行业/ST 为当前快照（非 PIT），且 sector 有缺失；仅供分组/审计，不伪装历史状态。",
                "financial_history 的 annual 数值按 notice_date<=asof 使用；仍可能存在后续重述（PIT 只取披露时点可见版本）。",
                "share 用 kline_daily.shares 当日历史股本；缺失保持 NULL（不用当前总股本回填历史）。",
                "前瞻收益按再平衡日 close_adj → 第 h 个交易日 close_adj；目标日无 bar 为 NULL（fail-closed）。",
                "2026-10 分析缺口不重建；本面板价格/财务不依赖 AI 分析字段。",
            ],
            "benchmark": {
                "code": "sh000300",
                "rows": len(bench_rows),
                "missing": sum(1 for b in bench_rows if b[2] is None),
            },
        }
        meta = [
            ("snapshot_id", snapshot_id),
            ("created_at", audit["created_at"]),
            ("project", "H-006"),
            ("years", json.dumps(list(years))),
            ("horizons", json.dumps(list(horizons))),
            ("delisted_codes_in_db", str(delisted_in_db)),
            ("survivorship_bias", "1"),
            ("source_db", str(db_path)),
        ]
        _write_panel_db(out_path, rows, universe, meta)
        # 写 audit/benchmark 表
        oconn = sqlite3.connect(str(out_path))
        try:
            oconn.executemany(
                "INSERT INTO h006_panel_benchmark VALUES (?,?,?)", bench_rows)
            oconn.execute(
                "INSERT OR REPLACE INTO h006_panel_audit VALUES (?,?)",
                ("audit", json.dumps(audit, ensure_ascii=False)))
            oconn.commit()
        finally:
            oconn.close()
        digest = _sha256(out_path)
        manifest = {
            "snapshot_id": snapshot_id, "path": str(out_path),
            "created_at": audit["created_at"], "sha256": digest,
            "size_bytes": out_path.stat().st_size,
            "tables": {
                "h006_panel_snapshot": len(rows),
                "h006_panel_universe": len(universe),
                "h006_panel_benchmark": len(bench_rows),
                "h006_panel_audit": 1,
            },
            "params": {"years": list(years), "horizons": list(horizons),
                       "source_db": str(db_path)},
            "audit": audit,
        }
        manifest_path = out_dir / f"{snapshot_id}.manifest.json"
        manifest_path.write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        return manifest
    finally:
        conn.close()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="H-006 Phase 1 PIT 快照面板")
    ap.add_argument("--db", default=str(DEFAULT_DB))
    ap.add_argument("--out-dir", default=str(DEFAULT_OUT))
    ap.add_argument("--snapshot-id", default=None)
    ap.add_argument("--start-year", type=int, default=DEFAULT_YEARS[0])
    ap.add_argument("--end-year", type=int, default=DEFAULT_YEARS[-1])
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    years = tuple(range(args.start_year, args.end_year + 1))
    rep = build_panel(args.db, args.out_dir, snapshot_id=args.snapshot_id,
                      years=years)
    if args.json:
        print(json.dumps(rep, ensure_ascii=False, indent=2))
    else:
        a = rep["audit"]
        print(f"快照 {rep['snapshot_id']} -> {rep['path']} "
              f"{rep['size_bytes'] / 1e6:.2f}MB sha256={rep['sha256'][:16]}")
        print(f"面板行 {rep['tables']['h006_panel_snapshot']} / years={a['years']}")
        print(f"退市样本 in_db={a['source']['delisted_codes_in_db']} "
              f"（survivorship_bias={a['source']['survivorship_bias']}）")
        for y, d in a["by_year"].items():
            print(f"  {y} {d['rebalance_date']} rows={d['rows']} "
                  f"annual={d['stocks_with_annual']} cap={d['stocks_with_market_cap']} "
                  f"fwd={[d.get(f'fwd_{h}') for h in a['horizons']]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
