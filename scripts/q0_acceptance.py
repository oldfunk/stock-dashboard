#!/usr/bin/env python3
"""Q0 稳定验收 / 交易日预检（只读，2026-12-05 立）。

Q0（11/29-12/05）的完成定义是“流水线、AI、F1、A2、B1 都能在交易日自动跑，
且数据缺口可见”。本脚本只读生产库/账本，不写库、不下单、不调 LLM：

- 近 5 个交易日：run_log completed、screening 20、AI 策略、daily_close 5527、
  F1 笔记/运行状态、sh000300 基准、market_state_daily；
- A2：最近 3 个 plan 的 freshness coverage >= 0.8 且持仓不 stale；
- B1：母站/纸盘服务、三端口、母侧 16 条 cron、F1 事实指数别名；
- 数据：sector NULL、financial_summary 缺口、kline_daily 缺口、sh000922 stale；
- 纸盘：持仓/NAV、最新 plan、下一交易日 plan 是否已生成、:8081 health。

用法：
  python3 scripts/q0_acceptance.py
  python3 scripts/q0_acceptance.py --json
  python3 scripts/q0_acceptance.py --preflight
  python3 scripts/q0_acceptance.py --strict   # 把 warning 也当失败

退出码：0 = 核心 Q0 通过（warning 可接受）；1 = 有硬失败或 --strict warning。
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import subprocess
import sys
import urllib.request
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
DB = ROOT / "data" / "db" / "stock_dashboard.db"
PAPER = ROOT / "paper_trading" / "paper_account.db"
DATA = ROOT / "paper_trading" / "data.db"


def ro(path: Path):
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def rows(conn, sql, args=()):
    return conn.execute(sql, args).fetchall()


def one(conn, sql, args=()):
    r = conn.execute(sql, args).fetchone()
    return r[0] if r else None


def is_trading_day(conn, d) -> bool:
    if not d:
        return True
    row = conn.execute(
        "select is_open from trading_calendar "
        "where market_id='CN' and trade_date=?", (d,)).fetchone()
    return bool(row and row["is_open"])


def prev_trading_day(conn, d):
    row = conn.execute(
        "select max(trade_date) d from trading_calendar "
        "where market_id='CN' and is_open=1 and trade_date < ?",
        (d,)).fetchone()
    return row["d"] if row else None


def http_status(url: str) -> int | None:
    try:
        with urllib.request.urlopen(url, timeout=3) as r:
            return r.status
    except Exception:
        return None


CONTRACT_INDICES = ("sh000001", "sz399001", "sz399006")


def index_gaps(indices):
    """契约指数缺口分级：完全无数据为缺失，只有滞后数据为未刷新。

    market_facts 按精确日期取 close，而 benchmark_daily 的刷新 cron 在
    收盘后 20:45 才跑——盘中/傍晚跑 Q0 时今日 close 必为 None，那是
    时点问题（asof 有值、stale=True），不是数据缺失。此前检查只看
    close 就判 FAIL，傍晚跑 Q0 必然假红（2026-12-29 修）。
    返回 (missing, stale)：missing 为无任何数据的指数名，
    stale 为 [{name, asof}]。
    """
    missing, stale = [], []
    for i in indices or []:
        if i.get("code") not in CONTRACT_INDICES or i.get("close") is not None:
            continue
        if i.get("asof"):
            stale.append({"name": i["name"], "asof": i["asof"]})
        else:
            missing.append(i["name"])
    return missing, stale


def service_active(name: str) -> bool:
    try:
        return subprocess.run(["systemctl", "is-active", name],
                              capture_output=True, text=True,
                              timeout=5).stdout.strip() == "active"
    except Exception:
        return False


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Q0 稳定验收 / 交易日预检（只读）")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--preflight", action="store_true",
                    help="只做下一交易日预检")
    ap.add_argument("--strict", action="store_true",
                    help="warning 也按失败处理")
    args = ap.parse_args(argv)

    failures: list[str] = []
    warnings: list[str] = []
    report: dict = {"generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    "days": [], "a2": [], "data": {}, "paper": {},
                    "preflight": {}, "failures": failures,
                    "warnings": warnings}

    db = ro(DB)
    paper = ro(PAPER)

    # ── 近 5 个交易日 ──────────────────────────────────────────
    days = [r["trade_date"] for r in rows(
        db, "select distinct trade_date from daily_close "
            "order by trade_date desc limit 5")]
    for d in days:
        day = {"date": d}
        prefix = d.replace("-", "")
        run = db.execute(
            "select run_id,status,total_stocks,screened_count,analyzed_count "
            "from run_log where run_id like ? and status='completed' "
            "order by id desc limit 1", (prefix + "%",)).fetchone()
        if not run:
            failures.append(f"{d}: run_log 无 completed 批次")
            day["run"] = None
        else:
            day["run"] = run["run_id"]
            if int(run["screened_count"] or 0) != 20:
                failures.append(f"{d}: screening {run['screened_count']} != 20")
            if int(run["total_stocks"] or 0) != 5527:
                warnings.append(f"{d}: total_stocks {run['total_stocks']} != 5527")

        # 2026-12-12：筛选台账现在保存全部 7 门通过者（如 28），但 Q0 只看
        # “进入 AI 的 TopN”。用 selected_for_ai=1 计数，不能拿总行数判失败。
        n_scr = one(db, "select count(*) from screening_result where run_id=? "
                        "and coalesce(selected_for_ai,1)=1",
                    (day["run"],)) if day["run"] else 0
        n_ai = one(db, "select count(*) from screening_result where run_id=? "
                       "and coalesce(selected_for_ai,1)=1 "
                       "and length(coalesce(ai_trade_strategy,''))>2",
                   (day["run"],)) if day["run"] else 0
        day["screening"] = n_scr
        day["ai_strategy"] = n_ai
        if n_scr != 20:
            failures.append(f"{d}: screening_result {n_scr} != 20")
        if n_ai != 20:
            warnings.append(f"{d}: AI 策略 {n_ai}/20")
        # analyzed_count 含钉选/观察池追加分析，可以大于 TopN 策略数（21>20）；
        # 只有“少于”才说明选中股漏分析。11-30/12-02 的旧口径仍只告警。
        analyzed = int(run["analyzed_count"] or 0) if run else 0
        if run and analyzed < n_ai:
            warnings.append(f"{d}: run_log analyzed_count "
                            f"{analyzed} < AI {n_ai}")

        n_close = one(db, "select count(*) from daily_close where trade_date=?",
                      (d,)) or 0
        day["daily_close"] = n_close
        if n_close != 5527:
            failures.append(f"{d}: daily_close {n_close} != 5527")

        f1 = db.execute("select status,error from news_review_run "
                        "where review_date=?", (d,)).fetchone()
        day["f1"] = dict(f1) if f1 else None
        if not f1:
            failures.append(f"{d}: 无 news_review_run")
        elif f1["status"] != "ok":
            # 11-30 是已知 text_failed 历史；12-04 已用新模型修复
            warnings.append(f"{d}: F1 {f1['status']} ({f1['error'] or '-'})")

        bench = one(db, "select max(trade_date) from benchmark_daily "
                    "where code='sh000300' and trade_date <= ?", (d,)) or ""
        day["bench_sh000300"] = bench
        if bench != d:
            warnings.append(f"{d}: sh000300 最新 {bench or '-'}")

        ms = db.execute("select status,regime,coverage from market_state_daily "
                        "where trade_date=?", (d,)).fetchone()
        day["market_state"] = dict(ms) if ms else None
        if not ms:
            failures.append(f"{d}: 无 market_state_daily")
        elif ms["status"] != "pass":
            failures.append(f"{d}: market_state {ms['status']}")
        report["days"].append(day)

    # ── A2：最近 3 个 plan 的新鲜度 ──────────────────────────────
    plans = rows(paper, "select id,plan_date,status,plan_json from agent_plans "
                        "order by id desc limit 3")
    for p in plans:
        try:
            d = json.loads(p["plan_json"] or "{}")
        except Exception:
            d = {}
        f = d.get("freshness") or {}
        cov = f.get("coverage")
        hs = f.get("holdings_stale") or {}
        stored_required = f.get("required")
        expected = prev_trading_day(db, p["plan_date"])
        per = f.get("per_symbol") or {}
        # 周末/节假日用 `--force --plan-only` 补下一交易日计划时，子项目把
        # required 记成“生成日”（如周六 12-05），于是所有 12-04 的 bar 都被
        # 标 stale、coverage=0。按 plan_date 的前一交易日重算，避免把一份
        # 数据其实最新的计划误判为不可执行；同时把子项目元数据问题记 warning。
        if expected and per and stored_required and not is_trading_day(
                db, stored_required):
            fresh_dates = [v for v in per.values() if v and v >= expected]
            cov_eval = len(fresh_dates) / len(per)
            hs_eval = {k: v for k, v in hs.items() if v and v < expected}
            if float(cov or 0) < 0.8 or hs:
                warnings.append(
                    f"A2 plan #{p['id']} required {stored_required} 非交易日，"
                    f"按 {expected} 重算 coverage={cov_eval:.4f} "
                    f"holdings_stale={hs_eval}")
            cov, hs = cov_eval, hs_eval
        item = {"id": p["id"], "plan_date": p["plan_date"],
                "status": p["status"], "coverage": cov,
                "holdings_stale": hs, "required": stored_required,
                "expected": expected}
        report["a2"].append(item)
        if cov is None or float(cov) < 0.8:
            failures.append(f"A2 plan #{p['id']} coverage {cov} < 0.8")
        if hs:
            failures.append(f"A2 plan #{p['id']} 持仓 stale")
    if len(plans) < 3:
        warnings.append(f"A2 只有 {len(plans)} 个 plan，无法覆盖 3 日")

    # ── B1：服务/端口/cron/事实指数 ─────────────────────────────
    for svc in ("stock-dashboard.service", "paper-trading-parent.service"):
        if not service_active(svc):
            failures.append(f"service {svc} 非 active")
    for p in (9527, 8081, 8080):
        st = http_status(f"http://127.0.0.1:{p}/")
        if st != 200:
            failures.append(f"port {p} -> {st}")
    try:
        cron = subprocess.run(
            ["bash", str(ROOT / "scripts" / "install_mother_agent_cron.sh"),
             "--check"], capture_output=True, text=True, timeout=20)
        if cron.returncode != 0:
            failures.append("母侧 cron 不是 16 条齐全")
    except Exception as e:
        warnings.append(f"cron 检查失败: {e}")

    # 事实指数：3 个契约指数必须走别名，不能误报缺失
    try:
        from src.news_review.facts import market_facts
        facts = market_facts(db, days[0] if days else date.today().isoformat())
        report["data"]["indices"] = facts.get("indices") or []
        missing, stale = index_gaps(facts.get("indices"))
        if missing:
            failures.append(f"F1 事实指数缺失: {missing}")
        if stale:
            detail = ", ".join(f"{s['name']}（最新 {s['asof']}）" for s in stale)
            warnings.append(
                f"F1 事实指数今日未刷新: {detail}（基准 20:45 刷新窗口未到）")
    except Exception as e:
        warnings.append(f"facts 检查失败: {e}")

    # ── 数据缺口（Q1 输入，不阻塞 Q0）───────────────────────────
    snap_total = one(db, "select count(*) from stock_snapshot") or 0
    sector_null = one(db, "select count(*) from stock_snapshot "
                          "where (sector is null or trim(sector)='') "
                          "and (sector_csrc is null or trim(sector_csrc)='')") or 0
    fin_missing = one(db, "select count(*) from stock_snapshot s where not exists "
                          "(select 1 from financial_summary f where f.stock_code=s.code)") or 0
    kline_missing = one(db, "select count(*) from stock_snapshot s where not exists "
                            "(select 1 from kline_daily k where k.code=s.code)") or 0
    sh922 = one(db, "select max(trade_date) from benchmark_daily "
                    "where code='sh000922'") or ""
    latest_k = one(db, "select max(trade_date) from kline_daily") or (
        days[0] if days else date.today().isoformat())
    stale_by_prefix = {r["p"]: int(r["n"]) for r in rows(
        db, "select substr(s.code,1,3) p,count(*) n from stock_snapshot s "
            "where s.market='A' and exists(select 1 from kline_daily k "
            "where k.code=s.code) and (select max(k.trade_date) from kline_daily k "
            "where k.code=s.code) < date(?, '-30 days') group by p",
        (latest_k,))}
    fin_missing_by_prefix = {r["p"]: int(r["n"]) for r in rows(
        db, "select substr(s.code,1,3) p,count(*) n from stock_snapshot s "
            "where s.market='A' and not exists(select 1 from financial_summary f "
            "where f.stock_code=s.code) group by p")}
    sector_null_by_prefix = {r["p"]: int(r["n"]) for r in rows(
        db, "select substr(code,1,3) p,count(*) n from stock_snapshot "
            "where market='A' and (sector is null or trim(sector)='') "
            "and (sector_csrc is null or trim(sector_csrc)='') "
            "group by p")}
    dc_missing_by_prefix = {r["p"]: int(r["n"]) for r in rows(
        db, "select substr(s.code,1,3) p,count(*) n from stock_snapshot s "
            "where s.market='A' and not exists(select 1 from daily_close d "
            "where d.code=s.code and d.trade_date=?) group by p",
        (days[0] if days else date.today().isoformat(),))}
    try:
        from src.data_gaps import load_expected_no_kline, load_known_data_gaps
        expected_no_kline = load_expected_no_kline()
        known_gaps = load_known_data_gaps()
    except Exception as e:
        expected_no_kline, known_gaps = {}, {}
        warnings.append(f"已知缺口台账读取失败: {e}")
    if expected_no_kline:
        # allowlist 里的停牌/退市票不计入前缀 stale 阈值；它们单独列出。
        expected_codes = sorted(expected_no_kline)
        q = ",".join("?" * len(expected_codes))
        stale_by_prefix = {r["p"]: int(r["n"]) for r in rows(
            db, "select substr(s.code,1,3) p,count(*) n from stock_snapshot s "
                "where s.market='A' and exists(select 1 from kline_daily k "
                "where k.code=s.code) and (select max(k.trade_date) from kline_daily k "
                f"where k.code=s.code) < date(?, '-30 days') and s.code not in ({q}) "
                "group by p", (latest_k, *expected_codes))}
    report["data"].update({
        "snapshot_total": snap_total, "sector_null": sector_null,
        "financial_missing": fin_missing, "kline_missing": kline_missing,
        "sh000922_latest": sh922, "kline_latest": latest_k,
        "stale_by_prefix": stale_by_prefix,
        "financial_missing_by_prefix": fin_missing_by_prefix,
        "sector_null_by_prefix": sector_null_by_prefix,
        "daily_close_missing_by_prefix": dc_missing_by_prefix,
        "expected_no_kline": [
            {"code": c, "reason": r.get("reason"),
             "until": r.get("until"), "expired": bool(r.get("expired"))}
            for c, r in sorted(expected_no_kline.items())],
        "known_data_gaps": list(known_gaps.values()),
    })
    cutoff = (date.fromisoformat(latest_k) - timedelta(days=30)).isoformat()
    for code, row in sorted(expected_no_kline.items()):
        if row.get("expired"):
            warnings.append(f"expected_no_kline {code} 已过期（until "
                            f"{row.get('until')}），需复检")
        last = one(db, "select max(trade_date) from kline_daily where code=?",
                   (code,))
        if last and last >= cutoff:
            warnings.append(f"expected_no_kline {code} 已有新 K 线（{last}），"
                            "allowlist 可移除")
    if sh922 and days and sh922 < days[0]:
        warnings.append(f"sh000922 最新 {sh922} < {days[0]}（中证红利 stale）")
    # 系统性缺口（2026-12-05 加）：单只停牌/退市允许，整段前缀缺失必须报错。
    # 阈值 10：可容忍个别新股/停牌，挡不住 316 只北交所或 308 只财务整段缺失。
    for p, n in sorted(stale_by_prefix.items()):
        if n >= 10:
            failures.append(f"K线 stale >30 日 {p}xxx: {n} 只（最新 {latest_k}）")
    for p, n in sorted(fin_missing_by_prefix.items()):
        if n >= 10:
            failures.append(f"financial_summary 缺失 {p}xxx: {n} 只")
    # 行业字段当前是源覆盖缺口（新浪 S8 只覆盖部分 BJ，申万无 BJ，东财断连），
    # 不阻塞 Q0，但必须显式暴露，不能静默当成普通空值。
    for p, n in sorted(dc_missing_by_prefix.items()):
        if n >= 10:
            failures.append(f"daily_close 缺失 {p}xxx: {n} 只")
    for p, n in sorted(sector_null_by_prefix.items()):
        if n >= 10:
            warnings.append(f"sector NULL {p}xxx: {n} 只（源覆盖缺口，未插值）")

    # ── 纸盘 ────────────────────────────────────────────────────
    pos = rows(paper, "select symbol,total_volume,avg_cost from positions "
                      "where total_volume>0")
    nav = paper.execute("select timestamp,total_value,pnl_pct from nav_history "
                        "order by id desc limit 1").fetchone()
    latest_plan = paper.execute("select id,plan_date,status from agent_plans "
                                "order by id desc limit 1").fetchone()
    report["paper"] = {
        "positions": [dict(p) for p in pos],
        "nav": dict(nav) if nav else None,
        "latest_plan": dict(latest_plan) if latest_plan else None,
        "health": http_status("http://127.0.0.1:8081/api/health"),
        "overview": http_status("http://127.0.0.1:8081/api/overview"),
    }
    # 下一交易日（纸盘 plan_date 应已指向它）
    nxt = one(db, "select min(trade_date) from trading_calendar "
                  "where market_id='CN' and is_open=1 and trade_date > ?",
                  (date.today().isoformat(),))
    report["preflight"]["next_trading_day"] = nxt
    if nxt and latest_plan and latest_plan["plan_date"] != nxt:
        warnings.append(f"纸盘最新 plan #{latest_plan['id']} 是 "
                        f"{latest_plan['plan_date']}，下一交易日 {nxt} 无计划")

    # ── 输出 ────────────────────────────────────────────────────
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"# Q0 稳定验收 / 交易日预检 {report['generated_at']}")
        print(f"- 近 5 个交易日: {', '.join(days) or '无'}")
        for d in report["days"]:
            f1 = d.get("f1") or {}
            ms = d.get("market_state") or {}
            print(f"  {d['date']}: run={d.get('run')} scr={d.get('screening')} "
                  f"AI={d.get('ai_strategy')}/20 close={d.get('daily_close')} "
                  f"F1={f1.get('status', '-')} ms={ms.get('regime', '-')}")
        print("- A2 最近 3 个 plan:")
        for a in report["a2"]:
            print(f"  #{a['id']} {a['plan_date']} {a['status']} "
                  f"coverage={a['coverage']} holdings_stale={a['holdings_stale']}")
        dd = report["data"]
        print(f"- 数据: snapshot={dd.get('snapshot_total')} "
              f"sector_null={dd.get('sector_null')} "
              f"financial_missing={dd.get('financial_missing')} "
              f"kline_missing={dd.get('kline_missing')} "
              f"sh000922={dd.get('sh000922_latest')} "
              f"stale_by_prefix={dd.get('stale_by_prefix')} "
              f"fin_missing_by_prefix={dd.get('financial_missing_by_prefix')} "
              f"sector_null_by_prefix={dd.get('sector_null_by_prefix')} "
              f"dc_missing_by_prefix={dd.get('daily_close_missing_by_prefix')}")
        pp = report["paper"]
        print(f"- 纸盘: positions={len(pp['positions'])} "
              f"nav={pp['nav']['total_value'] if pp['nav'] else '-'} "
              f"plan={pp['latest_plan']['plan_date'] if pp['latest_plan'] else '-'} "
              f"health={pp['health']} next={report['preflight'].get('next_trading_day')}")
        if warnings:
            print("- WARN:")
            for w in warnings:
                print(f"  ! {w}")
        if failures:
            print("- FAIL:")
            for f in failures:
                print(f"  ✗ {f}")
        print("- 结论:", "PASS" if not failures and (not args.strict or not warnings)
              else "FAIL")

    if failures or (args.strict and warnings):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
