"""
股票看板 - 后台实时调度器

在 Web 服务进程中运行，负责：
1. 盘中定时轮询大盘指数（30分钟）
2. 盘中定时轮询选股池实时行情（5分钟）
3. 每日 15:30 自动触发选股流水线

所有实时数据通过 /api/realtime 接口推送给前端。

行情抓取与解析统一复用 src.utils 与 src.collector.akshare_fetcher，
本模块只保留「调度」与「选股池实时行情」相关逻辑。
"""

import logging
import threading
import time
from datetime import time as dtime, datetime, timedelta
from typing import Optional

from src.utils import now_cn, curl_get, tc_encode, parse_tc_line, split_tc_response

logger = logging.getLogger(__name__)

# ── 实时价格缓存（线程安全） ──
_realtime_cache: dict = {}
_cache_lock = threading.Lock()

# ── 活跃选股代码（由 routes 在启动时注入） ──
_active_codes: list[str] = []


def set_active_codes(codes: list[str]):
    global _active_codes
    _active_codes = codes


def get_realtime_cache() -> dict:
    """获取实时行情快照（线程安全）"""
    with _cache_lock:
        return dict(_realtime_cache)


# ── 工具函数 ──

def _is_trading_time() -> bool:
    """A股交易时间判断：周一至周五 9:30-11:30, 13:00-15:00（Asia/Shanghai）"""
    now = now_cn()
    if now.weekday() >= 5:  # 周六日
        return False
    t = now.time()
    return (dtime(9, 30) <= t <= dtime(11, 30) or
            dtime(13, 0) <= t <= dtime(15, 0))


# ── 复盘节奏解析（ai_review.days/time，纯函数可单测） ──

_WEEKDAY_ALIAS = {"mon": 0, "tue": 1, "wed": 2, "thu": 3,
                  "fri": 4, "sat": 5, "sun": 6}


def _parse_review_days(raw) -> set:
    """解析 ai_review.days → weekday() 数字集合。

    支持 ["sat"] / ["mon","wed","fri"] / ["daily"] / [5]；
    全非法回退 {5}（周六，保持历史行为）。
    """
    days = set()
    items = raw if isinstance(raw, list) else [raw]
    for it in items:
        if isinstance(it, bool):
            continue
        if isinstance(it, int) and 0 <= it <= 6:
            days.add(it)
            continue
        s = str(it or "").strip().lower()
        if s == "daily":
            return set(range(7))
        if s in _WEEKDAY_ALIAS:
            days.add(_WEEKDAY_ALIAS[s])
    if not days:
        logger.warning("[复盘] ai_review.days 非法（%r），回退周六", raw)
        return {5}
    return days


def _parse_review_time(raw) -> dtime:
    """解析 ai_review.time（HH:MM）→ time；非法回退 00:00。"""
    try:
        h, m = str(raw or "00:00").strip().split(":")
        t = dtime(int(h), int(m))
        if not (0 <= t.hour <= 23 and 0 <= t.minute <= 59):
            raise ValueError(raw)
        return t
    except (ValueError, AttributeError):
        logger.warning("[复盘] ai_review.time 非法（%r），回退 00:00", raw)
        return dtime(0, 0)


def _review_due(now, days: set, at: dtime, last_date) -> bool:
    """纯判定：今天在 days 内 + 已过当天时刻 + 今天没跑过。"""
    if last_date is not None and last_date == now.date():
        return False
    if now.weekday() not in days:
        return False
    return now.time() >= at


def _parse_hhmm(raw):
    """HH:MM → time；非法回 None（调度器用）。"""
    try:
        parts = str(raw).split(":")
        return dtime(int(parts[0]), int(parts[1]))
    except (ValueError, TypeError, IndexError):
        logger.warning("[调度器] 时刻格式非法: %r", raw)
        return None


# ── 数据采集任务 ──

def fetch_stock_realtime(codes: list[str]) -> dict[str, dict]:
    """批量获取股票实时行情（腾讯 qt.gtimg.cn）"""
    if not codes:
        return {}
    tc_codes = [tc_encode(c) for c in codes]
    batch_size = 80
    results: dict[str, dict] = {}
    for i in range(0, len(tc_codes), batch_size):
        batch = tc_codes[i:i + batch_size]
        raw = curl_get(f"https://qt.gtimg.cn/q={','.join(batch)}", timeout=20)
        if raw:
            for val in split_tc_response(raw):
                q = parse_tc_line(val)
                if q:
                    results[q['code']] = q
        if i + batch_size < len(tc_codes):
            time.sleep(0.3)
    return results


# ── 调度器 ──

class MarketScheduler:
    """后台行情调度器，作为 daemon 线程运行"""

    def __init__(self):
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None

        # 配置
        self.index_interval = 30 * 60       # 大盘轮询间隔（秒）
        self.stock_interval = 5 * 60        # 选股池轮询间隔（秒）
        self.daily_time = dtime(15, 30)     # 每日自动运行时间
        # 初始化为当前时间，配合 start() 中的首次立即轮询，避免后台线程启动时重复触发
        self._last_index_time = time.time()
        self._last_stock_time = time.time()
        # 启动时从数据库检查今日是否已完成流水线，避免重启后重复触发
        self._last_daily_date = self._get_last_completed_date()
        # 每日流水线的重试预算（审计 N10）：失败不再每 30 秒全市场重跑一次
        self._daily_attempts = 0
        self._daily_attempt_date = None
        self._daily_give_up_logged = False
        self.daily_max_attempts = 3        # 3 次仍未成功就当日放弃并告警
        # 周六复盘状态（避免重启后重复触发）
        self._last_review_date = self._get_last_review_date()
        # 复盘进行中标志：防止并发/30s 洪水式重复触发
        self._review_in_progress = False
        # 新闻舆情幂等标记（2026-10-19）：{时刻: 日期} / 摘要日期
        self._last_news_ingest_at = None
        self._last_news_summary = None
        # 收盘检阅（2026-11-28）：首跑/重试各自只一次；事件检查独立低频
        self._last_close_review = None
        self._close_review_attempts = {}
        self._close_review_refresh_done = None
        self._last_event_check = None
        self._last_weekly_review = None
        # 每周数据维护（2026-10-21）：股息 + 信号前向收益
        self._last_weekly_refresh = None
        self._weekly_in_progress = False

    def _get_last_completed_date(self):
        """从数据库获取最新完成运行的日期，用于避免重启后重复触发当日流水线"""
        try:
            from src.models.database import RunLogDAO
            run_id = RunLogDAO().get_latest_completed_run_id()
            if run_id:
                # run_id 格式：YYYYMMDD_HHMMSS
                date_str = run_id.split('_')[0]
                return datetime.strptime(date_str, "%Y%m%d").date()
        except Exception:
            pass
        return None

    def _get_last_review_date(self):
        """从 ai_journal 表获取最新复盘日期，避免重启后重复触发"""
        try:
            from src.models.ai_watchlist import AiJournalDAO
            latest = AiJournalDAO().get_latest()
            if latest:
                return datetime.strptime(
                    latest['journal_date'], "%Y-%m-%d"
                ).date()
        except Exception:
            pass
        return None

    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        # 首次启动时立即从数据库加载选股代码并抓行情
        global _active_codes
        if not _active_codes:
            try:
                from src.models.database import ScreeningResultDAO
                stocks = ScreeningResultDAO().get_latest_results()
                _active_codes = [s['code'] for s in stocks]
            except Exception:
                pass
        self._poll_indices()
        self._last_index_time = time.time()
        self._poll_stocks(force=True)
        self._last_stock_time = time.time()
        logger.info("[调度器] 已启动")

    def stop(self):
        self._stop.set()
        logger.info("[调度器] 已停止")

    def _run(self):
        while not self._stop.is_set():
            try:
                now = time.time()
                # 大盘指数（不限交易时间）
                if now - self._last_index_time >= self.index_interval:
                    self._poll_indices()
                    self._last_index_time = now

                # 选股池实时行情（仅交易时间）
                if now - self._last_stock_time >= self.stock_interval:
                    if _is_trading_time():
                        self._poll_stocks()
                    self._last_stock_time = now

                # 每日收盘流水线（交易日 15:30 后触发一次）
                self._check_daily_pipeline()

                # 定时 AI 观察池复盘（ai_review.days/time，默认周六 00:00）
                self._check_scheduled_review()

                # 新闻舆情（2026-10-19）：到点抓取 + 到点 AI 摘要
                self._check_news_jobs()

                # 每周数据维护（2026-10-21）：真实股息 + 信号前向收益
                self._check_weekly_data_refresh()

            except Exception as e:
                logger.warning(f"[调度器] 运行异常: {e}")
            # 每 30 秒检查一次停止标志
            self._stop.wait(30)

    def _poll_indices(self):
        """轮询大盘指数并存入数据库（委托 collector 统一实现）"""
        from src.models.database import MarketIndexDAO
        from src.collector.akshare_fetcher import fetch_market_index
        try:
            indices = fetch_market_index()
            if indices:
                MarketIndexDAO().save(indices)
                names = [i['index_name'] for i in indices]
                logger.info(f"[调度器] 大盘更新: {', '.join(names)}")
        except Exception as e:
            logger.warning(f"[调度器] 大盘轮询失败: {e}")

    def _poll_stocks(self, force=False):
        """轮询选股池实时行情并更新缓存"""
        global _realtime_cache, _active_codes
        codes = _active_codes
        if not codes:
            return
        # 非强制模式下，非交易时间跳过
        if not force and not _is_trading_time():
            return
        try:
            quotes = fetch_stock_realtime(codes)
            if quotes:
                with _cache_lock:
                    _realtime_cache.update(quotes)
                logger.info(
                    f"[调度器] 实时行情更新: {len(quotes)} 只")
        except Exception as e:
            logger.warning(f"[调度器] 行情轮询失败: {e}")

    def _check_daily_pipeline(self):
        """检查是否需要触发每日流水线。

        重试预算（审计 N10）：旧实现只在成功时记 `_last_daily_date`，异常分支不记
        → 调度循环每 30 秒就重跑一次全市场采集（数千次 akshare 调用）直到午夜；
        反过来 `run_daily_pipeline` 因锁竞争返回 False（orchestrator:217-219）时
        返回值被忽略，"跳过"却被当成"今日已完成"，收盘那次选股就永久丢了。
        现在：失败/跳过都消耗每日预算（默认 3 次），用尽后当日放弃并 error 告警一次；
        只有真正跑完（返回 True）才置完成。与 `_run_review` 的"失败也标记、防洪水"
        取向一致，但这里保留有限次重试，因为收盘选股比周复盘更值得再试。
        """
        now = now_cn()
        today = now.date()
        # 交易日 + 时间超过 15:30 + 当天未运行过
        if now.weekday() >= 5:
            return
        if now.time() < self.daily_time:
            return
        if self._last_daily_date == today:
            return
        if self._daily_attempt_date != today:
            self._daily_attempt_date = today
            self._daily_attempts = 0
            self._daily_give_up_logged = False
        if self._daily_attempts >= self.daily_max_attempts:
            if not self._daily_give_up_logged:
                self._daily_give_up_logged = True
                logger.error(
                    "[调度器] 今日流水线已尝试 %d 次仍未完成，本日不再重试；"
                    "请查日志或手动执行 python -m src.main run",
                    self._daily_attempts)
            return

        self._daily_attempts += 1
        logger.info("[调度器] 触发每日选股流水线（今日第 %d/%d 次尝试）...",
                    self._daily_attempts, self.daily_max_attempts)
        try:
            from src.orchestrator import run_daily_pipeline
            from src.config import load_config
            config = load_config()
            ok = run_daily_pipeline(config)
            if not ok:
                # 锁竞争 = 跳过，不是完成：不置 _last_daily_date，预算内下轮再试
                logger.warning("[调度器] 流水线被跳过（已有实例在跑），今日未完成，稍后重试")
                return
            self._last_daily_date = today
            logger.info("[调度器] 每日流水线完成")

            # 流水线后追加 K 线数据拉取（非致命：失败/跳过只告警，
            # 不阻断其后的温度计快照——2026-11-03 实录：能力边界异常逃逸
            # 让快照整天缺席）
            try:
                self._fetch_kline_daily(config)
            except Exception as e:
                logger.warning(f"[调度器] K线增量阶段异常（不阻断快照）: {e}")

            # 基准指数日线（2026-11-21，Issue #10）：子项目 CSI300 曲线与超额对照
            # 需要每交易日更新；原实现只在周六维护里刷，实测会 stale 约一周。
            try:
                from src.outcome_service import refresh_benchmarks
                bstats = refresh_benchmarks(config)
                logger.info("[调度器] 基准指数日线: %s", bstats)
            except Exception as e:
                logger.warning(f"[调度器] 基准指数日线刷新失败: {e}")

            # F2（2026-10-30 重提，U9-A 昨晚实证解链）：市场状态日频快照。
            # 依赖当日 daily_close 覆盖层（采集阶段已落全市场收盘）+ kline 历史；
            # 当日向量的广度/波动率/流动性由覆盖层补全市场样本（见 market_state
            # _load_overlay）。失败只告警：快照可由 backfill_market_state --force
            # 补算，不该拖垮收盘选股主流程。
            try:
                from src.research.market_state import snapshot_day
                sv = snapshot_day(today.strftime("%Y-%m-%d"))
                logger.info("[调度器] market_state 快照: %s coverage=%s",
                            sv.status, sv.coverage)
            except Exception as e:
                logger.warning(f"[调度器] market_state 快照失败: {e}")

            # AI 分析：自带 Key（config/local.yaml + .env，zhipu/glm-4.5-flash）
            # 已配置，恢复每日自动触发（2026-11-16 用户指令）。此前 2026-09-21
            # 因免费通道（Zen/Pollinations）死亡而停用；现走用户 Key，实测链路
            # 通（生产 000792 分析入库）。开关 ai.enabled（默认 true）；
            # 未配置 Key 时 analyze_batch 落失败记录、不空转。
            if config.get("ai", {}).get("enabled", True):
                try:
                    self._trigger_ai_analysis_async(config)
                except Exception as e:
                    logger.warning(f"[调度器] AI 分析触发失败（不阻断流水线）: {e}")
        except Exception as e:
            logger.warning(f"[调度器] 每日流水线失败: {e}")

    def _check_weekly_data_refresh(self):
        """周六维护：刷新年报分红 + 交易日历未来段 + qfq 锚点重锚 + 基准日线
        + 分析前向收益 + 深层字段全量（批19-b）。

        到点时刻取自 ``outcomes.refresh_weekday`` / ``refresh_time``（默认周六 09:00），
        qfq 重锚与深层字段段没有自己的时点，跟着这一班车走。

        顺序有讲究（批20-b）：分红 → 日历 → **qfq 重锚** → 前向收益 → 深层字段。
        分红会移动前复权锚点，所以重锚排在分红之后；前向收益用 close 算且算出即冻结，
        所以重锚必须排在它之前。深层字段最贵，放最后，不拖前面几件的时点。

        价值投资不需要实时：每周一次足够；重复执行幂等（已冻结的收益不重算）。

        到点判定留在调度循环线程里，**执行**交给后台线程（审计 N9）：旧实现把
        可能跑上数小时的 `ensure_dividend_data` / 日历延长 / `refresh_outcomes`
        直接跑在主循环线程上，期间 `self._stop.wait(30)` 拿不到执行权——实时行情
        轮询停摆、当天 15:30 的流水线根本不会被判定，`systemctl stop` 还会等到
        `_scheduler.stop()` 超时后被 SIGKILL 打断在数据库写入中间。
        这与 `_check_scheduled_review` / `_run_review` 已有的模式对齐。
        """
        try:
            from src.config import load_config
            cfg = load_config()
        except Exception:
            cfg = {}
        out_cfg = cfg.get('outcomes', {}) or {}
        try:
            weekday = int(out_cfg.get('refresh_weekday', 5))
        except (TypeError, ValueError):
            weekday = 5
        at = _parse_hhmm(out_cfg.get('refresh_time', '09:00')) or dtime(9, 0)
        now = now_cn()
        if not _review_due(now, {weekday}, at, self._last_weekly_refresh):
            return
        if self._weekly_in_progress:
            return

        self._last_weekly_refresh = now.date()
        self._weekly_in_progress = True
        threading.Thread(target=self._run_weekly_refresh,
                         args=(cfg, out_cfg), daemon=True,
                         name="weekly-refresh").start()

    def _run_weekly_refresh(self, cfg: dict, out_cfg: dict):
        """后台执行周六维护；异常只记日志，不把进行中标志卡死。"""
        try:
            try:
                from src.collector.dividend_fetcher import ensure_dividend_data
                ensure_dividend_data(cfg)
            except Exception as e:
                logger.warning(f"[调度器] 股息刷新失败: {e}")
            # 交易日历未来段（2026-10-27，Issue #8）：每周按新浪源延长
            # （源覆盖到哪写到哪；2027 休市安排发布后下一次运行自动跟上）
            try:
                from src.collector.trading_calendar import (backfill_trading_calendar,)
                cal = backfill_trading_calendar()
                logger.info(f"[调度器] 交易日历维护: {cal.get('future')}")
            except Exception as e:
                logger.warning(f"[调度器] 交易日历维护失败: {e}")
            # qfq 锚点重锚（批20-b）：必须排在 refresh_outcomes **之前**——前向收益
            # 用 kline 的 close 算（analyzer/outcomes.py）且算出即冻结不重算，
            # 先把价格口径统一到本窗口锚点，新冻结的收益才不会带批次台阶。
            # 限量/限时/进度表续跑（config: qfq_anchor），慢活有上限。
            try:
                from src.collector.qfq_anchor import run_weekly_qfq_anchor
                qfq = run_weekly_qfq_anchor(cfg)
                logger.info(f"[调度器] qfq 锚点重锚: 锚点 {qfq.get('anchor')}，"
                            f"重锚 {qfq.get('done')} 只 / partial {qfq.get('partial')}"
                            f" / 源不支持 {qfq.get('skipped_unsupported')}，"
                            f"剩余 {qfq.get('remaining')} 只")
            except Exception as e:
                logger.warning(f"[调度器] qfq 锚点重锚失败: {e}")
            if out_cfg.get('enabled', True):
                try:
                    from src.outcome_service import refresh_benchmarks, refresh_outcomes
                    refresh_benchmarks(cfg)
                    refresh_outcomes(cfg)
                except Exception as e:
                    logger.warning(f"[调度器] 前向收益刷新失败: {e}")
            # 财务汇总全量重建（2026-12-05）：日线/财务历史增量只重建候选池，
            # 非候选（尤其北交所）的 financial_summary 会长期缺失（Q1 实录 308 只
            # BJ 全部有 financial_history 却无 summary）。每周从历史全量重算一次，
            # 只读历史、不拉网络；失败不阻断后续深层字段刷新。
            try:
                from src.collector.akshare_fetcher import rebuild_financial_summaries
                rebuild_financial_summaries(None)
                logger.info("[调度器] financial_summary 全量重建完成")
            except Exception as e:
                logger.warning(f"[调度器] financial_summary 全量重建失败: {e}")
            # 深层字段全量刷新（批19-b）：平日增量只补近窗口缺口、上游供不出还会冷却，
            # 周六在这里以 force_full 重拉一次（限量/限时/进度表续跑）。放在最后，
            # 前面几件的时点不受这段慢活影响。
            try:
                from src.collector.weekly_deep_refresh import run_weekly_deep_refresh
                run_weekly_deep_refresh(cfg)
            except Exception as e:
                logger.warning(f"[调度器] 深层字段周刷新失败: {e}")
        except Exception as e:
            logger.warning(f"[调度器] 每周维护线程异常: {e}", exc_info=True)
        finally:
            self._weekly_in_progress = False

    def _fetch_kline_daily(self, config: dict | None = None):
        """每日拉取观察池+候选股的K线数据（增量更新），并轮换补全市场陈旧票。

        单只失败不中止整个阶段（2026-11-03 实录）：北交所代码进入增量范围后，
        腾讯/新浪路径抛 ``SourceUnsupportedError``（能力边界，非"没数据"）逃逸出
        循环 → 整个阶段中止、其后的温度计快照也被跳过。现在：能力边界→跳过
        计数；网络/源异常→告警计数；两者都不影响其余代码与后续阶段。

        全市场轮换（2026-11-16 用户指令"市场日线保持新鲜"）：活跃池（观察池+
        Top25）每日必刷；**其余票按"最陈旧优先"每天补一批**（限量+限时）。
        实测单只增量 ~4.3s（东财失败退腾讯），全市场 5400 只约 6.4 小时，
        每日全量不可行；轮换让"停更跨度"有上界（约 ceil(5400/日批) 个交易日），
        且天然续跑——今天没轮到的明天仍是最陈旧。开关见 config.yaml
        ``kline.full_market_daily_limit`` / ``kline.full_market_max_seconds``。
        """
        from src.models.database import KlineDAO
        from src.collector.akshare_fetcher import (
            fetch_kline_data, SourceUnsupportedError,
        )
        from src.models.ai_watchlist import AiWatchlistDAO
        from src.models.database import ScreeningResultDAO

        # 合并需要拉取的代码：观察池 + 候选股 Top25
        watchlist = AiWatchlistDAO().get_all()
        codes = {w['code'] for w in watchlist}
        try:
            candidates = ScreeningResultDAO().get_latest_results(limit=25)
            codes.update(c['code'] for c in candidates)
        except Exception:
            pass

        dao = KlineDAO()
        if codes:
            self._refresh_kline_codes(codes, dao, fetch_kline_data,
                                      SourceUnsupportedError,
                                      label="活跃池")
        kline_cfg = (config or {}).get("kline", {}) or {}
        try:
            limit = int(kline_cfg.get("full_market_daily_limit", 600))
            budget = float(kline_cfg.get("full_market_max_seconds", 1500))
        except (TypeError, ValueError):
            limit, budget = 0, 0.0
        if limit > 0:
            self._rotate_stale_kline(dao, fetch_kline_data,
                                     SourceUnsupportedError, limit, budget)

    def _refresh_kline_codes(self, codes, dao, fetch_kline_data,
                             source_unsupported, label):
        """按代码集合增量补 K 线（活跃池用）；失败/能力边界不中止整批。"""
        success = skipped = failed = 0
        for code in codes:
            latest = dao.get_latest_date(code)
            try:
                records = fetch_kline_data(code, start_date=latest)
            except source_unsupported as e:
                skipped += 1
                logger.info(f"[调度器] K线拉取跳过（源能力边界）{code}: {e}")
                continue
            except Exception as e:
                failed += 1
                logger.warning(f"[调度器] K线拉取失败（下轮自愈）{code}: {e}")
                continue
            if records:
                dao.upsert_many(code, records)
                success += 1
        logger.info(f"[调度器] K线拉取完成({label}): {success}/{len(codes)} 只成功"
                    f"（跳过 {skipped} 能力边界 / 失败 {failed}）")

    def _rotate_stale_kline(self, dao, fetch_kline_data, source_unsupported,
                            limit: int, budget: float):
        """全市场轮换：最陈旧的 ``limit`` 只增量补，最多跑 ``budget`` 秒。"""
        import time

        from src.models.database import db_conn
        with db_conn() as conn:
            end = conn.execute("SELECT MAX(trade_date) AS d FROM kline_daily"
                               ).fetchone()["d"]
            if not end:
                return
            rows = conn.execute(
                "SELECT code FROM kline_daily GROUP BY code "
                "HAVING MAX(trade_date) < ? ORDER BY MAX(trade_date) ASC LIMIT ?",
                (end, limit)).fetchall()
        targets = [r["code"] for r in rows]
        if not targets:
            logger.info("[调度器] K线全市场轮换：无陈旧票")
            return
        started = time.monotonic()
        done = skipped = failed = 0
        for code in targets:
            if time.monotonic() - started > budget:
                logger.info("[调度器] K线全市场轮换达时间预算（已补 %s/%s 只）",
                            done, len(targets))
                break
            latest = dao.get_latest_date(code)
            try:
                records = fetch_kline_data(code, start_date=latest)
            except source_unsupported:
                skipped += 1
                continue
            except Exception as e:
                failed += 1
                logger.warning(f"[调度器] K线轮换失败（下轮自愈）{code}: {e}")
                continue
            if records:
                dao.upsert_many(code, records)
                done += 1
        logger.info(f"[调度器] K线全市场轮换: 补 {done}/{len(targets)} 只"
                    f"（跳过 {skipped} / 失败 {failed}），耗时 "
                    f"{time.monotonic() - started:.0f}s")

    def _check_news_jobs(self):
        """新闻后台轮询 + AI 舆情摘要（节奏见 config.yaml news 段）。

        抓取：活跃时段内按 poll_interval_min 循环拉，每只票有 code_cooldown_min
        冷却（以库内 fetched_at 为准，重启不失效）——既保证"即时"，又不刷爆数据源。
        摘要：每天到点跑一次，写 news_digest。
        """
        from src.config import load_config
        cfg = load_config().get("news", {})
        if not cfg or cfg.get("enabled", True) is False:
            return
        now = now_cn()
        today = now.date()

        # ① 后台轮询抓取
        hours = cfg.get("active_hours") or [7, 23]
        in_window = (hours[0] <= now.hour <= hours[1])
        interval = int(cfg.get("poll_interval_min", 15))
        if in_window and interval > 0:
            last = self._last_news_ingest_at
            if last is None or (now - last).total_seconds() >= interval * 60:
                self._last_news_ingest_at = now
                threading.Thread(target=self._run_news_ingest, daemon=True).start()

        # ② 每日 AI 摘要
        sat = _parse_hhmm(cfg.get("summary_time", "18:30"))
        if sat is not None and self._last_news_summary != today and now.time() >= sat:
            self._last_news_summary = today
            threading.Thread(target=self._run_news_summary, daemon=True).start()

        # ③ 收盘检阅（F1，15:45 首跑 / 18:30 重试；失败不阻塞主循环）
        self._check_close_review(cfg, now)
        # ④ 盘中重大事件（F1.5）：只落提醒，不交易
        self._check_news_events(cfg, now)
        # ⑤ 周度收盘检阅汇总（F2，默认周六 09:30）
        self._check_weekly_news(cfg, now)

    def _is_trading_day(self, day) -> bool:
        try:
            from src.models.database import db_conn
            with db_conn() as conn:
                row = conn.execute(
                    "SELECT is_open FROM trading_calendar "
                    "WHERE market_id = 'CN' AND trade_date = ?",
                    (day.isoformat(),)).fetchone()
            if row is not None:
                return bool(row["is_open"])
        except Exception:
            pass
        return day.weekday() < 5

    def _check_close_review(self, cfg: dict, now):
        if not cfg.get("review_enabled", False):
            return
        today = now.date()
        if not self._is_trading_day(today):
            return
        from src.models.news_review import NewsReviewDAO
        dao = NewsReviewDAO()
        date_s = today.isoformat()
        review = dao.get_review(date_s)
        if review:
            self._last_close_review = today
            refresh = _parse_hhmm(cfg.get("review_refresh_time", "20:55"))
            if (refresh is not None and now.time() >= refresh
                    and self._close_review_refresh_done != today):
                self._close_review_refresh_done = today
                if (review.get("status") or "") != "annotated":
                    asof = ""
                    try:
                        from src.paper_bridge import load_panel_snapshot
                        snap = load_panel_snapshot()
                        asof = snap.get("asof") if snap.get("available") else ""
                    except Exception:
                        asof = ""
                    if asof == date_s:
                        threading.Thread(target=self._run_close_review,
                                         args=(False,), daemon=True).start()
                        logger.info("[收盘检阅] 面板已更新到 %s，刷新当日笔记",
                                    date_s)
            return
        if self._last_close_review == today:
            return
        first = _parse_hhmm(cfg.get("review_time", "15:45"))
        retry = _parse_hhmm(cfg.get("review_retry_time", "18:30"))
        attempts = self._close_review_attempts.get(date_s, 0)
        if first is None or now.time() < first:
            return
        if attempts >= 1 and (retry is None or now.time() < retry):
            return
        if attempts >= 2:
            return
        self._close_review_attempts[date_s] = attempts + 1
        threading.Thread(target=self._run_close_review,
                         args=(attempts == 0,), daemon=True).start()

    @staticmethod
    def _run_close_review(first_attempt: bool = True):
        try:
            from src.config import load_config
            from src.news_review import run_close_review
            cfg = load_config()
            # 首跑允许回退稿兜底；18:30 重试 / 20:55 刷新失败时保留已发布笔记
            res = run_close_review(cfg=cfg, allow_fallback=first_attempt)
            logger.info("[收盘检阅] %s：%s（新闻 %s 条 / 事件 %s 条）",
                        "ok" if res.get("ok") else "failed",
                        res.get("status") or res.get("reason"),
                        res.get("item_count"), res.get("event_count"))
        except Exception as e:                    # noqa: BLE001
            logger.warning("[收盘检阅] 异常（%s 次）: %s",
                           "首跑" if first_attempt else "重试", e)

    def _check_news_events(self, cfg: dict, now):
        if not cfg.get("event_check_enabled", False):
            return
        if not self._is_trading_day(now.date()):
            return
        start = _parse_hhmm(cfg.get("event_active_start", "09:30"))
        end = _parse_hhmm(cfg.get("event_active_end", "15:05"))
        if start is None or end is None or not (start <= now.time() <= end):
            return
        every = int(cfg.get("event_check_min", 10))
        last = self._last_event_check
        if every <= 0 or (last is not None
                          and (now - last).total_seconds() < every * 60):
            return
        self._last_event_check = now
        threading.Thread(target=self._run_news_events, daemon=True).start()

    @staticmethod
    def _run_news_events():
        try:
            from datetime import timedelta as _td
            from src.models.news import NewsDAO
            from src.models.news_review import NewsEventDAO
            from src.news_review import rules
            from src.news_review.pipeline import link_news
            from src.news_review.facts import target_facts
            from src.models.database import db_conn
            from src.config import load_config
            from src.utils import now_cn as _now

            cfg = load_config().get("news", {})
            now = _now()
            lookback = int(cfg.get("event_lookback_min", 90))
            start = (now - _td(minutes=lookback)).strftime("%Y-%m-%d %H:%M:%S")
            end = (now + _td(minutes=1)).strftime("%Y-%m-%d %H:%M:%S")
            with db_conn() as conn:
                targets = target_facts(conn, now.strftime("%Y-%m-%d"))
            raw = NewsDAO().between(start, end, limit=200)
            if not raw:
                return
            news = link_news(raw, targets)
            NewsDAO().apply_linkage(news)
            events = rules.build_events(
                news, {t["code"]: t.get("name") or "" for t in targets},
                now=now.strftime("%Y-%m-%d %H:%M:%S"),
                limits=cfg.get("event_limits") or {"P0": 5, "P1": 10})
            added = NewsEventDAO().upsert_many(events)
            if added:
                logger.info("[新闻事件] 新增 %d 条（P0/P1，只提醒）", added)
        except Exception as e:                    # noqa: BLE001
            logger.warning("[新闻事件] 检查异常: %s", e)

    @staticmethod
    def _run_news_ingest():
        """抓取新闻入库（后台线程）：带每票冷却，避免频繁打数据源。"""
        try:
            from src.collector import news_fetcher
            from src.config import load_config
            cfg = load_config().get("news", {})
            scope = {"include_pinned": True,
                     "include_watchlist_ai": True,
                     "include_pool": bool(cfg.get("include_pool", False))}
            news_fetcher.ingest(
                sources=news_fetcher.sources_from_config(cfg),
                per_code=int(cfg.get("per_code", 8)),
                cooldown_min=int(cfg.get("code_cooldown_min", 15)),
                market_cooldown_min=int(cfg.get("market_cooldown_min", 60)),
                market_per_run=int(cfg.get("market_per_run", 20)),
                market_total=int(cfg.get("market_total", 0)),
                **scope)
        except Exception as e:
            logger.warning("[调度器] 新闻抓取异常: %s", e)

    @staticmethod
    def _run_news_summary():
        """AI 逐条情绪判定 + 舆情日报（后台线程）。"""
        try:
            from src.analyzer.ai_analyzer import AiAnalyzer
            from src.analyzer.news_summarizer import summarize_news
            from src.collector import news_fetcher
            from src.config import load_config
            from src.models.news import NewsDAO

            cfg = load_config()
            news_cfg = cfg.get("news", {})
            hours = int(news_cfg.get("lookback_hours", 24))
            since = (now_cn() - timedelta(hours=hours)).strftime("%Y-%m-%d %H:%M")
            scope = {"include_pinned": True,
                     "include_watchlist_ai": True,
                     "include_pool": bool(news_cfg.get("include_pool", False))}
            codes = news_fetcher.target_codes(**scope)
            dao = NewsDAO()
            items = dao.for_codes([c for c, _ in codes],
                                  limit_per_code=int(news_cfg.get("per_code", 8)),
                                  since=since, unsummarized_only=True)
            items += dao.latest(
                limit=int(news_cfg.get("market_items_in_summary", 10)),
                only_market=True, since=since, unsummarized_only=True)
            if not items:
                logger.info("[调度器] 无新新闻可摘要，跳过")
                return
            analyzer = AiAnalyzer(cfg.get("ai", {}))
            res = summarize_news(analyzer, items,
                                 {c: n for c, n in codes},
                                 now_cn().strftime("%Y-%m-%d"),
                                 scope="钉选股 + AI观察池 + 市场要闻",
                                 max_items=int(news_cfg.get("max_items", 30)))
            if not res:
                logger.warning("[调度器] 舆情摘要失败")
                return
            dao.apply_sentiment(res["judgments"])
            dao.save_digest(now_cn().strftime("%Y-%m-%d"), res["content_md"],
                            overall=res["overall"], scope=res["scope"],
                            model=res["model"], item_count=len(items),
                            usage=res["usage"])
            logger.info("[调度器] 舆情日报已写入（%d 条 / 判定 %d）",
                        len(items), len(res["judgments"]))
        except Exception as e:
            logger.warning("[调度器] 舆情摘要异常: %s", e)

    def _check_weekly_news(self, cfg: dict, now):
        if not cfg.get("weekly_enabled", False):
            return
        try:
            day = int(cfg.get("weekly_day", 5))
        except (TypeError, ValueError):
            day = 5
        if now.weekday() != day:
            return
        t = _parse_hhmm(cfg.get("weekly_time", "09:30"))
        if t is None or now.time() < t:
            return
        today = now.date()
        if self._last_weekly_review == today:
            return
        from src.news_review.weekly import week_bounds
        from src.models.news_review import NewsWeeklyDAO
        start, end = week_bounds(today.isoformat())
        if NewsWeeklyDAO().get(end):
            self._last_weekly_review = today
            return
        self._last_weekly_review = today
        threading.Thread(target=self._run_weekly_news,
                         args=(end,), daemon=True).start()

    @staticmethod
    def _run_weekly_news(week_end: str):
        try:
            from src.news_review.weekly import run_weekly
            res = run_weekly(week_end)
            logger.info("[新闻周报] %s → %s：%s 篇日笔记",
                        res.get("week_start"), res.get("week_end"),
                        (res.get("actions") or {}).get("reviews"))
        except Exception as e:                    # noqa: BLE001
            logger.warning("[新闻周报] 生成异常: %s", e)

    def _check_scheduled_review(self):
        """检查是否需要触发定时 AI 复盘（节奏见 ai_review.days/time）。

        当天已跑过（_last_review_date）或正在跑就跳过一次。
        _last_review_date 在 _run_review 成功/失败后才设置，
        避免失败重试时被错误跳过。
        """
        from src.config import load_config
        ai_review_cfg = load_config().get("ai_review", {})
        days = _parse_review_days(ai_review_cfg.get("days", ["sat"]))
        at = _parse_review_time(ai_review_cfg.get("time", "00:00"))
        if not _review_due(now_cn(), days, at, self._last_review_date):
            return
        if self._review_in_progress:
            logger.info("[复盘] 上次复盘仍在进行，跳过本次触发")
            return
        self._review_in_progress = True
        threading.Thread(target=self._run_review, daemon=True).start()

    def _run_review(self):
        """后台跑复盘，不阻塞主调度循环"""
        try:
            from src.analyzer.watchlist_reviewer import WatchlistReviewer
            from src.models.database import RunLogDAO
            from src.config import load_config

            config = load_config()
            ai_review_cfg = config.get("ai_review", {})
            if not ai_review_cfg.get("enabled", True):
                logger.info("[复盘] ai_review.enabled=False, 跳过")
                return

            run_id = now_cn().strftime("%Y%m%d_%H%M%S") + "_review"
            RunLogDAO().start_run(run_id)
            logger.info(f"[复盘] 启动周六复盘 run_id={run_id}")

            reviewer = WatchlistReviewer(config)
            result = reviewer.review(run_id)

            if result.get("skipped"):
                logger.info(f"[复盘] 跳过: {result.get('reason')}")
                RunLogDAO().complete_run(run_id, 0, 0, 0)
            else:
                new_count = len(result.get("new_watchlist", []))
                RunLogDAO().complete_run(run_id, 0, new_count, 0)
                logger.info(f"[复盘] 完成，观察池 {new_count} 只")

            # 只在成功后才标记当日已完成
            self._last_review_date = now_cn().date()
        except Exception as e:
            logger.warning(f"[复盘] 异常: {e}", exc_info=True)
            # 失败也标记当日已完成，避免 30s 洪水式重试
            self._last_review_date = now_cn().date()
            try:
                RunLogDAO().complete_run(
                    run_id, 0, 0, 0, f"error: {e}"
                )
            except Exception:
                pass
        finally:
            self._review_in_progress = False

    @staticmethod
    def _append_watchlist_stocks(stocks: list[dict], run_id: str) -> list[dict]:
        """把钉选 + AI 观察池里不在当前 TopN 的股票追加到分析批次。

        2026-12-09：每日批次过去只分析 screening_result 的 TopN，钉选/观察池
        只有面板手动按钮或周复盘，实际等于长期没有单股 AI 分析。这里补上，
        数据优先取最近 screening_result / stock_snapshot / financial_summary。
        """
        from src.models.ai_watchlist import AiWatchlistDAO
        from src.models.database import (
            FinancialSummaryDAO, ScreeningResultDAO, StockSnapshotDAO,
            WatchlistDAO,
        )
        seen = {s.get('code') for s in stocks}
        sources = list(WatchlistDAO().list_all()) + list(AiWatchlistDAO().get_all())
        extras = []
        sr_dao = ScreeningResultDAO()
        snap_dao = StockSnapshotDAO()
        fs_dao = FinancialSummaryDAO()
        fields = (
            'pe', 'pb', 'roe', 'debt_ratio', 'market_cap', 'revenue_growth',
            'profit_growth', 'gross_margin', 'net_margin', 'ocf_per_share',
            'dividend_yield', 'dividend_year', 'payout_ratio', 'score_detail',
        )
        for row in sources:
            code = str(row.get('code') or '').strip()
            if not code or code in seen:
                continue
            sr = sr_dao.get_latest_for_code(code) or {}
            snap = snap_dao.get_by_code(code) or {}
            fs = fs_dao.get(code) or {}
            name = (row.get('name') or sr.get('name')
                    or snap.get('name') or '').strip()
            if not name:
                continue
            base = {'code': code, 'name': name, 'run_id': run_id,
                    'run_date': run_id[:4] + '-' + run_id[4:6] + '-'
                    + run_id[6:8] if len(run_id) >= 8 else '',
                    'analysis_source': 'watchlist'}
            for key in fields:
                value = row.get(key)
                if value is None:
                    value = sr.get(key)
                if value is None:
                    value = snap.get(key)
                if value is None:
                    value = fs.get(key)
                base[key] = value
            base['score'] = sr.get('score') or 0
            base['reason'] = sr.get('reason')
            base['current_price'] = (row.get('snapshot_price')
                                     or snap.get('current_price'))
            extras.append(base)
            seen.add(code)
        return list(stocks) + extras

    @staticmethod
    def _reserve_stocks(run_id: str, limit: int) -> list[dict]:
        """取本轮未选中的 7 门通过者（rank 21+）作为 AI 失败候补。"""
        from src.models.database import ScreeningResultDAO
        if limit <= 0:
            return []
        rows = ScreeningResultDAO().get_results_for_run(
            run_id, selected_only=False)
        reserve = [dict(r) for r in rows
                   if not (r.get('selected_for_ai') or 0)]
        reserve.sort(key=lambda r: (
            r.get('rank') if r.get('rank') is not None else 10 ** 9,
            -(r.get('score') or 0)))
        out = reserve[:int(limit)]
        for r in out:
            r['run_id'] = run_id
            r['run_date'] = (r.get('run_date')
                             or (run_id[:4] + '-' + run_id[4:6] + '-'
                                 + run_id[6:8] if len(run_id) >= 8 else ''))
            r['analysis_source'] = 'reserve'
        return out

    @staticmethod
    def _ai_daily_params(config: dict) -> tuple[int, int]:
        """每日自动分析的 ``(并发, 下发间隔秒)``；config 缺省 = 4 / 10s。

        实测（2026-11-16）：串行版 20 只约 83 分钟（~4.2 分钟/只，LLM 调用
        占大头、60s 间隔占小头）。改并发后总时长≈批数×单只耗时，4 并发约
        15-20 分钟。面板手动队列不受这两个键影响。
        """
        ai = (config or {}).get("ai", {}) or {}
        try:
            workers = int(ai.get("daily_concurrency", 4))
        except (TypeError, ValueError):
            workers = 4
        try:
            interval = int(ai.get("daily_interval_seconds", 10))
        except (TypeError, ValueError):
            interval = 10
        return max(1, workers), max(0, interval)

    def _trigger_ai_analysis_async(self, config: dict):
        """在后台线程中异步触发 AI 分析（全量模式）"""
        import threading
        
        def _run_ai_analysis():
            try:
                from src.models.database import (
                    ScreeningResultDAO, RunLogDAO, PipelineProgressDAO
                )
                
                # 获取最新完成的 run_id
                run_id = RunLogDAO().get_latest_completed_run_id()
                if not run_id:
                    logger.warning("[AI分析] 无完成的流水线，跳过")
                    return
                
                stocks = ScreeningResultDAO().get_results_for_run(run_id)
                top_n_count = len(stocks)
                stocks = self._append_watchlist_stocks(stocks, run_id)
                if not stocks:
                    logger.warning("[AI分析] 无筛选结果，跳过")
                    return
                if len(stocks) > top_n_count:
                    PipelineProgressDAO().update(
                        run_id, ai_total=len(stocks),
                        stage_label=f'AI分析 {len(stocks)} 只（含钉选/观察池）')
                    logger.info(
                        f"[AI分析] 追加钉选/观察池 {len(stocks) - top_n_count} 只")

                # 富集财务历史数据（同 run_ai_analysis.py）
                from src.models.database import FinancialSummaryDAO
                fs_dao = FinancialSummaryDAO()
                for s in stocks:
                    fs = fs_dao.get(s['code'])
                    if fs:
                        for k, v in fs.items():
                            if k not in ('stock_code', 'updated_at') and v is not None:
                                s[k] = v
                
                logger.info(f"[调度器] 启动 AI 分析 {len(stocks)} 只股票...")
                
                # 进度回调：更新 pipeline_progress
                def on_progress(ai_done: int, ai_failed: int, idx: int):
                    PipelineProgressDAO().update(
                        run_id, 
                        ai_done=ai_done, 
                        ai_failed=ai_failed
                    )
                
                from src.ai_queue import analyze_batch_parallel

                workers, interval = self._ai_daily_params(config)
                logger.info(f"[调度器] AI 分析（并发 {workers}，间隔 {interval}s）"
                            f"{len(stocks)} 只股票...")
                analyzed_ok, analyzed_failed = analyze_batch_parallel(
                    stocks, run_id, interval_seconds=interval,
                    max_workers=workers, on_progress=on_progress
                )
                logger.info(f"[调度器] AI 分析完成: 成功 {analyzed_ok}/{len(stocks)}（失败 {analyzed_failed}）")

                # 2026-12-12：选中股失败时从 rank 21+ 候补补位。
                # 只补 source=topn 的失败；钉选/观察池失败不占候补名额。
                from src.models.database import AiAnalysisAttemptDAO
                attempts = AiAnalysisAttemptDAO().list_by_run(run_id)
                failed_topn = sum(
                    1 for a in attempts
                    if a.get('status') == 'failed'
                    and (a.get('source') or 'topn') == 'topn')
                if not attempts:
                    failed_topn = analyzed_failed
                reserve_limit = int(
                    ((config.get('screener') or {}).get('reserve_candidates', 4))
                    or 4)
                reserve = self._reserve_stocks(
                    run_id, min(failed_topn, reserve_limit))
                if reserve:
                    logger.info(
                        f"[调度器] 选中股失败 {failed_topn} 只，"
                        f"候补补位 {len(reserve)} 只...")
                    r_ok, r_fail = analyze_batch_parallel(
                        reserve, run_id, interval_seconds=interval,
                        max_workers=workers, on_progress=None)
                    analyzed_ok += r_ok
                    analyzed_failed += r_fail
                    logger.info(
                        f"[调度器] 候补补位完成: 成功 {r_ok}/{len(reserve)}"
                        f"（失败 {r_fail}）")

                # 发送Discord通知（如果配置了webhook）
                if analyzed_failed > 0:
                    from src.notifications.discord_notifier import get_discord_notifier
                    notifier = get_discord_notifier()
                    if notifier:
                        # 获取失败原因
                        from src.models.database import ScreeningResultDAO
                        failed_stocks = ScreeningResultDAO().get_results_for_run(run_id)
                        failed_reasons = []
                        for stock in failed_stocks:
                            if stock.get('ai_failed'):
                                reason = stock.get('ai_failure_reason', '未知原因')
                                failed_reasons.append(f"{stock['name']}({stock['code']}): {reason}")
                        
                        notifier.send_ai_failure_notification(
                            run_id=run_id,
                            failed_count=analyzed_failed,
                            failed_reasons=failed_reasons,
                            total_count=len(stocks)
                        )
                
                # 回写本次分析的 run_log.analyzed_count，保持运行记录完整
                RunLogDAO().update_analyzed_count(run_id, analyzed_ok)
            except Exception as e:
                logger.warning(f"[调度器] AI 分析异常: {e}")
        
        # 后台线程执行，不阻塞主调度循环
        t = threading.Thread(target=_run_ai_analysis, daemon=True)
        t.start()
        logger.info("[调度器] AI 分析已在后台启动")
