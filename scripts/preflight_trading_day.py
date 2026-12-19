#!/usr/bin/env python3
"""交易日开盘前预检（只读，2026-12-06）。

在交易日前夜/开盘前回答：明天是不是交易日、计划在不在、持仓够不够卖、
现金/挂单/服务/cron 是否正常、数据 asof 是否最新。不写库、不调 LLM、不下单。

用法：
  python scripts/preflight_trading_day.py                 # 今天（交易日）/ 下一交易日
  python scripts/preflight_trading_day.py --date 2026-12-07
  python scripts/preflight_trading_day.py --json
  python scripts/preflight_trading_day.py --strict        # WARN 也失败
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import subprocess
import sys
import urllib.request
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
DB = ROOT / "data" / "db" / "stock_dashboard.db"
PAPER = ROOT / "paper_trading" / "paper_account.db"
PAPER_CAL = ROOT / "paper_trading" / "var" / "trading_calendar.json"


def ro(path: Path):
    c = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    c.row_factory = sqlite3.Row
    return c


def next_trading_day(conn, today: str) -> str | None:
    r = conn.execute(
        "select min(trade_date) d from trading_calendar "
        "where market_id='CN' and is_open=1 and trade_date > ?",
        (today,)).fetchone()
    return r["d"] if r else None


def is_open(conn, d: str) -> bool:
    r = conn.execute(
        "select is_open from trading_calendar where market_id='CN' "
        "and trade_date=?", (d,)).fetchone()
    return bool(r and r["is_open"])


def default_target(conn, today: str) -> str | None:
    """默认目标日：今天是交易日就查今天，否则查下一交易日。

    08:20 cron 在交易日早上要核对的是**今天**的计划；旧实现一律查下一交易日，
    而下一交易日的计划要当晚 17:45–20:30 才生成，于是每个交易日早上固定
    假 FAIL（stock-dashboard#19）。
    """
    if is_open(conn, today):
        return today
    return next_trading_day(conn, today)


def check_actions(conn, actions: list) -> tuple[list, list]:
    failures, warnings = [], []
    for a in actions:
        side = a.get("action")
        sym = a.get("symbol")
        vol = int(a.get("volume") or 0)
        if side == "hold":
            # 计划里的 hold 是明确的不动作，不是未知 action（#19 的另一半：
            # 每天 14–29 条 "未知 action hold" 噪音把真告警埋掉）。
            continue
        p = conn.execute(
            "select total_volume,available_volume from positions where symbol=?",
            (sym,)).fetchone()
        if side not in ("buy", "sell"):
            warnings.append(f"{sym}: 未知 action {side}")
            continue
        if vol <= 0:
            failures.append(f"{sym}: volume {vol} <= 0")
            continue
        if side == "buy" and vol % 100:
            failures.append(f"{sym}: 买入 {vol} 不是 100 股整数倍")
        if side == "sell":
            avail = int(p["available_volume"] or 0) if p else 0
            if avail < vol:
                failures.append(f"{sym}: 卖出 {vol} > 可用 {avail}")
        if side == "buy" and not p:
            warnings.append(f"{sym}: 买入标的不在持仓（允许新开，需关注资金）")
    return failures, warnings


def check_plan(paper, d: str, latest: str,
               allow_missing: bool = False) -> tuple[dict, list, list]:
    failures, warnings = [], []
    r = paper.execute(
        "select id,plan_date,status,plan_json,created_at from agent_plans "
        "where plan_date=? order by id desc limit 1", (d,)).fetchone()
    if not r:
        # 未来交易日的计划要当晚 17:45–20:30 才生成：默认目标为今天时缺计划是
        # 真缺口（失败）；目标为未来日时只记 WARN，交给当晚/次日复核。
        if allow_missing:
            return {}, [], ["无计划（目标日尚未生成计划）"]
        return {}, ["无计划"], warnings
    plan = {"id": r["id"], "plan_date": r["plan_date"],
            "status": r["status"], "created_at": r["created_at"]}
    if r["status"] != "pending":
        failures.append(f"plan #{r['id']} 状态 {r['status']} != pending")
    try:
        data = json.loads(r["plan_json"] or "{}")
    except Exception as e:
        return plan, [f"plan JSON 解析失败: {e}"], warnings
    plan["asof"] = data.get("asof")
    plan["actions"] = data.get("actions") or []
    plan["rejected"] = data.get("actions_rejected") or []
    if plan["asof"] != latest:
        failures.append(f"plan asof {plan['asof']} != latest {latest}")
    if plan["rejected"]:
        failures.append(f"plan 有 rejected actions: {plan['rejected']}")
    f = data.get("freshness") or {}
    if f.get("required") and f.get("required") != latest:
        # 周末补计划时 required=周末、asof=周五，是预期；只记录，不按 WARN
        # 处理，否则 --strict 每天 08:20 都会红。硬校验是 asof == latest。
        plan.setdefault("notes", []).append(
            f"required {f['required']} != latest {latest}"
            "（周末补计划常见，执行器不依赖该字段）")
    af, aw = check_actions(paper, plan["actions"])
    failures += af
    warnings += aw
    return plan, failures, warnings


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="交易日开盘前预检（只读）")
    ap.add_argument("--date", default=None)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--strict", action="store_true")
    args = ap.parse_args(argv)

    db = ro(DB)
    paper = ro(PAPER)
    today = date.today().isoformat()
    target = args.date or default_target(db, today)
    failures, warnings = [], []
    report = {"today": today, "target": target, "failures": failures,
              "warnings": warnings}
    if not target:
        failures.append("无法确定下一交易日")
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 1
    report["calendar_open"] = is_open(db, target)
    if not report["calendar_open"]:
        failures.append(f"{target} 不是交易日")
    latest = db.execute("select max(trade_date) d from daily_close").fetchone()["d"]
    report["latest_daily_close"] = latest
    try:
        pcal = json.load(open(PAPER_CAL, encoding="utf-8"))
        report["paper_calendar_has_target"] = target in (pcal.get("dates") or [])
        if not report["paper_calendar_has_target"]:
            failures.append(f"纸盘交易日历不覆盖 {target}")
    except Exception as e:
        failures.append(f"纸盘交易日历读取失败: {e}")

    plan, pf, pw = check_plan(paper, target, latest,
                              allow_missing=(target != today))
    report["plan"] = plan
    failures += pf
    warnings += pw

    pos = [dict(r) for r in paper.execute(
        "select symbol,total_volume,available_volume,avg_cost from positions")]
    cash = paper.execute("select cash from account").fetchone()["cash"]
    nav = paper.execute(
        "select timestamp,total_value,pnl_pct from nav_history "
        "order by id desc limit 1").fetchone()
    pending = [dict(r) for r in paper.execute(
        "select order_id,symbol,direction,volume,limit_price,status from orders "
        "where status in ('pending','submitted')")]
    report["positions"] = pos
    report["cash"] = cash
    report["nav"] = dict(nav) if nav else None
    report["pending_orders"] = pending
    if pending:
        failures.append(f"存在未终态订单 {len(pending)} 笔")
    for a in (plan.get("actions") or []):
        if a.get("action") == "buy":
            px = a.get("price") or 0
            if px and cash < float(px) * int(a.get("volume") or 0):
                failures.append(f"{a.get('symbol')}: 现金不足买入")
    try:
        with urllib.request.urlopen("http://127.0.0.1:8081/api/health",
                                    timeout=3) as r:
            health = json.loads(r.read().decode())
        report["paper_health"] = health.get("data", {}).get("healthy")
        if not report["paper_health"]:
            failures.append("纸盘 health 非 healthy")
    except Exception as e:
        failures.append(f"纸盘 health 读取失败: {e}")
    for p in (9527, 8081, 8080):
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{p}/", timeout=3) as r:
                st = r.status
        except Exception:
            st = None
        report[f"port_{p}"] = st
        if st != 200:
            failures.append(f"port {p} -> {st}")
    for svc in ("stock-dashboard.service", "paper-trading-parent.service"):
        try:
            st = subprocess.run(["systemctl", "is-active", svc],
                                capture_output=True, text=True,
                                timeout=5).stdout.strip()
        except Exception:
            st = "unknown"
        report[f"service_{svc}"] = st
        if st != "active":
            failures.append(f"{svc} 非 active")
    try:
        cron = subprocess.run(
            ["bash", str(ROOT / "scripts" / "install_mother_agent_cron.sh"),
             "--check"], capture_output=True, text=True, timeout=20)
        report["cron_ok"] = cron.returncode == 0
        if not report["cron_ok"]:
            failures.append("cron 不是 16 条齐全")
    except Exception as e:
        failures.append(f"cron 检查失败: {e}")

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"# 开盘前预检 today={today} target={target}")
        print(f"- 交易日={report['calendar_open']} latest_close={latest} "
              f"paper_calendar={report.get('paper_calendar_has_target')}")
        if report.get("plan"):
            print(f"- plan #{report['plan'].get('id')} "
                  f"{report['plan'].get('status')} asof={report['plan'].get('asof')} "
                  f"actions={len(report['plan'].get('actions') or [])}")
            for n in (report["plan"].get("notes") or []):
                print(f"  note: {n}")
        print(f"- cash={cash:.2f} positions={len(pos)} "
              f"pending_orders={len(pending)} health={report.get('paper_health')}")
        for w in warnings:
            print(f"! {w}")
        for f in failures:
            print(f"x {f}")
        print("结论:", "FAIL" if failures else (
            "WARN" if (args.strict and warnings) else "PASS"))
    return 1 if (failures or (args.strict and warnings)) else 0


if __name__ == "__main__":
    raise SystemExit(main())
