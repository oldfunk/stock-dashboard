#!/usr/bin/env python3
"""数据源能力矩阵探针（只读网络，2026-12-05）。

目的：防止再用“一个样本/一个市场”推出永久能力边界。每周对每个板块取样，
同时探测东财/腾讯/新浪 K 线、同花顺财务、指数源，输出 ok/empty/unsupported/error。

用法：
  python scripts/ops_source_probe.py
  python scripts/ops_source_probe.py --json
  python scripts/ops_source_probe.py --strict   # 预期 ok 的源失败则 exit 1

边界：
- 只读，不写库；失败/空只报告，不插值。
- 东财 push2his 在本机经常断连，标记 variable，不因此判全市场死亡。
- 单只空壳（如 920305 停牌）标 unsupported；同市场其他代码仍应 ok。
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.collector import akshare_fetcher as af  # noqa: E402
from src.collector import sina_price as sp  # noqa: E402
from src.collector.akshare_fetcher import SourceUnsupportedError  # noqa: E402
from src.collector.cninfo_sector import fetch_cninfo_sector  # noqa: E402
from src.utils import now_cn  # noqa: E402

#: 每个板块取一只活跃样本；北交所额外放一只停牌样本验证“单只空壳”语义。
SAMPLES = {
    "SH": "600519",
    "SZ": "000001",
    "GEM": "300750",
    "STAR": "688981",
    "BJ": "920156",
    "BJ_suspended": "920305",
}
INDEXES = {"sh000300": "沪深300", "sh000922": "中证红利"}

#: 预期能力：ok=必须成功；unsupported=结构性单只空壳；variable=受网络影响不定。
EXPECTED = {
    ("kline_sina", "600519"): "ok",
    ("kline_sina", "000001"): "ok",
    ("kline_sina", "300750"): "ok",
    ("kline_sina", "688981"): "ok",
    ("kline_sina", "920156"): "ok",
    ("kline_sina", "920305"): "unsupported",
    ("kline_tx", "920305"): "unsupported",
    ("financial", "600519"): "ok",
    ("financial", "000001"): "ok",
    ("financial", "300750"): "ok",
    ("financial", "688981"): "ok",
    ("financial", "920156"): "ok",
    ("financial", "920305"): "ok",
    ("index_sina", "sh000300"): "ok",
    # 新浪指数 sh000922 实测只到 2019-01-30；不能只看“有行”就判 ok。
    ("index_sina", "sh000922"): "stale",
    ("sector_cninfo", "920156"): "ok",
    ("sector_cninfo", "600519"): "ok",
    ("sector_cninfo", "920305"): "empty",
}


def _count(rows) -> int:
    try:
        return len(rows) if rows is not None else 0
    except Exception:
        return 0


def _last_kline(rows) -> str | None:
    if not rows:
        return None
    try:
        last = rows[-1]
        if isinstance(last, dict):
            return last.get("trade_date")
        return str(last.get("date", ""))[:10] or None
    except Exception:
        return None


def _rows_status(rows, cutoff: str | None = None) -> tuple[str, int, str | None]:
    """有行还不算 ok：末根早于 cutoff 记 stale（防“只看行数”的盲区）。"""
    n = _count(rows)
    last = _last_kline(rows)
    if not n:
        return "empty", 0, last
    if cutoff and last and last < cutoff:
        return "stale", n, last
    return "ok", n, last


def probe_kline(source: str, code: str, cutoff: str | None = None) -> dict:
    start = "2026-12-01"
    try:
        if source == "em":
            rows = af._fetch_kline_em(code, "20261201",
                                      now_cn().strftime("%Y%m%d"), "")
        elif source == "tx":
            rows = af._fetch_kline_tx(code, "20261201",
                                      now_cn().strftime("%Y%m%d"), "")
        elif source == "sina":
            rows = sp.fetch_kline_sina_adjusted(code, start, retries=0)
        else:
            raise ValueError(f"unknown source {source}")
    except SourceUnsupportedError:
        return {"status": "unsupported", "rows": 0, "last": None}
    except Exception as e:  # noqa: BLE001 - 探针只报告
        return {"status": "error", "rows": 0, "last": None,
                "error": f"{type(e).__name__}: {str(e)[:100]}"}
    status, n, last = _rows_status(rows, cutoff)
    return {"status": status, "rows": n, "last": last}


def probe_financial(code: str) -> dict:
    try:
        df = af.ak.stock_financial_abstract_ths(symbol=code)
    except Exception as e:  # noqa: BLE001
        return {"status": "error", "rows": 0, "last": None,
                "error": f"{type(e).__name__}: {str(e)[:100]}"}
    n = _count(df)
    last = None
    try:
        if n and "报告期" in df.columns:
            last = str(df["报告期"].iloc[-1])[:10]
    except Exception:
        pass
    return {"status": "ok" if n else "empty", "rows": n, "last": last}


def probe_sector(code: str) -> dict:
    row = fetch_cninfo_sector(code)
    if row and row.get("sector_csrc"):
        return {"status": "ok", "rows": 1, "last": None,
                "value": row["sector_csrc"]}
    return {"status": "empty", "rows": 0, "last": None}


def probe_index(source: str, code: str, cutoff: str | None = None) -> dict:
    try:
        if source == "em":
            rows = af.fetch_index_kline_em(code, limit=5)
        elif source == "tx":
            rows = af.fetch_index_kline_tx(code, limit=5)
        elif source == "sina":
            rows = af.fetch_index_kline(code, limit=5)
        else:
            raise ValueError(f"unknown source {source}")
    except SourceUnsupportedError:
        return {"status": "unsupported", "rows": 0, "last": None}
    except Exception as e:  # noqa: BLE001
        return {"status": "error", "rows": 0, "last": None,
                "error": f"{type(e).__name__}: {str(e)[:100]}"}
    status, n, last = _rows_status(rows, cutoff)
    return {"status": status, "rows": n, "last": last}


def evaluate(probes: dict, expected: dict | None = None) -> tuple[list, list]:
    """返回 (failures, warnings)。只对 expected 中明确 ok/unsupported 的项判定。"""
    expected = expected or EXPECTED
    failures, warnings = [], []
    for (kind, code), exp in expected.items():
        got = (probes.get(kind, {}).get(code) or {}).get("status", "missing")
        if exp == "ok" and got != "ok":
            failures.append(f"{kind}:{code} 预期 ok，实际 {got}")
        if exp == "unsupported" and got == "ok":
            warnings.append(f"{kind}:{code} 原预期单只空壳，现在 ok（能力改善，需复评）")
        if exp == "stale" and got == "ok":
            warnings.append(f"{kind}:{code} 原预期 stale，现在 ok（能力改善，需复评）")
    return failures, warnings


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="数据源能力矩阵探针（只读）")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--strict", action="store_true")
    args = ap.parse_args(argv)

    cutoff = (now_cn().date() - timedelta(days=7)).isoformat()
    probes: dict = {"kline_em": {}, "kline_tx": {}, "kline_sina": {},
                    "financial": {}, "index_em": {}, "index_tx": {},
                    "index_sina": {}, "sector_cninfo": {}}
    for code in dict.fromkeys(SAMPLES.values()):
        for src in ("em", "tx", "sina"):
            probes[f"kline_{src}"][code] = probe_kline(src, code, cutoff)
        probes["financial"][code] = probe_financial(code)
        probes["sector_cninfo"][code] = probe_sector(code)
    for code in INDEXES:
        for src in ("em", "tx", "sina"):
            probes[f"index_{src}"][code] = probe_index(src, code, cutoff)

    failures, warnings = evaluate(probes)
    report = {"generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
              "samples": SAMPLES, "indexes": INDEXES, "probes": probes,
              "failures": failures, "warnings": warnings}
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"# 数据源探针 {report['generated_at']}")
        for kind in ("kline_em", "kline_tx", "kline_sina", "financial",
                     "sector_cninfo", "index_em", "index_tx", "index_sina"):
            print(f"- {kind}:")
            for code, r in probes[kind].items():
                extra = f" last={r.get('last')}" if r.get("last") else ""
                err = f" ({r.get('error')})" if r.get("error") else ""
                print(f"  {code}: {r['status']} rows={r['rows']}{extra}{err}")
        for w in warnings:
            print(f"! {w}")
        for f in failures:
            print(f"x {f}")
        print("结论:", "FAIL" if failures else "PASS")
    return 1 if (failures and args.strict) else 0


if __name__ == "__main__":
    raise SystemExit(main())
