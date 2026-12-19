"""运维巡检（M4）：备份/心跳/行情/熔断一次看完。

定位：给 cron 和面板用的**只读聚合**，不写账本、不下单、不改状态。
- 备份：最近自动备份年龄 + 完整性；目录/阈值可配；
- 心跳：engine/agent/rq_tick/minute 应跳未跳（复用 heartbeat.probe，不写状态文件）；
- 行情：raw_gate（本地 raw 新鲜度 + 母库逐日参照翻转）；
- 熔断：RiskManager.describe 的 drawdown/daily_loss halt。

输出 `ok=false` 时 CLI 退出 1，可直接挂 cron；`var/ops_status.json` 供面板后续展示。
"""
from __future__ import annotations

import json
import os
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Optional

OPS_STATUS_REL = Path("var") / "ops_status.json"


def _check(cid: str, name: str, status: str, detail: str,
           fix: str = "") -> dict:
    return {"id": cid, "name": name, "status": status,
            "detail": detail, "fix": fix}


def _plan_action_symbols(bridge) -> set[str]:
    """最新计划里真正 buy/sell 的标的（持仓之外的有效交易宇宙）。

    为什么不是整张 stock_pool：母方案实例用 `--pool-from screening`，本地
    config stock_pool 可能长期不喂 raw；拿它做行情红灯等于把“没用的池子”
    当成交易故障。计划里 buy/sell 的标的才是明天开盘会被执行/拒单的。
    """
    try:
        p = getattr(getattr(bridge, "broker", None), "db_path", None)
        if not p:
            return set()
        import sqlite3

        conn = sqlite3.connect(f"file:{p}?mode=ro", uri=True)
        try:
            row = conn.execute(
                "SELECT plan_json FROM agent_plans ORDER BY id DESC LIMIT 1"
            ).fetchone()
        finally:
            conn.close()
        if not row or not row[0]:
            return set()
        obj = json.loads(row[0])
        out = set()
        for a in obj.get("actions") or []:
            if not isinstance(a, dict):
                continue
            if str(a.get("action", "")).lower() not in ("buy", "sell"):
                continue
            from paper_trading.utils.markets import ai_symbol

            s = ai_symbol(a.get("symbol"))
            if s:
                out.add(s)
        return out
    except Exception:                       # noqa: BLE001 - 巡检不因计划坏失败
        return set()


def _symbols(bridge) -> list[str]:
    """巡检/行情闸的有效宇宙：持仓 ∪ 最新计划买卖 ∪ 已启用引擎规则。

    没有计划、没有持仓、引擎也没开时，才回退到 config stock_pool（fail-closed）。
    """
    syms: set[str] = set()
    try:
        syms |= {p.symbol for p in bridge.broker.get_all_positions()}
    except Exception:                       # noqa: BLE001
        pass
    syms |= _plan_action_symbols(bridge)
    try:
        from paper_trading.engine.config import load_engine_config

        eng = load_engine_config(getattr(bridge, "config_path", "config.yaml"))
        if bool(eng.get("enabled")):
            for r in eng.get("rules") or []:
                syms |= {str(s) for s in (r.get("symbols")
                                          or [r.get("symbol")] or []) if s}
    except Exception:                       # noqa: BLE001
        pass
    if not syms:
        syms |= {str(s) for s in (getattr(bridge, "stock_pool", None) or []) if s}
    return sorted(syms)


def _required_bar_day(day: str, now: Optional[datetime] = None) -> str:
    """巡检要求的最后一根**已定稿**日线日期。

    15:00 前/非交易日：今天还没有收盘 bar，要求上一交易日；否则要求今天。
    2026-12-04 00:25 的 :8081 红就是没做这层：12-03 数据已定稿，却被
    拿 12-04 判“落后”。
    """
    try:
        from paper_trading.utils.trading_calendar import is_trading_day

        d = date.fromisoformat(str(day)[:10])
        t = (now or datetime.now()).time()
        if (not is_trading_day(d)) or t < time(15, 0):
            d -= timedelta(days=1)
            while not is_trading_day(d):
                d -= timedelta(days=1)
        return d.isoformat()
    except Exception:                       # noqa: BLE001
        return str(day)[:10]


def _effective_quote_check(bridge, syms: list[str], day: str,
                           now: Optional[datetime] = None) -> dict:
    """按实例**实际执行源**检查日线新鲜度（auto/local/mother），不是只看 raw。"""
    if not syms:
        return _check("quote", "行情/执行源新鲜度", "skip",
                      "无有效宇宙（无持仓/计划/启用规则）")
    try:
        from paper_trading.utils.config import load_config

        ds = str(((load_config(getattr(bridge, "config_path", "config.yaml"))
                   .get("data") or {}).get("daily_source") or "auto"))
    except Exception:                       # noqa: BLE001
        ds = "auto"
    required = _required_bar_day(day, now)
    missing: list[str] = []
    stale: list[tuple[str, str]] = []
    for s in syms:
        try:
            bars = bridge.get_bars(s, limit=5)
        except Exception:                   # noqa: BLE001
            bars = []
        if not bars:
            missing.append(s)
            continue
        try:
            last = bars[-1].timestamp.date().isoformat()
        except Exception:                   # noqa: BLE001
            missing.append(s)
            continue
        if last < required:
            stale.append((s, last))
    if missing or stale:
        bits = []
        if stale:
            bits.append(f"落后 {len(stale)}/{len(syms)} 只"
                        f"（示例 {[f'{s}@{d}' for s, d in stale[:3]]}）")
        if missing:
            bits.append(f"无可用日线 {len(missing)}/{len(syms)} 只"
                        f"（示例 {missing[:3]}）")
        return _check("quote", "行情/执行源新鲜度", "red",
                      "；".join(bits)
                      + f"（required={required}, daily_source={ds}）",
                      "检查 sync/fetch-raw 或母库源")
    return _check("quote", "行情/执行源新鲜度", "green",
                  f"{len(syms)} 只全部新鲜（required={required}, "
                  f"daily_source={ds}）")


def _quote_check(bridge, syms: list[str], day: str, *,
                 engine_enabled, executor: str,
                 now: Optional[datetime] = None) -> dict:
    """引擎/rqalpha 用本地 raw；legacy/关闭引擎用实际 bar_source。"""
    required = _required_bar_day(day, now)
    if engine_enabled is not False or str(executor) == "rqalpha":
        from paper_trading.utils.m3_verify import check_raw_gate

        rg = check_raw_gate(bridge.data_db, syms, required, days=60)
        level = str(rg.get("status") or "warn")
        return _check("quote", "行情/raw 口径与新鲜度",
                      "green" if level == "green" else
                      ("red" if level == "red" else "warn"),
                      str(rg.get("detail") or level),
                      "data raw-coverage --gate；检查 fetch-raw cron 与母库参照")
    return _effective_quote_check(bridge, syms, day)


def build_status(bridge, *, backup_dir: Optional[str] = None,
                 max_backup_age_hours: float = 26.0,
                 today: Optional[str] = None,
                 check_quote: bool = True,
                 now: Optional[datetime] = None,
                 heartbeat_path: Optional[str] = None) -> dict:
    from paper_trading.utils import heartbeat as hb
    from paper_trading.utils.ledger_backup import backup_status

    checks: list[dict] = []
    day = str(today or date.today().isoformat())[:10]

    # 1) 账本备份
    bs = backup_status(bridge.account_db_path, out_dir=backup_dir,
                       max_age_hours=max_backup_age_hours, now=now)
    checks.append(_check(
        "backup", "账本自动备份",
        "green" if bs.get("ok") else "red",
        (f"最新 {bs.get('latest')}，{bs.get('age_hours')}h 前，"
         f"共 {bs.get('count')} 份，{bs.get('integrity') or '未体检'}")
        if bs.get("available") else (bs.get("reason") or "备份不可用"),
        "ledger backup --keep 20；检查 backups/ 目录与 cron"))

    # 2) 心跳（不调 check()，避免把 health_status 覆盖成非看门狗口径）
    engine_cfg: dict = {}
    try:
        from paper_trading.engine.config import load_engine_config

        engine_cfg = load_engine_config(
            getattr(bridge, "config_path", "config.yaml"))
        engine_enabled = bool(engine_cfg.get("enabled"))
    except Exception:                       # noqa: BLE001 - 配置坏按 fail-closed
        engine_enabled = None
    executor = str(engine_cfg.get("executor") or "rqalpha").strip().lower()
    _hb_path = Path(heartbeat_path) if heartbeat_path else None
    hb_th = {}
    if executor == "rqalpha":
        # 2026-12-19：切到 rqalpha 后必须看消费跳；与 m3 verify / health 同口径
        hb_th["rq_tick"] = hb.RQ_TICK_THRESHOLD
        if hb.age("minute", path=_hb_path) is not None:
            hb_th["minute"] = hb.MINUTE_THRESHOLD
    hp = hb.probe(thresholds=hb_th or None, now=now,
                  engine_enabled=engine_enabled, path=_hb_path)
    bad = hp.get("unhealthy") or []
    checks.append(_check(
        "heartbeat", "cron/守护进程心跳",
        "green" if not bad else "red",
        "全部应跳任务在阈值内" if not bad
        else "应跳未跳：" + "、".join(map(str, bad)),
        "health show / 检查 crontab 与 systemctl"))

    # 3) 行情 raw_gate（本地 raw + 母库参照）
    if check_quote:
        try:
            syms = _symbols(bridge)
            checks.append(_quote_check(
                bridge, syms, day, engine_enabled=engine_enabled,
                executor=executor, now=now))
        except Exception as exc:            # noqa: BLE001
            checks.append(_check("quote", "行情/执行源新鲜度", "warn",
                                 f"检查失败：{type(exc).__name__}: {exc}",
                                 "data raw-coverage --gate 手动复核"))
    else:
        checks.append(_check("quote", "行情/执行源新鲜度", "skip",
                             "已按参数跳过"))

    # 3b) 前复权锚点/源切换（本地 vs 母库同日比值）
    if check_quote:
        try:
            from paper_trading.data.qfq_check import check as qfq_check

            q = qfq_check(bridge.data_db, _symbols(bridge), days=120)
            st = str(q.get("status") or "warn")
            checks.append(_check(
                "qfq", "前复权锚点/源切换",
                "green" if st == "green" else
                ("red" if st == "red" else ("skip" if st == "skip" else "warn")),
                (f"{len(q.get('bad') or [])} 只锚点漂移"
                 + (f"：{q.get('bad')[:3]}" if q.get("bad") else "")
                 if st == "red" else
                 ("锚点不一致：" + str((q.get("warn") or [])[:3])
                  + "；不可比：" + str((q.get("uncomparable") or [])[:3])
                  if st == "warn" else "比值稳定/无可比样本")),
                "data qfq-check --json；人工核对除权日/源，不自动改数据"))
        except Exception as exc:            # noqa: BLE001
            checks.append(_check("qfq", "前复权锚点/源切换", "warn",
                                 f"检查失败：{type(exc).__name__}: {exc}",
                                 "data qfq-check --json 手动复核"))
    else:
        checks.append(_check("qfq", "前复权锚点/源切换", "skip",
                             "已按参数跳过"))

    # 3c) 分时采集：未启用只标 skip，不判红；启用但心跳过期才 warn
    try:
        from paper_trading.utils.config import load_config

        raw = (load_config(getattr(bridge, "config_path", "config.yaml"))
               .get("raw") or {})
        val = (raw.get("data") or {}).get("intraday_enabled", "auto")
        if isinstance(val, bool):
            enabled = val
        else:
            s = str(val).strip().lower()
            if s in ("false", "0", "off", "no", "disabled"):
                enabled = False
            elif s in ("true", "1", "on", "yes", "enabled"):
                enabled = True
            else:
                enabled = hb.age("minute") is not None
                if not enabled:
                    p = getattr(getattr(bridge, "data_db", None), "db_path", None)
                    if p:
                        import sqlite3

                        try:
                            conn = sqlite3.connect(f"file:{p}?mode=ro", uri=True)
                            try:
                                row = conn.execute(
                                    "SELECT MAX(substr(ts,1,10)) FROM minute_bars"
                                ).fetchone()
                            finally:
                                conn.close()
                            enabled = bool(row and row[0])
                        except sqlite3.Error:
                            pass
        if not enabled:
            checks.append(_check("intraday", "分时采集", "skip",
                                 "未启用分时采集（data.intraday_enabled=false/auto 未检出）；不是故障",
                                 "需要分时：MINUTE=1 安装分钟 cron"))
        else:
            mc = (hb.probe(thresholds={"minute": hb.MINUTE_THRESHOLD},
                           now=now, engine_enabled=False)
                  .get("checks") or {}).get("minute") or {}
            if mc.get("state") == "not-due":
                checks.append(_check("intraday", "分时采集", "green",
                                     "已启用（当前非采集时段）"))
            elif mc.get("ok"):
                checks.append(_check("intraday", "分时采集", "green",
                                     "已启用，心跳正常"))
            else:
                age = mc.get("age_sec")
                checks.append(_check(
                    "intraday", "分时采集", "warn",
                    ("已启用但未见到 minute 心跳" if age is None else
                     f"minute 心跳 {int(age)}s 前，阈值 {int(hb.MINUTE_THRESHOLD)}s"),
                    "检查 m3_minute_intraday.sh / cron 与日志"))
    except Exception as exc:                # noqa: BLE001
        checks.append(_check("intraday", "分时采集", "warn",
                             f"检查失败：{type(exc).__name__}: {exc}",
                             "手动检查 minute cron"))

    # 4) 熔断态（只读；不锚定日亏基线）
    try:
        st = bridge.get_status()
        rd = bridge.risk.describe(float(st.get("total_value") or 0.0))
        halts = [k for k in ("drawdown_halt", "daily_loss_halt") if rd.get(k)]
        checks.append(_check(
            "risk", "风控熔断",
            "red" if halts else "green",
            ("当前熔断：" + "、".join(halts)) if halts
            else f"未熔断；回撤 {rd.get('drawdown_pct')}% / "
                 f"日亏 {rd.get('daily_loss_pct')}%",
            "查 risk_state / ai:decide 拒因；不要手工改峰值"))
    except Exception as exc:                # noqa: BLE001
        checks.append(_check("risk", "风控熔断", "warn",
                             f"检查失败：{type(exc).__name__}: {exc}",
                             "status --json 手动复核"))

    reds = [c["id"] for c in checks if c["status"] == "red"]
    warns = [c["id"] for c in checks if c["status"] == "warn"]
    out = {"ok": not reds, "checked_at": (now or datetime.now()).isoformat(
               timespec="seconds"), "today": day,
           "account_db": str(bridge.account_db_path),
           "checks": checks, "red": reds, "warn": warns,
           "alerts": [f"{c['name']}：{c['detail']}" for c in checks
                      if c["status"] in ("red", "warn")],
           "note": "只读巡检；red 需处理，warn 需看趋势"}
    return out


def write_status(status: dict, path: Optional[str | Path] = None) -> str:
    p = Path(path) if path else OPS_STATUS_REL
    p = Path(p)
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.parent / (p.name + ".tmp")
        tmp.write_text(json.dumps(status, ensure_ascii=False, indent=1),
                       encoding="utf-8")
        os.replace(tmp, p)
        return str(p)
    except OSError:
        return ""


def read_status(path: Optional[str | Path] = None) -> dict:
    p = Path(path) if path else OPS_STATUS_REL
    try:
        data = json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}
