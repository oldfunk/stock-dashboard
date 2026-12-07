"""每周研究归因 + 漂移检测（Q2，2026-12-07）。

背景：`strategy_attribution` 自 2026-11-28 后没有新增周期，`run_drift` 的
"近 4 期平均超额"一直拿同一行重算，drift_alert 因此无法随行情更新。
本脚本按"上一期 period_end + 1 天 -> 纸盘最新 NAV 日"生成一期归因，再跑
一次漂移检测；只写研究表（`strategy_attribution` / `decision_log`），
不碰纸盘账本、不下单。

设计要点：
- fail-closed：NAV 不可用、区间不足 2 个 NAV 日、收益/超额算不出时只跳过并
  打印原因，不写半截归因；
- 幂等：同一区间重复运行走 `INSERT OR REPLACE`，drift 同日同部署只留一条；
- 无新 NAV（节假日/停牌）直接 skip，退出码 0。

用法::

    python scripts/research_weekly_attribution.py            # 写库
    python scripts/research_weekly_attribution.py --dry-run  # 只看区间与数字
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.paper_bridge import load_nav  # noqa: E402
from src.research.attribution import run_attribution  # noqa: E402
from src.research.dao import ResearchDAO  # noqa: E402
from src.research.drift import run_drift  # noqa: E402

DEPLOYMENT = "D-20261128-001"


def nav_days(payload: dict) -> list[str]:
    """从 load_nav 结果取有 total_value 的交易日（升序去重）。"""
    days = {
        str(row.get("timestamp") or "")[:10]
        for row in (payload.get("data") or [])
        if row.get("total_value") is not None
    }
    return sorted(d for d in days if len(d) == 10)


def next_period(last_end: str | None, days: list[str],
                deployment_start: str) -> tuple[str, str] | None:
    """确定本期 [start, end]；没有新 NAV 或区间不足 2 日返回 None。

    区间左端是上一期结束日的次日（允许落在周末，归因按实际 NAV 日取首末）。
    首次归因用部署起始日，避免凭空跳过历史。
    """
    if not days:
        return None
    latest = days[-1]
    if last_end:
        try:
            start = (date.fromisoformat(last_end)
                     + timedelta(days=1)).isoformat()
        except ValueError:
            return None
    else:
        start = deployment_start
    if not start:
        return None
    if latest < start:
        return None
    if sum(1 for d in days if start <= d <= latest) < 2:
        return None
    return start, latest


def _emit(payload: dict, as_json: bool) -> None:
    if as_json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(payload.get("status", ""), payload.get("reason", ""),
              payload.get("period", ""))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="每周研究归因 + 漂移检测")
    ap.add_argument("--deployment", default=DEPLOYMENT)
    ap.add_argument("--window", type=int, default=4)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    dao = ResearchDAO()
    dep = dao.get_deployment(args.deployment)
    if not dep:
        _emit({"status": "error", "reason": f"部署不存在: {args.deployment}"},
              args.json)
        return 2

    nav = load_nav(limit=1000)
    if nav.get("source") == "unavailable":
        _emit({"status": "error", "reason": f"纸盘 NAV 不可用：{nav.get('reason')}"},
              args.json)
        return 2

    rows = dao.list_attributions(args.deployment, limit=1)
    last_end = rows[0]["period_end"] if rows else None
    period = next_period(last_end, nav_days(nav), str(dep.get("start_date") or ""))
    if period is None:
        _emit({"status": "skip",
               "reason": "没有新 NAV 日（或区间不足 2 个交易日）",
               "last_period_end": last_end}, args.json)
        return 0

    start, end = period
    data = run_attribution(args.deployment, start, end, dry_run=True)
    if data.get("total_return") is None or data.get("excess_return") is None:
        _emit({"status": "skip", "reason": "收益/超额算不出（NAV 或基准缺口）",
               "period": f"{start}..{end}"}, args.json)
        return 0

    if args.dry_run:
        _emit({"status": "dry-run", "period": f"{start}..{end}", "attribution": data},
              args.json)
        return 0

    published = run_attribution(args.deployment, start, end, dry_run=False)
    drift = run_drift(args.deployment, args.window, dry_run=False)
    _emit({"status": "ok", "period": f"{start}..{end}",
           "total_return": published.get("total_return"),
           "excess_return": published.get("excess_return"),
           "drift_signals": drift.get("signals") or [],
           "decision_id": drift.get("decision_id")}, args.json)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
