"""Stock Dashboard - 数据模型与数据库层
SQLite 本地存储，无外部依赖
"""

import json
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Optional

from src.utils import now_cn, safe_col_type, safe_identifier

# 非 6 位数字代码不推导 instrument_id/market（"不臆造"是既定语义，见
# tests/models/test_kline_daily.py:104）。但"静默"会让上游漏规范化这件事
# 永远看不见（审计 P1-1），所以按代码去重提示一次。沿用本文件既有的
# print("[DB] ...") 约定——models 层目前没有任何模块引 logging。
_warned_bad_codes: set[str] = set()
_WARN_BAD_CODE_CAP = 200          # 只去重到此数，防极端场景吃内存


def _warn_unsupported_code(code) -> None:
    key = str(code)
    if key in _warned_bad_codes:
        return
    if len(_warned_bad_codes) < _WARN_BAD_CODE_CAP:
        _warned_bad_codes.add(key)
    print(f"[DB] kline code {code!r} 非 6 位数字，instrument_id/market 保持 NULL"
          f"（有意扩展市场则可忽略；否则是上游写路径漏了规范化）")


def get_db_path() -> str:
    """获取数据库文件路径。

    环境变量 ``STOCK_DASHBOARD_DB`` 可覆盖（2026-11-12）：研究线/测试要跑在
    **合成库**上时，不必等真实采集，也不许碰生产库。例：
        STOCK_DASHBOARD_DB=data/db/stock_dashboard_synthetic.db python -m src.research.experiment run E-H001
    """
    env = os.environ.get("STOCK_DASHBOARD_DB")
    if env:
        p = Path(env)
        p.parent.mkdir(parents=True, exist_ok=True)
        return str(p)
    db_dir = Path(__file__).parent.parent.parent / "data" / "db"
    db_dir.mkdir(parents=True, exist_ok=True)
    return str(db_dir / "stock_dashboard.db")


def get_connection() -> sqlite3.Connection:
    """获取数据库连接（裸连接，调用方需自行 close）。

    推荐改用 ``db_conn()`` 上下文管理器以避免连接泄漏。

    2026-10-26：**不要在每个连接上执行 `PRAGMA journal_mode`**——该语句需要
    写锁，且不受 busy_timeout 保护；回填与业务并发时会直接 `database is locked`
    （实测全市场回填在 145 只处被此打断）。WAL 只在 `init_database()` 初始化
    时设置一次；连接只设 busy_timeout / foreign_keys。
    """
    conn = sqlite3.connect(get_db_path(), timeout=5.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=5000")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


@contextmanager
def db_conn():
    """数据库连接上下文管理器：自动 commit / rollback / close。

    使用示例::

        with db_conn() as conn:
            conn.execute("INSERT ...", (...))
    """
    conn = get_connection()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


SCHEMA_SQL = """
-- 大盘指数数据
CREATE TABLE IF NOT EXISTS market_index (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    index_code TEXT NOT NULL,        -- 指数代码：上证综指 000001, 深证成指 399001, 创业板指 399006
    index_name TEXT NOT NULL,        -- 指数名称
    current_value REAL,
    change_percent REAL,            -- 涨跌幅 %
    change_amount REAL,             -- 涨跌额
    volume REAL,                    -- 成交量
    amount REAL,                    -- 成交额
    pe REAL,                        -- 市盈率
    pb REAL,                        -- 市净率
    timestamp TEXT NOT NULL,         -- ISO 时间戳
    date TEXT NOT NULL               -- 日期 YYYY-MM-DD
);

-- 股票基础数据缓存（全市场快照）
CREATE TABLE IF NOT EXISTS stock_snapshot (
    code TEXT PRIMARY KEY,            -- 股票代码 600519
    name TEXT NOT NULL,               -- 股票名称
    market TEXT NOT NULL DEFAULT 'A', -- 市场 A/HK/US
    sector TEXT,                      -- 行业板块（S8/SW 原口径）
    sector_csrc TEXT,                 -- CNInfo/CSRC 大类（仅作缺失兜底，不覆盖 sector）
    sector_source TEXT,               -- sina / sw / cninfo_csrc
    sector_level TEXT,                -- sina板块 / sw一级 / csrc大类
    pe REAL,                          -- 市盈率 TTM
    pb REAL,                          -- 市净率
    ps REAL,                          -- 市销率
    market_cap REAL,                  -- 总市值（亿）
    circulating_cap REAL,             -- 流通市值（亿）
    roe REAL,                         -- ROE %
    revenue REAL,                     -- 营收（亿）
    revenue_growth REAL,              -- 营收增长率 %
    profit REAL,                      -- 净利润（亿）
    profit_growth REAL,               -- 净利润增长率 %
    debt_ratio REAL,                  -- 资产负债率 %
    dividend_yield REAL,              -- 股息率 %（年报现金分红/现价）
    payout_ratio REAL,                -- 分红率 %（年报现金分红/EPS）
    dividend_year TEXT,               -- 股息对应的年报年份（如 2025）
    current_price REAL,               -- 现价
    high_52w REAL,                    -- 52周最高
    low_52w REAL,                     -- 52周最低
    is_st INTEGER DEFAULT 0,          -- 是否ST
    list_date TEXT,                   -- 上市日期
    snapshot_date TEXT NOT NULL        -- 快照日期
);

-- 预期无 K 线（停牌/退市整理）：allowlist 是数据，不是 if；有来源、有到期日。
CREATE TABLE IF NOT EXISTS expected_no_kline (
    code TEXT PRIMARY KEY,
    reason TEXT NOT NULL,
    source TEXT,
    checked_at TEXT NOT NULL,
    until TEXT,
    created_at TEXT NOT NULL
);

-- 已知数据缺口（不可重建/源能力缺口）：报告与 UI 用同一份，不靠口头说明。
CREATE TABLE IF NOT EXISTS known_data_gaps (
    gap_key TEXT PRIMARY KEY,
    scope TEXT NOT NULL,
    reason TEXT NOT NULL,
    source TEXT,
    start_date TEXT,
    end_date TEXT,
    status TEXT NOT NULL DEFAULT 'known',
    created_at TEXT NOT NULL
);

-- 筛选结果（每次运行保存）
CREATE TABLE IF NOT EXISTS screening_result (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,             -- 运行批次 ID (YYYYMMDD_HHMMSS)
    run_date TEXT NOT NULL,           -- 运行日期
    code TEXT NOT NULL,
    name TEXT NOT NULL,
    score REAL,                       -- 综合评分 0-100
    pe REAL,
    pb REAL,
    roe REAL,
    gross_margin REAL,                -- 毛利率 %
    net_margin REAL,                  -- 净利率 %
    ocf_per_share REAL,               -- 每股经营现金流
    revenue_growth REAL,
    profit_growth REAL,
    debt_ratio REAL,
    market_cap REAL,
    dividend_yield REAL,              -- 股息率 %（2026-10-21）
    payout_ratio REAL,                -- 分红率 %
    dividend_year TEXT,               -- 年报年份
    reason TEXT,                      -- 符合哪些条件
    ai_analysis TEXT,                 -- AI 选股分析 JSON
    ai_investment_strategy TEXT,      -- AI 投资策略
    ai_trade_strategy TEXT,           -- AI 买卖策略
    status TEXT DEFAULT 'active',     -- active / eliminated（后续排除）
    eliminated_date TEXT,             -- 排除日期
    eliminated_reason TEXT,           -- 排除原因
    score_detail TEXT,                -- 评分拆解 JSON（五维子分+一致性加分，透明化）
    strategy_tags TEXT,               -- 命中策略 JSON 数组（如 ["growth","dividend"]，多策略模式）
    ai_failed INTEGER DEFAULT 0,      -- 本轮 AI 分析是否失败（1=失败，0=成功/未触发）
    ai_failure_reason TEXT,           -- AI 分析失败原因（模型耗尽/解析失败/超时等）
    -- 2026-12-07 筛选漏斗台账：7 门通过者全量落库，TopN 才进 AI
    rank INTEGER,                     -- 本轮按 score 的排名（1=最高）
    selected_for_ai INTEGER DEFAULT 1,-- 1=进入 AI 分析池；0=通过 7 门但被 TopN 截断
    excluded_stage TEXT,              -- 空=选中；top_n=被 TopN 截断
    excluded_reason TEXT              -- 未选中的可读原因
);

-- AI 分析日志
CREATE TABLE IF NOT EXISTS ai_analysis_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    code TEXT NOT NULL,
    model TEXT NOT NULL,
    prompt_tokens INTEGER DEFAULT 0,
    completion_tokens INTEGER DEFAULT 0,
    cost REAL DEFAULT 0,
    created_at TEXT NOT NULL
);

-- AI 分析尝试台账（2026-12-12）：成功/失败都留痕，含钉选/观察池/候补。
CREATE TABLE IF NOT EXISTS ai_analysis_attempt (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    code TEXT NOT NULL,
    model TEXT,
    status TEXT NOT NULL,             -- ok / failed
    reason TEXT,
    elapsed_ms INTEGER DEFAULT 0,
    source TEXT DEFAULT 'topn',       -- topn / watchlist / reserve
    prompt_tokens INTEGER DEFAULT 0,
    completion_tokens INTEGER DEFAULT 0,
    created_at TEXT NOT NULL
);

-- 每日运行日志
CREATE TABLE IF NOT EXISTS run_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL UNIQUE,
    start_time TEXT NOT NULL,
    end_time TEXT,
    status TEXT DEFAULT 'running',    -- running / completed / failed
    total_stocks INTEGER DEFAULT 0,
    screened_count INTEGER DEFAULT 0,
    analyzed_count INTEGER DEFAULT 0,
    error_message TEXT
);

-- 关键索引
CREATE INDEX IF NOT EXISTS idx_screening_run_date ON screening_result(run_date);
CREATE INDEX IF NOT EXISTS idx_screening_code ON screening_result(code);
CREATE INDEX IF NOT EXISTS idx_ai_attempt_run ON ai_analysis_attempt(run_id);
CREATE INDEX IF NOT EXISTS idx_ai_attempt_code ON ai_analysis_attempt(code);
CREATE INDEX IF NOT EXISTS idx_market_index_date ON market_index(date);
CREATE INDEX IF NOT EXISTS idx_stock_snapshot_sector ON stock_snapshot(sector);

-- 股票AI分析历史（逐日累积，可追溯）
CREATE TABLE IF NOT EXISTS stock_analysis_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    stock_code TEXT NOT NULL,
    run_id TEXT NOT NULL,
    analysis_date TEXT NOT NULL,
    score REAL,
    ai_analysis TEXT,
    ai_trade_strategy TEXT,
    model TEXT,                     -- 本次分析所用 AI 模型（2026-08-23 起落库，透明化模型归属）
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_analysis_history_code_date ON stock_analysis_history(stock_code, analysis_date);
CREATE INDEX IF NOT EXISTS idx_analysis_history_run ON stock_analysis_history(run_id);

-- 财务历史数据（按季度/年度累积）
CREATE TABLE IF NOT EXISTS financial_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    stock_code TEXT NOT NULL,          -- 股票代码 600519
    report_date TEXT NOT NULL,         -- 财报日期 YYYY-MM-DD
    report_type TEXT DEFAULT 'Q',      -- A=年报(12-31), Q=季报
    roe REAL,                          -- ROE %
    gross_margin REAL,                 -- 毛利率 %
    net_margin REAL,                   -- 销售净利率 % (XSJLL)
    ocf_per_share REAL,                -- 每股经营现金流
    debt_ratio REAL,                   -- 资产负债率 %
    revenue_growth REAL,               -- 营收同比增长 %
    profit_growth REAL,                -- 净利润同比增长 %
    net_profit REAL,                   -- 归母净利润（元）
    interest_coverage REAL,            -- 利息覆盖倍数 (INTSTCOVRATE)
    fcf REAL,                          -- 自由现金流（元, FCFF，年报口径）
    total_shares REAL,                 -- 总股本
    roic REAL,                         -- 投入资本回报率 %
    eps REAL,                          -- 基本每股收益
    data_source TEXT DEFAULT 'eastmoney',
    created_at TEXT NOT NULL,
    UNIQUE(stock_code, report_date)
);
CREATE INDEX IF NOT EXISTS idx_financial_history_code ON financial_history(stock_code);
CREATE INDEX IF NOT EXISTS idx_financial_history_date ON financial_history(report_date);

-- 财务汇总快照（从 financial_history 计算的衍生指标）
CREATE TABLE IF NOT EXISTS financial_summary (
    stock_code TEXT PRIMARY KEY,
    roe_5y_avg REAL,                   -- 5年平均ROE
    roe_5y_count INTEGER,              -- 参与计算的年数
    gross_margin_5y_avg REAL,          -- 5年平均毛利率
    net_margin_5y_avg REAL,            -- 5年平均净利率
    ocf_5y_trend INTEGER,              -- OCF/股5年趋势: 1=增长, 0=波动, -1=下降
    ocf_latest REAL,                   -- 最新OCF/股
    ocf_positive_years INTEGER,        -- OCF为正的年数
    debt_ratio_latest REAL,            -- 最新负债率
    net_profit_5y_sum REAL,            -- 5年累积归母净利
    intcov_5y_avg REAL,                -- 5年平均利息覆盖倍数
    fcf_5y_sum REAL,                   -- 5年累积自由现金流
    share_dilution_5y REAL,            -- 5年股本稀释率 %
    roic_5y_avg REAL,                  -- 5年平均ROIC
    -- 10年拓展字段（2026-07-08 新增，用于长期一致性评估）
    roe_10y_avg REAL,                  -- 10年平均ROE
    net_margin_10y_avg REAL,           -- 10年平均净利率
    intcov_10y_avg REAL,               -- 10年平均利息覆盖
    fcf_10y_sum REAL,                  -- 10年累积自由现金流
    share_dilution_10y REAL,           -- 10年股本稀释率 %
    fcf_positive_years_10 INTEGER,     -- 10年中FCF为正的年数
    roe_volatility REAL,               -- 10年ROE标准差（越小越稳定）
    roe_improvement REAL,              -- 5年均ROE - 10年均ROE（正=改善）
    roic_10y_avg REAL,                 -- 10年平均ROIC
    data_years TEXT,                    -- 数据覆盖区间如 "2020-2026"
    updated_at TEXT NOT NULL
);

-- 流水线进度跟踪
CREATE TABLE IF NOT EXISTS pipeline_progress (
    run_id TEXT PRIMARY KEY,
    stage TEXT NOT NULL DEFAULT 'idle',
    stage_label TEXT DEFAULT '',
    total_stocks INTEGER DEFAULT 0,
    processed_stocks INTEGER DEFAULT 0,
    ai_total INTEGER DEFAULT 0,
    ai_done INTEGER DEFAULT 0,
    ai_failed INTEGER DEFAULT 0,
    started_at TEXT,
    updated_at TEXT
);

-- AI 观察池（当前 5 只状态）
CREATE TABLE IF NOT EXISTS ai_watchlist (
    code            TEXT PRIMARY KEY,
    name            TEXT NOT NULL,
    added_at        TEXT NOT NULL,
    added_reason    TEXT,
    ai_confidence   TEXT,
    last_reviewed   TEXT,
    review_count    INTEGER DEFAULT 1,
    status          TEXT DEFAULT 'core',  -- core/watch/dropped（B6a 状态机）
    status_reason   TEXT,                 -- 状态变更原因（调出/观察理由）
    watch_until     TEXT                  -- 观察期限 YYYY-MM-DD（watch 态用）
);

-- AI 观察池历史调整记录
CREATE TABLE IF NOT EXISTS ai_watchlist_history (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    code            TEXT NOT NULL,
    name            TEXT,
    action          TEXT NOT NULL,
    action_date    TEXT NOT NULL,
    reason          TEXT,
    review_run_id   TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_watchlist_history_code ON ai_watchlist_history(code);
CREATE INDEX IF NOT EXISTS idx_watchlist_history_date ON ai_watchlist_history(action_date);

-- AI 投资笔记
CREATE TABLE IF NOT EXISTS ai_journal (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    journal_date    TEXT NOT NULL UNIQUE,
    run_id          TEXT NOT NULL,
    title           TEXT NOT NULL,
    content_md      TEXT NOT NULL,
    market_snapshot TEXT,
    actions_summary TEXT,
    created_at      TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_journal_date ON ai_journal(journal_date);

-- 钉选股票投资笔记（AI 或用户提交）
CREATE TABLE IF NOT EXISTS watchlist_notes (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    code            TEXT NOT NULL,
    note            TEXT NOT NULL,
    note_type       TEXT NOT NULL DEFAULT 'weekly',  -- weekly/analysis/user
    model           TEXT,                             -- 撰写方模型（外部 AI 必填溯源，旧行 NULL）
    created_at      TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_watchlist_notes_code ON watchlist_notes(code);

-- 论文表 M-x（2026-09-22 内化）：论点+可验证假设+红线+卖出条件，复盘时更新假设状态
CREATE TABLE IF NOT EXISTS watchlist_thesis (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    code            TEXT NOT NULL,
    core_thesis     TEXT NOT NULL,        -- 论点一句话（200字内）
    assumptions     TEXT NOT NULL DEFAULT '[]',   -- JSON [{content, verify_method, verify_freq, status: 成立/证伪/未验证}]
    red_lines       TEXT NOT NULL DEFAULT '[]',   -- JSON [{condition, action, triggered: 0/1}]
    sell_conditions TEXT NOT NULL DEFAULT '[]',   -- JSON 买入前写下的卖出条件
    source          TEXT NOT NULL DEFAULT 'ai_analysis',
    created_at      TEXT NOT NULL,
    updated_at      TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_watchlist_thesis_code ON watchlist_thesis(code);

-- 新闻舆情（2026-10-19 新增）：滚动条 + AI 每日摘要的事实底座。
-- code 为空串 = 市场级新闻；同一 URL 只存一条（UNIQUE 去重，重复拉取不膨胀）。
CREATE TABLE IF NOT EXISTS news_item (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    code            TEXT NOT NULL DEFAULT '',   -- 关联股票代码，'' = 市场级
    name            TEXT,
    title           TEXT NOT NULL,
    summary         TEXT,
    url             TEXT,
    source          TEXT,
    published_at    TEXT,                       -- 源站发布时间（可能为空）
    fetched_at      TEXT NOT NULL,
    sentiment       TEXT,                       -- AI 判定：利好/中性/利空（未摘要为 NULL）
    ai_brief        TEXT,                       -- AI 一句话解读
    summarized_at   TEXT                        -- 摘要时间，未摘要为 NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_news_unique ON news_item(COALESCE(url,''), title);
CREATE INDEX IF NOT EXISTS idx_news_published ON news_item(published_at DESC);
CREATE INDEX IF NOT EXISTS idx_news_code ON news_item(code, published_at DESC);

-- 新闻抓取尝试日志（2026-10-19）：冷却判定按"尝试"而非"有无内容"，
-- 否则抓不到内容的票每轮都会重打数据源。
CREATE TABLE IF NOT EXISTS news_fetch_log (
    code        TEXT PRIMARY KEY,
    fetched_at  TEXT NOT NULL,
    ok_count    INTEGER DEFAULT 0
);

-- AI 舆情日报（每日一条，正文 Markdown；与 ai_journal 分开，避免污染复盘对比）
CREATE TABLE IF NOT EXISTS news_digest (
    digest_date     TEXT PRIMARY KEY,
    scope           TEXT,                       -- 覆盖范围描述
    overall         TEXT,                       -- 市场情绪结论一句话
    content_md      TEXT NOT NULL,
    model           TEXT,
    item_count      INTEGER DEFAULT 0,
    usage_json      TEXT,                       -- {prompt_tokens, completion_tokens}
    created_at      TEXT NOT NULL
);

-- 重大事件（F1.5，2026-11-28）：规则先行，只提醒不交易。
-- event_key 含 30 分钟时间桶，同一实体+类型半小时内只留一条。
CREATE TABLE IF NOT EXISTS news_event (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    event_key   TEXT NOT NULL UNIQUE,
    event_time  TEXT NOT NULL,
    trade_date  TEXT NOT NULL,
    level       TEXT NOT NULL,                  -- P0/P1/P2
    event_type  TEXT,
    code        TEXT DEFAULT '',
    name        TEXT,
    title       TEXT NOT NULL,
    fact        TEXT,
    inference   TEXT,
    source      TEXT,
    url         TEXT,
    news_id     INTEGER,
    official    INTEGER DEFAULT 0,
    created_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_news_event_date ON news_event(trade_date, level, id DESC);

-- 收盘检阅运行记录（F3，2026-11-28）：只记录，不是发布闸。
CREATE TABLE IF NOT EXISTS news_review_run (
    review_date     TEXT PRIMARY KEY,
    status          TEXT NOT NULL,              -- ok/degraded/skipped/error
    item_count      INTEGER DEFAULT 0,
    holdings_hit    INTEGER DEFAULT 0,
    redline_hits    INTEGER DEFAULT 0,
    event_count     INTEGER DEFAULT 0,
    source_failures INTEGER DEFAULT 0,
    duration_ms     INTEGER DEFAULT 0,
    model           TEXT,
    error           TEXT,
    created_at      TEXT NOT NULL,
    updated_at      TEXT NOT NULL
);

-- 周度收盘检阅汇总（F2，2026-11-28）：聚合本周日笔记，不覆盖周六观察池复盘。
CREATE TABLE IF NOT EXISTS news_weekly (
    week_end        TEXT PRIMARY KEY,
    week_start      TEXT NOT NULL,
    title           TEXT NOT NULL,
    content_md      TEXT NOT NULL,
    sources_json    TEXT,
    actions_json    TEXT,
    status          TEXT NOT NULL DEFAULT 'published',
    model           TEXT,
    created_at      TEXT NOT NULL,
    updated_at      TEXT NOT NULL
);

-- 基准指数日线（2026-10-21）：信号前向收益对比用；只存收盘价，价格指数不含分红。
CREATE TABLE IF NOT EXISTS benchmark_daily (
    code            TEXT NOT NULL,
    trade_date      TEXT NOT NULL,
    close           REAL NOT NULL,
    PRIMARY KEY (code, trade_date)
);
CREATE INDEX IF NOT EXISTS idx_benchmark_daily_code_date
    ON benchmark_daily(code, trade_date);

-- 年度分红（2026-10-21）：东财 stock_fhps_em 落库，股息率/分红率由本表 + 行情现价计算。
CREATE TABLE IF NOT EXISTS dividend_annual (
    stock_code      TEXT NOT NULL,
    report_date     TEXT NOT NULL,          -- 年报期末 YYYY-MM-DD
    cash_per_share  REAL,                   -- 每股现金分红（元）
    eps             REAL,                   -- 年报每股收益（元）
    reported_yield  REAL,                   -- 东财披露股息率（%），仅对账参考
    source          TEXT DEFAULT 'eastmoney',
    updated_at      TEXT NOT NULL,
    PRIMARY KEY (stock_code, report_date)
);
CREATE INDEX IF NOT EXISTS idx_dividend_report_date
    ON dividend_annual(report_date);

-- 分析信号前向收益（2026-10-21）：每条分析 × 每个基准一行；未到期/缺行情一律 NULL。
CREATE TABLE IF NOT EXISTS analysis_outcome (
    analysis_id     INTEGER NOT NULL,
    benchmark_code  TEXT NOT NULL,
    stock_code      TEXT NOT NULL,
    stock_name      TEXT,
    analysis_date   TEXT NOT NULL,
    signal          TEXT,                   -- BUY / HOLD / AVOID
    confidence      TEXT,                   -- 高 / 中 / 低
    verdict         TEXT,                   -- 通过 / 不通过 / 灰色地带
    entry_date      TEXT,                   -- T+1 交易日（分析日之后第一个交易日）
    entry_price     REAL,                   -- 前复权收盘价
    mos_at_entry    REAL,                   -- 买入时安全边际 %（2026-10-23 P0-9，模型可复现）
    ret_20          REAL,                   -- 个股收益 %（前复权，含分红）
    ret_60          REAL,
    ret_120         REAL,
    bench_20        REAL,                   -- 基准收益 %（价格指数，不含分红）
    bench_60        REAL,
    bench_120       REAL,
    excess_20       REAL,                   -- 个股 - 基准（百分点）
    excess_60       REAL,
    excess_120      REAL,
    updated_at      TEXT NOT NULL,
    PRIMARY KEY (analysis_id, benchmark_code)
);
CREATE INDEX IF NOT EXISTS idx_analysis_outcome_date
    ON analysis_outcome(analysis_date);
CREATE INDEX IF NOT EXISTS idx_analysis_outcome_signal
    ON analysis_outcome(signal, confidence);

-- 注：M4a 纸盘五表（paper_account/orders/trades/positions/nav）已随 2026-09-20
-- 路线调整删除（git 历史可查）。存量库残留表不自动删（只读历史），新库不再建。
"""


def init_database():
    """初始化数据库，创建表结构"""
    # WAL 只需在这里设置一次（每个连接查/设 journal_mode 会抢写锁，见 get_connection）
    try:
        _c = sqlite3.connect(get_db_path(), timeout=10.0)
        try:
            _c.execute("PRAGMA busy_timeout=10000")
            _c.execute("PRAGMA journal_mode=WAL")
        finally:
            _c.close()
    except sqlite3.OperationalError as e:
        print(f"[DB] WAL 设置跳过（可能已有写锁）: {e}")
    with db_conn() as conn:
        conn.executescript(SCHEMA_SQL)
        # Research OS 表（2026-10-26，R0-2）：独立 schema，幂等创建
        from src.research.schema import RESEARCH_SCHEMA_SQL
        conn.executescript(RESEARCH_SCHEMA_SQL)
        conn.execute(
            "INSERT OR IGNORE INTO market "
            "(market_id, name, currency, timezone, calendar_id, status, created_at) "
            "VALUES ('CN', 'A股', 'CNY', 'Asia/Shanghai', 'CN', 'active', ?)",
            (now_cn().isoformat(),))
        # 2026-07-18 新增：watchlist 钉选表（用户主动钉选的股票，不受 Top20 限制）
        conn.execute('''
            CREATE TABLE IF NOT EXISTS watchlist (
                code TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                added_at TEXT NOT NULL,
                note TEXT,
                latest_price REAL,
                last_signal TEXT,
                last_updated TEXT
            )
        ''')
        # 向后兼容：为旧表增加新字段（如果不存在）
        _add_column_if_not_exists(conn, 'screening_result', 'gross_margin', 'REAL')
        _add_column_if_not_exists(conn, 'screening_result', 'ocf_per_share', 'REAL')
        _add_column_if_not_exists(conn, 'screening_result', 'net_margin', 'REAL')
        _add_column_if_not_exists(conn, 'screening_result', 'score_detail', 'TEXT')
        _add_column_if_not_exists(conn, 'screening_result', 'strategy_tags', 'TEXT')
        _add_column_if_not_exists(conn, 'screening_result', 'ai_failed', 'INTEGER')
        _add_column_if_not_exists(conn, 'screening_result', 'ai_failure_reason', 'TEXT')
        # 2026-10-21：真实股息数据（红利策略 fail-closed 的数据底座）
        _add_column_if_not_exists(conn, 'screening_result', 'dividend_yield', 'REAL')
        _add_column_if_not_exists(conn, 'screening_result', 'payout_ratio', 'REAL')
        _add_column_if_not_exists(conn, 'screening_result', 'dividend_year', 'TEXT')
        _add_column_if_not_exists(conn, 'stock_snapshot', 'payout_ratio', 'REAL')
        _add_column_if_not_exists(conn, 'stock_snapshot', 'dividend_year', 'TEXT')
        _add_column_if_not_exists(conn, 'stock_snapshot', 'dividend_years', 'INTEGER')  # 2026-10-23 连续分红年数
        _add_column_if_not_exists(conn, 'stock_snapshot', 'pe_ttm', 'REAL')  # 2026-10-29 N8① 腾讯 parts[52]
        # 2026-12-06 S3：行业缺失兜底（CNInfo/CSRC），不覆盖原 sector
        _add_column_if_not_exists(conn, 'stock_snapshot', 'sector_csrc', 'TEXT')
        _add_column_if_not_exists(conn, 'stock_snapshot', 'sector_source', 'TEXT')
        _add_column_if_not_exists(conn, 'stock_snapshot', 'sector_level', 'TEXT')
        # 2026-12-06 S4：负 ROE/近 5 年缺失的可解释原因
        _add_column_if_not_exists(conn, 'financial_summary', 'roe_unavailable_reason', 'TEXT')
        _add_column_if_not_exists(conn, 'analysis_outcome', 'mos_at_entry', 'REAL')  # 2026-10-23 P0-9 买入安全边际
        _add_column_if_not_exists(conn, 'stock_analysis_history', 'model', 'TEXT')
        _add_column_if_not_exists(conn, 'ai_watchlist', 'status', 'TEXT')
        _add_column_if_not_exists(conn, 'ai_watchlist', 'status_reason', 'TEXT')
        _add_column_if_not_exists(conn, 'ai_watchlist', 'watch_until', 'TEXT')
        _add_column_if_not_exists(conn, 'ai_watchlist', 'monitor_condition', 'TEXT')
        _add_column_if_not_exists(conn, 'watchlist_notes', 'model', 'TEXT')
        _add_column_if_not_exists(conn, 'financial_history', 'interest_coverage', 'REAL')
        _add_column_if_not_exists(conn, 'financial_history', 'cash', 'REAL')  # 2026-10-23 P0-3 货币资金
        _add_column_if_not_exists(conn, 'financial_history', 'interest_bearing_debt', 'REAL')  # 有息负债
        _add_column_if_not_exists(conn, 'financial_history', 'goodwill', 'REAL')  # 商誉
        _add_column_if_not_exists(conn, 'financial_history', 'total_assets', 'REAL')
        _add_column_if_not_exists(conn, 'financial_history', 'total_equity', 'REAL')
        _add_column_if_not_exists(conn, 'financial_history', 'capex', 'REAL')  # 2026-10-23 P0-4 购建固定资产等支付现金
        _add_column_if_not_exists(conn, 'financial_history', 'net_operate_cashflow', 'REAL')  # 经营现金流净额
        _add_column_if_not_exists(conn, 'financial_history', 'notice_date', 'TEXT')  # 2026-10-23 P0-10 披露日期
        _add_column_if_not_exists(conn, 'financial_history', 'fcf', 'REAL')
        _add_column_if_not_exists(conn, 'financial_history', 'total_shares', 'REAL')
        _add_column_if_not_exists(conn, 'financial_history', 'roic', 'REAL')
        # 2026-07-08 新增10年拓展字段
        for col in ['roe_10y_avg', 'net_margin_10y_avg', 'intcov_10y_avg',
                     'fcf_10y_sum', 'share_dilution_10y', 'fcf_positive_years_10',
                     'roe_volatility', 'roe_improvement', 'roic_10y_avg']:
            _add_column_if_not_exists(conn, 'financial_summary', col, 'REAL')
        _add_column_if_not_exists(conn, 'financial_summary', 'fcf_positive_years_10', 'INTEGER')
        _add_column_if_not_exists(conn, 'financial_history', 'eps', 'REAL')
        _add_column_if_not_exists(conn, 'financial_summary', 'intcov_5y_avg', 'REAL')
        _add_column_if_not_exists(conn, 'financial_summary', 'fcf_5y_sum', 'REAL')
        _add_column_if_not_exists(conn, 'financial_summary', 'share_dilution_5y', 'REAL')
        _add_column_if_not_exists(conn, 'financial_summary', 'roic_5y_avg', 'REAL')
        # 2026-10-29 N5①：OCF/NI 精确门的分子列（分母 net_profit_5y_sum 建表即有）
        _add_column_if_not_exists(conn, 'financial_summary', 'ocf_5y_sum', 'REAL')
        # 2026-07-22 新增：K线日线数据表
        conn.execute('''
            CREATE TABLE IF NOT EXISTS kline_daily (
                code TEXT NOT NULL,
                trade_date TEXT NOT NULL,
                open REAL,
                close REAL,
                high REAL,
                low REAL,
                volume REAL,
                amount REAL,
                turnover REAL,
                PRIMARY KEY (code, trade_date)
            )
        ''')
        # 2026-10-26 价格模型：raw（估值）+ adj/后复权（回测）+ close（展示用正数前复权）
        # 2026-10-27 子项目契约（Issue #4）：显式 close_qfq 列（前复权，与 close 同口径）
        _add_column_if_not_exists(conn, 'kline_daily', 'close_raw', 'REAL')
        _add_column_if_not_exists(conn, 'kline_daily', 'close_adj', 'REAL')
        _add_column_if_not_exists(conn, 'kline_daily', 'close_qfq', 'REAL')
        _add_column_if_not_exists(conn, 'kline_daily', 'shares', 'REAL')
        # 2026-11-28 F 线：新闻实体/聚类/级别；笔记扩展为"自主发布 + 来源 + 批注"。
        # 旧行保持 NULL/默认值，读侧按缺省处理，不重算历史。
        _add_column_if_not_exists(conn, 'news_item', 'entities_json', 'TEXT')
        _add_column_if_not_exists(conn, 'news_item', 'cluster_id', 'TEXT')
        _add_column_if_not_exists(conn, 'news_item', 'severity', 'TEXT')
        _add_column_if_not_exists(conn, 'news_item', 'event_type', 'TEXT')
        _add_column_if_not_exists(conn, 'news_item', 'official', 'INTEGER')
        _add_column_if_not_exists(conn, 'ai_journal', 'note_type', 'TEXT')
        _add_column_if_not_exists(conn, 'ai_journal', 'status', 'TEXT')
        _add_column_if_not_exists(conn, 'ai_journal', 'sources_json', 'TEXT')
        _add_column_if_not_exists(conn, 'ai_journal', 'annotations', 'TEXT')
        _add_column_if_not_exists(conn, 'ai_journal', 'updated_at', 'TEXT')
        conn.execute(
            'CREATE INDEX IF NOT EXISTS idx_kline_code_date '
            'ON kline_daily(code, trade_date)'
        )
        # 2026-12-13：/api/data/coverage 在 15.4M 行上 COUNT(DISTINCT code)
        # 11s、close_adj IS NULL 全表扫 20s，子项目会超时；单列索引把前者
        # 降到 ~1.3s，部分索引把后者降到 ~5ms（只有 184 行 NULL）。
        conn.execute(
            'CREATE INDEX IF NOT EXISTS idx_kline_code '
            'ON kline_daily(code)'
        )
        conn.execute(
            'CREATE INDEX IF NOT EXISTS idx_kline_null_adj '
            'ON kline_daily(code) WHERE close_adj IS NULL'
        )
        # 2026-10-27：市场状态快照按 trade_date 取近窗口（广度/波动率），
        # 无此索引会全表扫描 215 万行/次 → 快照极慢。
        conn.execute(
            'CREATE INDEX IF NOT EXISTS idx_kline_trade_date '
            'ON kline_daily(trade_date)'
        )
        # 2026-10-30 F2 覆盖层：当日全市场收盘（腾讯批查，raw 口径）。
        # market_state 的广度/波动率/流动性需要**当日全市场**样本，而 kline
        # 增量只写观察池+Top25（产线实测 21 只/日）——没有这层，日频向量的
        # pct_above_ma60 等只代表那 21 只（coverage 却仍是 1.0 的假象）。
        # close 为不复权口径；compute_vector 用该股最近 K 线条的 adj/raw 比值
        # 缩放后入列（除权日之间比值恒定）。不写 kline_daily：那里是三列契约，
        # 单列残行会污染 coverage 质量门。
        conn.execute('''
            CREATE TABLE IF NOT EXISTS daily_close (
                code TEXT NOT NULL,
                trade_date TEXT NOT NULL,
                close REAL,
                amount REAL,
                volume REAL,
                PRIMARY KEY (code, trade_date)
            )
        ''')
        conn.execute(
            'CREATE INDEX IF NOT EXISTS idx_daily_close_date '
            'ON daily_close(trade_date)'
        )
        # 回填进度表（2026-10-24）：全市场回填的断点续跑标记。
        # 动机：老股票有 20 年年报、上游只回 10 年，未填的老年份会让"按 NULL 判定"
        # 的目标集永远不缩小 → 无限重复处理。进度表让每只股票只处理一次。
        conn.execute('''
            CREATE TABLE IF NOT EXISTS backfill_progress (
                task         TEXT NOT NULL,
                code         TEXT NOT NULL,
                updated_rows INTEGER DEFAULT 0,
                status       TEXT NOT NULL,      -- done / partial / no_data
                updated_at   TEXT NOT NULL,
                PRIMARY KEY (task, code)
            )
        ''')
        # 2026-10-25：记录"已覆盖到哪个报告期"。只按 (task, code) 排除会让
        # 未来新增的年报永远进不了目标集（审计实证：插入 2026 年报后目标集仍为空）；
        # 现在只有 covered_report_date >= 当前最新年报时才排除该股票。
        _add_column_if_not_exists(conn, 'backfill_progress', 'covered_report_date', 'TEXT')
        conn.execute('''
            UPDATE backfill_progress SET covered_report_date = (
                SELECT MAX(f.report_date) FROM financial_history f
                WHERE f.stock_code = backfill_progress.code
            ) WHERE covered_report_date IS NULL
        ''')
        # 多市场维度：kline 表已创建后补列 + 索引（不改旧主键）
        _add_column_if_not_exists(conn, 'kline_daily', 'market', 'TEXT')
        _add_column_if_not_exists(conn, 'kline_daily', 'instrument_id', 'TEXT')
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_kline_instrument_date "
            "ON kline_daily(instrument_id, trade_date)")
        # 批17-b（R2-5 结论与冻结）：实验的判定与限定语要能落在冻结的实验行上。
        # 产线 2 个实验 16 条 result 的 verdict 全为空串，结论只存在于当时的 CLI 输出，
        # 事后审计只能靠 Issue 里的手抄——新库由 RESEARCH_SCHEMA_SQL 直接建，
        # 已有库靠这两条 ALTER。
        _add_column_if_not_exists(conn, 'research_experiment', 'verdict', 'TEXT')
        _add_column_if_not_exists(conn, 'research_experiment', 'notes', 'TEXT')
        # 批18-b/Q1：CI 判据预注册字段（老库补列；缺省 'none' 在 INSERT 侧给）
        _add_column_if_not_exists(conn, 'research_hypothesis', 'ci_rule', 'TEXT')
        # 2026-12-07 筛选漏斗台账：老库补列；selected_for_ai 默认 1 保证历史 20 行
        # 仍被 AI/首页当作“已选中”（非选中行由新 run 显式写 0）。
        _add_column_if_not_exists(conn, 'screening_result', 'rank', 'INTEGER')
        _add_column_if_not_exists(conn, 'screening_result', 'selected_for_ai',
                                  'INTEGER DEFAULT 1')
        _add_column_if_not_exists(conn, 'screening_result', 'excluded_stage', 'TEXT')
        _add_column_if_not_exists(conn, 'screening_result', 'excluded_reason', 'TEXT')
        # 注：2026-09-15 的 M4a 纸盘列守卫已随路线调整删除（表不再建，守卫会 crash 新库）。
    print(f"[DB] 数据库初始化完成: {get_db_path()}")


def _add_column_if_not_exists(conn, table: str, column: str, col_type: str):
    """安全添加列：检查是否存在，不存在则 ALTER TABLE ADD。

    三个插值位（表名/列名/类型）全部先过白名单（审计 P1-2）。本函数只在
    `init_database()` 里被代码内常量调用，今天不构成漏洞；但它是 f-string 拼
    SQL 的样板位——一旦有人把外部来源传进来，必须当场炸，而不是静默拼出
    一条 `; DROP TABLE`。
    """
    safe_identifier(table, "表名")
    safe_identifier(column, "列名")
    col_type = safe_col_type(col_type)
    cursor = conn.execute(f"PRAGMA table_info({table})")
    existing = {row[1] for row in cursor.fetchall()}
    if column not in existing:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {col_type}")
        print(f"[DB] 表 {table} 新增列: {column} {col_type}")


# -------- 数据访问对象 --------

class MarketIndexDAO:
    def save(self, records: list[dict]):
        with db_conn() as conn:
            for r in records:
                conn.execute("""
                    INSERT INTO market_index (index_code, index_name, current_value,
                        change_percent, change_amount, volume, amount, pe, pb, timestamp, date)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (r['index_code'], r['index_name'], r.get('current_value'),
                      r.get('change_percent'), r.get('change_amount'),
                      r.get('volume'), r.get('amount'), r.get('pe'),
                      r.get('pb'), r['timestamp'], r['date']))

    def get_latest(self, index_code: str = None) -> list[dict]:
        with db_conn() as conn:
            if index_code:
                rows = conn.execute("""
                    SELECT * FROM market_index WHERE index_code = ?
                    ORDER BY timestamp DESC LIMIT 1
                """, (index_code,)).fetchall()
            else:
                rows = conn.execute("""
                    SELECT m.* FROM market_index m
                    INNER JOIN (
                        SELECT index_code, MAX(timestamp) as max_ts
                        FROM market_index
                        WHERE index_code LIKE 'sh%' OR index_code LIKE 'sz%'
                        GROUP BY index_code
                    ) latest ON m.index_code = latest.index_code AND m.timestamp = latest.max_ts
                    WHERE m.index_code LIKE 'sh%' OR m.index_code LIKE 'sz%'
                """).fetchall()
        return [dict(r) for r in rows]


    def cleanup_old(self, keep_days: int = 30) -> int:
        """清理 keep_days 天前的大盘数据，但保留每日每指数最后一条（用于历史回溯）。

        返回删除的行数。30 分钟轮询下，每指数每日约 16 条，保留 30 天 ≈ 480 条/指数。
        """
        from src.utils import now_cn
        from datetime import timedelta
        cutoff = (now_cn() - timedelta(days=keep_days)).strftime("%Y-%m-%d")
        with db_conn() as conn:
            # 删除 keep_days 前的记录，但保留每个 (index_code, date) 最新一条
            # 用 NOT IN 子查询保留每日最后一条
            conn.execute("""
                DELETE FROM market_index
                WHERE date < ?
                  AND id NOT IN (
                    SELECT MAX(id) FROM market_index
                    WHERE date < ?
                    GROUP BY index_code, date
                  )
            """, (cutoff, cutoff))
            deleted = conn.total_changes
        return deleted


def _avg(vals: list) -> float | None:
    vals = [v for v in vals if v is not None]
    return sum(vals) / len(vals) if vals else None


def _median(vals: list) -> float | None:
    vals = sorted(v for v in vals if v is not None)
    if not vals:
        return None
    n = len(vals)
    mid = n // 2
    return vals[mid] if n % 2 else (vals[mid - 1] + vals[mid]) / 2


def _round(v, nd: int):
    return round(v, nd) if isinstance(v, (int, float)) else None


class StockSnapshotDAO:
    def save_batch(self, records: list[dict]):
        with db_conn() as conn:
            for r in records:
                # sector 保值：上游 dict 无板块时不清已有值
                # （INSERT OR REPLACE 整行覆盖，否则每日快照都会把回填的板块擦成 NULL）
                sector = r.get('sector')
                prev = conn.execute(
                    "SELECT sector, sector_csrc, sector_source, sector_level "
                    "FROM stock_snapshot WHERE code = ?",
                    (r['code'],)).fetchone()
                if not sector:
                    sector = prev["sector"] if prev else None
                # 兜底行业字段同样保值：每日快照不应擦掉回填的 CNInfo/CSRC。
                sector_csrc = r.get('sector_csrc') or (
                    prev["sector_csrc"] if prev else None)
                sector_source = r.get('sector_source') or (
                    prev["sector_source"] if prev else None)
                sector_level = r.get('sector_level') or (
                    prev["sector_level"] if prev else None)
                conn.execute("""
                    INSERT OR REPLACE INTO stock_snapshot
                    (code, name, market, sector, sector_csrc, sector_source,
                     sector_level, pe, pe_ttm, pb, ps, market_cap, circulating_cap,
                     roe, revenue, revenue_growth, profit, profit_growth, debt_ratio,
                     dividend_yield, payout_ratio, dividend_year, dividend_years,
                     current_price, high_52w, low_52w, is_st, list_date, snapshot_date)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """, (r['code'], r['name'], r.get('market', 'A'),
                      sector, sector_csrc, sector_source, sector_level,
                      r.get('pe'), r.get('pe_ttm'), r.get('pb'), r.get('ps'),
                      r.get('market_cap'), r.get('circulating_cap'),
                      r.get('roe'), r.get('revenue'), r.get('revenue_growth'),
                      r.get('profit'), r.get('profit_growth'), r.get('debt_ratio'),
                      r.get('dividend_yield'), r.get('payout_ratio'),
                      r.get('dividend_year'), r.get('dividend_years'),
                      r.get('current_price'),
                      r.get('high_52w'), r.get('low_52w'),
                      1 if r.get('is_st') else 0, r.get('list_date'),
                      r['snapshot_date']))

    def backfill_sectors(self, sector_map: dict) -> int:
        """S8 行业回填：按 {code: sector} 刷新表内已有行（含行业再分类修正）。

        只碰 map 内的 code，map 为 {} 时不动任何行（上游失败不清旧值）。返回更新行数。
        """
        if not sector_map:
            return 0
        items = [(sector, code) for code, sector in sector_map.items()
                 if code and sector]
        if not items:
            return 0
        with db_conn() as conn:
            conn.executemany(
                "UPDATE stock_snapshot SET sector = ? WHERE code = ?", items)
            return conn.total_changes

    def backfill_sector_csrc(self, items: list[dict]) -> int:
        """只回填兜底行业字段，不覆盖 S8/SW `sector`。

        items: [{"code","sector_csrc","source","level"}]
        """
        rows = [(i["sector_csrc"], i.get("source") or "cninfo_csrc",
                 i.get("level") or "csrc大类", i["code"])
                for i in items if i.get("code") and i.get("sector_csrc")]
        if not rows:
            return 0
        with db_conn() as conn:
            conn.executemany(
                "UPDATE stock_snapshot SET sector_csrc=?, sector_source=?, "
                "sector_level=? WHERE code=?", rows)
            return conn.total_changes

    def get_latest_snapshot_date(self) -> Optional[str]:
        with db_conn() as conn:
            row = conn.execute(
                "SELECT snapshot_date FROM stock_snapshot ORDER BY snapshot_date DESC LIMIT 1"
            ).fetchone()
        return row['snapshot_date'] if row else None

    def count(self) -> int:
        with db_conn() as conn:
            row = conn.execute("SELECT COUNT(*) as cnt FROM stock_snapshot").fetchone()
        return row['cnt']

    def codes_missing_sector(self) -> list[str]:
        """sector 为空/空白的 code（升序）——行业扩图的目标集。

        dry-run 靠它预测"这次能补多少只"，实跑后再查一次即得预测 vs 实际。
        """
        with db_conn() as conn:
            rows = conn.execute(
                "SELECT code FROM stock_snapshot "
                "WHERE sector IS NULL OR TRIM(sector) = '' ORDER BY code").fetchall()
        return [r['code'] for r in rows]

    def get_by_code(self, code: str) -> Optional[dict]:
        """按股票代码查最新快照（单条）"""
        with db_conn() as conn:
            row = conn.execute(
                "SELECT * FROM stock_snapshot WHERE code = ?", (code,)
            ).fetchone()
        return dict(row) if row else None

    @classmethod
    def get_sector_averages(cls) -> dict:
        """行业参照（P0-7）：{sector: {avg_pe, median_pe, avg_roe, median_roe,
        avg_pb, median_pb, n}}。

        pe/pb 仅取正值样本（亏损股不拉低），roe 全样本；仅 A 股且板块非空。
        只读展示，不参与评分。
        """
        with db_conn() as conn:
            rows = conn.execute(
                "SELECT sector, pe, roe, pb FROM stock_snapshot "
                "WHERE market = 'A' AND sector IS NOT NULL AND TRIM(sector) <> '' "
            ).fetchall()
        groups: dict[str, dict] = {}
        for r in rows:
            g = groups.setdefault(r["sector"], {"pe": [], "roe": [], "pb": [], "n": 0})
            g["n"] += 1
            if r["pe"] is not None and r["pe"] > 0:
                g["pe"].append(r["pe"])
            if r["roe"] is not None:
                g["roe"].append(r["roe"])
            if r["pb"] is not None and r["pb"] > 0:
                g["pb"].append(r["pb"])
        out = {}
        for sector, g in groups.items():
            out[sector] = {
                "avg_pe": _round(_avg(g["pe"]), 1), "median_pe": _round(_median(g["pe"]), 1),
                "avg_roe": _round(_avg(g["roe"]), 2), "median_roe": _round(_median(g["roe"]), 2),
                "avg_pb": _round(_avg(g["pb"]), 2), "median_pb": _round(_median(g["pb"]), 2),
                "n": g["n"],
            }
        return out

    @classmethod
    def get_sector_percentile(cls, sector: str, value, metric: str = "pe"):
        """个股在某行业内的分位（<= value 的比例，越低越便宜）。缺值返回 None。"""
        if value is None or sector is None or metric not in ("pe", "pb", "roe"):
            return None
        with db_conn() as conn:
            rows = conn.execute(
                f"SELECT {metric} AS v FROM stock_snapshot "
                f"WHERE market='A' AND sector=? AND {metric} IS NOT NULL AND {metric} > 0",
                (sector,),
            ).fetchall()
        vals = [r["v"] for r in rows]
        if not vals:
            return None
        return round(100.0 * sum(1 for v in vals if v <= value) / len(vals), 1)

    @classmethod
    def get_sector_map(cls) -> dict:
        """{code: sector}（A 股且板块非空），供列表页给卡片挂板块归属。"""
        with db_conn() as conn:
            rows = conn.execute(
                "SELECT code, sector, sector_csrc FROM stock_snapshot "
                "WHERE market = 'A' AND ("
                "(sector IS NOT NULL AND TRIM(sector) <> '') OR "
                "(sector_csrc IS NOT NULL AND TRIM(sector_csrc) <> ''))"
            ).fetchall()
        # 显示层兜底：原 sector 优先；缺失时显示 CSRC 大类并加前缀，避免误认成同一口径。
        return {r["code"]: (r["sector"] if r["sector"] and r["sector"].strip()
                            else f"CSRC:{r['sector_csrc']}") for r in rows}


class ScreeningResultDAO:
    def save_batch(self, records: list[dict]):
        with db_conn() as conn:
            for r in records:
                conn.execute("""
                    INSERT INTO screening_result
                    (run_id, run_date, code, name, score, pe, pb, roe,
                     gross_margin, net_margin, ocf_per_share,
                     revenue_growth, profit_growth, debt_ratio, market_cap,
                     dividend_yield, payout_ratio, dividend_year, reason,
                     score_detail, strategy_tags, rank, selected_for_ai,
                     excluded_stage, excluded_reason)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (r['run_id'], r['run_date'], r['code'], r['name'],
                      r.get('score'), r.get('pe'), r.get('pb'), r.get('roe'),
                      r.get('gross_margin'), r.get('net_margin'), r.get('ocf_per_share'),
                      r.get('revenue_growth'), r.get('profit_growth'),
                      r.get('debt_ratio'), r.get('market_cap'),
                      r.get('dividend_yield'), r.get('payout_ratio'),
                      r.get('dividend_year'), r.get('reason'),
                      r.get('score_detail'), r.get('strategy_tags'),
                      r.get('rank'), r.get('selected_for_ai', 1),
                      r.get('excluded_stage'), r.get('excluded_reason')))

    def update_ai_analysis(self, run_id: str, code: str, analysis: str, strategy: str, trade_strategy: str):
        with db_conn() as conn:
            conn.execute("""
                UPDATE screening_result
                SET ai_analysis = ?, ai_investment_strategy = ?, ai_trade_strategy = ?,
                    ai_failed = 0, ai_failure_reason = NULL
                WHERE run_id = ? AND code = ?
            """, (analysis, strategy, trade_strategy, run_id, code))

    def mark_ai_failure(self, run_id: str, code: str, reason: str):
        """标记本轮 AI 分析失败（落库原因，便于前端/复盘可见）。"""
        with db_conn() as conn:
            conn.execute("""
                UPDATE screening_result
                SET ai_failed = 1, ai_failure_reason = ?
                WHERE run_id = ? AND code = ?
            """, (reason or 'unknown', run_id, code))

    def get_latest_results(self, limit: int = 50,
                           selected_only: bool = True) -> list[dict]:
        sql = ("SELECT sr.* FROM screening_result sr "
               "WHERE sr.run_id = (SELECT MAX(run_id) FROM screening_result)")
        if selected_only:
            sql += " AND COALESCE(sr.selected_for_ai, 1) = 1"
        sql += " ORDER BY sr.score DESC LIMIT ?"
        with db_conn() as conn:
            rows = conn.execute(sql, (limit,)).fetchall()
        return [dict(r) for r in rows]

    def get_history(self, code: str, limit: int = 10) -> list[dict]:
        with db_conn() as conn:
            rows = conn.execute("""
                SELECT * FROM screening_result
                WHERE code = ? AND status = 'active'
                ORDER BY run_date DESC LIMIT ?
            """, (code, limit)).fetchall()
        return [dict(r) for r in rows]

    def get_latest_for_code(self, code: str) -> Optional[dict]:
        """取某只股票最新一轮 screening_result 行（含 score_detail）。"""
        with db_conn() as conn:
            row = conn.execute("""
                SELECT * FROM screening_result
                WHERE code = ?
                ORDER BY run_date DESC LIMIT 1
            """, (code,)).fetchone()
        return dict(row) if row else None

    def get_latest_run_id(self) -> Optional[str]:
        with db_conn() as conn:
            row = conn.execute(
                "SELECT MAX(run_id) as rid FROM run_log WHERE status = 'completed'"
            ).fetchone()
        return row['rid'] if row and row['rid'] else None

    def list_runs(self, limit: int = 80) -> list[dict]:
        """历史选股轮次摘要（只读，供 /selections 页）。"""
        with db_conn() as conn:
            rows = conn.execute("""
                SELECT run_id, run_date,
                       COUNT(*) AS saved,
                       SUM(COALESCE(selected_for_ai, 1)) AS selected,
                       SUM(CASE WHEN COALESCE(selected_for_ai, 1) = 0
                                THEN 1 ELSE 0 END) AS excluded,
                       MIN(score) AS min_score, MAX(score) AS max_score
                FROM screening_result
                GROUP BY run_id, run_date
                ORDER BY run_id DESC
                LIMIT ?
            """, (int(limit),)).fetchall()
        return [dict(r) for r in rows]

    def list_history_codes(self, limit: int = 200) -> list[dict]:
        """历史股票池：每只股票的首次/最近出现、观察天数、轮次、最近状态。"""
        with db_conn() as conn:
            rows = [dict(r) for r in conn.execute("""
                SELECT run_id, run_date, code, name, score, rank,
                       COALESCE(selected_for_ai, 1) AS selected_for_ai,
                       excluded_reason
                FROM screening_result
                ORDER BY run_date ASC, id ASC
            """)]
        agg: dict[str, dict] = {}
        for r in rows:
            code = r["code"]
            e = agg.setdefault(code, {
                "code": code, "first_seen": r["run_date"],
                "last_seen": r["run_date"], "runs": set(),
                "latest": r,
            })
            if r["run_date"] < e["first_seen"]:
                e["first_seen"] = r["run_date"]
            if r["run_date"] >= e["last_seen"]:
                e["last_seen"] = r["run_date"]
                e["latest"] = r
            e["runs"].add(r["run_id"])
        out = []
        for e in agg.values():
            latest = e["latest"]
            try:
                from datetime import date
                days = (date.fromisoformat(e["last_seen"][:10])
                        - date.fromisoformat(e["first_seen"][:10])).days
            except (TypeError, ValueError):
                days = None
            out.append({
                "code": e["code"], "name": latest.get("name"),
                "score": latest.get("score"), "rank": latest.get("rank"),
                "selected": latest.get("selected_for_ai") == 1,
                "excluded_reason": latest.get("excluded_reason"),
                "first_seen": e["first_seen"], "last_seen": e["last_seen"],
                "observed_days": days, "observed_runs": len(e["runs"]),
            })
        out.sort(key=lambda x: (x["last_seen"], x["code"]), reverse=True)
        return out[:int(limit)]

    def get_results_for_run(self, run_id: str,
                            selected_only: bool = True) -> list[dict]:
        sql = "SELECT * FROM screening_result WHERE run_id = ?"
        if selected_only:
            sql += " AND COALESCE(selected_for_ai, 1) = 1"
        sql += " ORDER BY score DESC"
        with db_conn() as conn:
            rows = conn.execute(sql, (run_id,)).fetchall()
        return [dict(r) for r in rows]


class AiAnalysisLogDAO:
    def log(self, run_id: str, code: str, model: str,
            prompt_tokens: int, completion_tokens: int, cost: float):
        with db_conn() as conn:
            conn.execute("""
                INSERT INTO ai_analysis_log (run_id, code, model, prompt_tokens,
                    completion_tokens, cost, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (run_id, code, model, prompt_tokens, completion_tokens,
                  cost, now_cn().isoformat()))

    def get_by_run(self, run_id: str) -> list:
        """某轮 token 用量明细（供 /api/llm/usage 展示）。"""
        with db_conn() as conn:
            rows = conn.execute(
                "SELECT code, model, prompt_tokens, completion_tokens, cost,"
                " created_at FROM ai_analysis_log WHERE run_id = ? ORDER BY id",
                (run_id,)
            ).fetchall()
        return [dict(r) for r in rows]


class AiAnalysisAttemptDAO:
    """AI 单股尝试台账：成功/失败都留痕，含钉选/观察池/候补来源。"""

    def log(self, run_id: str, code: str, status: str, *,
            model: str = None, reason: str = None, elapsed_ms: int = 0,
            source: str = 'topn', prompt_tokens: int = 0,
            completion_tokens: int = 0):
        with db_conn() as conn:
            conn.execute("""
                INSERT INTO ai_analysis_attempt
                (run_id, code, model, status, reason, elapsed_ms, source,
                 prompt_tokens, completion_tokens, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (run_id, code, model, status, (reason or '')[:300],
                  int(elapsed_ms or 0), source or 'topn',
                  int(prompt_tokens or 0), int(completion_tokens or 0),
                  now_cn().isoformat()))

    def list_by_run(self, run_id: str) -> list[dict]:
        with db_conn() as conn:
            rows = conn.execute(
                "SELECT * FROM ai_analysis_attempt WHERE run_id = ? "
                "ORDER BY id", (run_id,)).fetchall()
        return [dict(r) for r in rows]


class RunLogDAO:
    def start_run(self, run_id: str) -> str:
        with db_conn() as conn:
            conn.execute("""
                INSERT INTO run_log (run_id, start_time, status)
                VALUES (?, ?, 'running')
            """, (run_id, now_cn().isoformat()))
        return run_id

    def complete_run(self, run_id: str, total: int, screened: int, analyzed: int, error: str = None):
        status = 'failed' if error else 'completed'
        with db_conn() as conn:
            conn.execute("""
                UPDATE run_log SET end_time = ?, status = ?,
                    total_stocks = ?, screened_count = ?, analyzed_count = ?,
                    error_message = ?
                WHERE run_id = ?
            """, (now_cn().isoformat(), status, total, screened, analyzed, error, run_id))

    def update_screened_count(self, run_id: str, screened: int):
        with db_conn() as conn:
            conn.execute(
                "UPDATE run_log SET screened_count = ? WHERE run_id = ?",
                (screened, run_id)
            )

    def update_analyzed_count(self, run_id: str, analyzed: int):
        with db_conn() as conn:
            conn.execute(
                "UPDATE run_log SET analyzed_count = ? WHERE run_id = ?",
                (analyzed, run_id)
            )

    def get_latest_run(self) -> Optional[dict]:
        """最新一轮**筛选**（排除周六复盘 run：它 screened_count=5，会把首页
        "候选数"显示成 5，而候选列表来自真正的筛选轮 20 只）。"""
        with db_conn() as conn:
            row = conn.execute(
                "SELECT * FROM run_log WHERE run_id NOT LIKE '%_review' "
                "ORDER BY start_time DESC LIMIT 1"
            ).fetchone()
        return dict(row) if row else None

    def get_latest_completed_run_id(self) -> Optional[str]:
        """最新已完成的*筛选*轮（排除周六复盘 run：run_id 以 _review 结尾，
        否则周六之后所有调用方都会拿到空集合）。"""
        with db_conn() as conn:
            row = conn.execute(
                "SELECT run_id FROM run_log WHERE status='completed' "
                "AND run_id NOT LIKE '%_review' "
                "ORDER BY start_time DESC LIMIT 1"
            ).fetchone()
        return row['run_id'] if row else None


class PipelineProgressDAO:
    def init_run(self, run_id: str, stage: str = 'idle', stage_label: str = '',
                 total: int = 0, ai_total: int = 0):
        now = now_cn().isoformat()
        with db_conn() as conn:
            conn.execute("""
                INSERT OR REPLACE INTO pipeline_progress
                (run_id, stage, stage_label, total_stocks, processed_stocks, ai_total, started_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (run_id, stage, stage_label, total, total, ai_total, now, now))

    def update(self, run_id: str, stage: str = None, stage_label: str = None,
               processed: int = None, total: int = None, ai_total: int = None,
               ai_done: int = None, ai_failed: int = None):
        sets = []
        params = []
        if stage is not None:
            sets.append('stage = ?')
            params.append(stage)
        if stage_label is not None:
            sets.append('stage_label = ?')
            params.append(stage_label)
        if processed is not None:
            sets.append('processed_stocks = ?')
            params.append(processed)
        if total is not None:
            sets.append('total_stocks = ?')
            params.append(total)
        if ai_total is not None:
            sets.append('ai_total = ?')
            params.append(ai_total)
        if ai_done is not None:
            sets.append('ai_done = ?')
            params.append(ai_done)
        if ai_failed is not None:
            sets.append('ai_failed = ?')
            params.append(ai_failed)
        if not sets:
            return
        sets.append('updated_at = ?')
        params.append(now_cn().isoformat())
        params.append(run_id)
        with db_conn() as conn:
            conn.execute(
                f"UPDATE pipeline_progress SET {','.join(sets)} WHERE run_id = ?",
                params
            )

    def get_progress(self) -> Optional[dict]:
        with db_conn() as conn:
            row = conn.execute(
                'SELECT * FROM pipeline_progress ORDER BY started_at DESC LIMIT 1'
            ).fetchone()
        return dict(row) if row else None

    def get_progress_for_run(self, run_id: str) -> Optional[dict]:
        with db_conn() as conn:
            row = conn.execute(
                'SELECT * FROM pipeline_progress WHERE run_id = ?', (run_id,)
            ).fetchone()
        return dict(row) if row else None


class StockAnalysisHistoryDAO:
    def save(self, stock_code: str, run_id: str, score: float,
             ai_analysis: str, ai_trade_strategy: str, model: str = None):
        now = now_cn().isoformat()
        with db_conn() as conn:
            # 同一 (股票, 批次) 只留一条：失败标记后又成功、或重跑同一批次时
            # 不累积重复行（2026-11-16 实录：未配 Key 的失败标记与修复后的
            # 成功行并存 20 条）。跨 run_id 的历史累积不受影响。
            conn.execute(
                "DELETE FROM stock_analysis_history "
                "WHERE stock_code = ? AND run_id = ?", (stock_code, run_id))
            conn.execute("""
                INSERT INTO stock_analysis_history
                (stock_code, run_id, analysis_date, score, ai_analysis, ai_trade_strategy, model, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (stock_code, run_id, now[:10], score, ai_analysis, ai_trade_strategy, model, now))

    def get_history(self, code: str, limit: int = 10) -> list[dict]:
        with db_conn() as conn:
            rows = conn.execute("""
                SELECT * FROM stock_analysis_history
                WHERE stock_code = ?
                ORDER BY analysis_date DESC, id DESC LIMIT ?
            """, (code, limit)).fetchall()
        return [dict(r) for r in rows]

    def get_latest_for_code(self, code: str) -> Optional[dict]:
        with db_conn() as conn:
            row = conn.execute("""
                SELECT * FROM stock_analysis_history
                WHERE stock_code = ?
                ORDER BY analysis_date DESC, id DESC LIMIT 1
            """, (code,)).fetchone()
        return dict(row) if row else None

    def get_all_latest(self, days: Optional[int] = None) -> list[dict]:
        """获取所有分析过的股票的最新一条记录（按 code 去重）。

        Args:
            days: 可选，只返回最近 N 天内有分析的股票（按 analysis_date 过滤）

        Returns:
            list[dict]，每条包含 stock_code 的最新 analysis_date / score / ai_analysis / ai_trade_strategy。
            注意：不包含 screening_result 的字段（如 pe / pb / roe），需在调用处合并。
        """
        with db_conn() as conn:
            if days is not None:
                rows = conn.execute("""
                    SELECT h.* FROM stock_analysis_history h
                    INNER JOIN (
                        SELECT stock_code, MAX(id) AS max_id
                        FROM stock_analysis_history
                        WHERE analysis_date >= date('now', ?)
                        GROUP BY stock_code
                    ) latest ON h.id = latest.max_id
                    ORDER BY h.analysis_date DESC, h.stock_code
                """, (f'-{days} days',)).fetchall()
            else:
                rows = conn.execute("""
                    SELECT h.* FROM stock_analysis_history h
                    INNER JOIN (
                        SELECT stock_code, MAX(id) AS max_id
                        FROM stock_analysis_history
                        GROUP BY stock_code
                    ) latest ON h.id = latest.max_id
                    ORDER BY h.analysis_date DESC, h.stock_code
                """).fetchall()
        return [dict(r) for r in rows]

    def list_all(self, limit: Optional[int] = None) -> list[dict]:
        """按日期升序返回全部分析记录（供信号前向收益批量刷新）。"""
        sql = "SELECT * FROM stock_analysis_history ORDER BY analysis_date, id"
        args: list = []
        if limit:
            sql += " LIMIT ?"
            args.append(limit)
        with db_conn() as conn:
            rows = conn.execute(sql, args).fetchall()
        return [dict(r) for r in rows]


class FinancialHistoryDAO:
    """财务历史数据 DAO（时序表 — 按日累积）"""

    def batch_save(self, records: list[dict]):
        """批量保存财务历史（UPSERT：新值为空时保留旧值）。

        **2026-10-25 修**：旧实现用 ``INSERT OR REPLACE`` 整行替换，重采集时
        缺省字段会把回填的 ``cash/capex/notice_date`` 等重置为 NULL（审计已用
        临时库复现）。现在改为 ``ON CONFLICT`` 逐列 ``COALESCE``：采集器没提供
        的字段保持原值；``created_at`` 保留首次写入时间（审计溯源）。
        """
        now = now_cn().isoformat()
        data_cols = (
            "roe", "gross_margin", "net_margin", "ocf_per_share", "debt_ratio",
            "revenue_growth", "profit_growth", "net_profit", "interest_coverage",
            "fcf", "total_shares", "roic", "eps", "cash", "interest_bearing_debt",
            "goodwill", "total_assets", "total_equity", "capex",
            "net_operate_cashflow", "notice_date",
        )
        updates = ", ".join(f"{c} = COALESCE(excluded.{c}, {c})" for c in data_cols)
        sql = f"""
            INSERT INTO financial_history
            (stock_code, report_date, report_type, roe, gross_margin, net_margin,
             ocf_per_share, debt_ratio, revenue_growth, profit_growth,
             net_profit, interest_coverage, fcf, total_shares, roic, eps,
             cash, interest_bearing_debt, goodwill, total_assets, total_equity,
             capex, net_operate_cashflow, notice_date,
             data_source, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(stock_code, report_date) DO UPDATE SET
                report_type = excluded.report_type,
                data_source = COALESCE(excluded.data_source, data_source),
                {updates}
        """
        with db_conn() as conn:
            for r in records:
                conn.execute(sql, (
                    r['stock_code'], r['report_date'],
                    'A' if r['report_date'].endswith('12-31') else 'Q',
                    r.get('roe'), r.get('gross_margin'), r.get('net_margin'),
                    r.get('ocf_per_share'), r.get('debt_ratio'),
                    r.get('revenue_growth'), r.get('profit_growth'),
                    r.get('net_profit'), r.get('interest_coverage'),
                    r.get('fcf'), r.get('total_shares'), r.get('roic'), r.get('eps'),
                    r.get('cash'), r.get('interest_bearing_debt'), r.get('goodwill'),
                    r.get('total_assets'), r.get('total_equity'),
                    r.get('capex'), r.get('net_operate_cashflow'), r.get('notice_date'),
                    'eastmoney', now
                ))

    def get_annual_reports(self, code: str) -> list[dict]:
        """获取某只股票的年报数据（最新在前）"""
        with db_conn() as conn:
            rows = conn.execute("""
                SELECT * FROM financial_history
                WHERE stock_code = ? AND report_type = 'A'
                ORDER BY report_date DESC
            """, (code,)).fetchall()
        return [dict(r) for r in rows]

    # 补充字段白名单（P0-3/4/10 + C2.5 兜底）：只允许这些列被回填
    EXTRA_FIELDS = ("cash", "interest_bearing_debt", "goodwill", "total_assets",
                    "total_equity", "capex", "net_operate_cashflow",
                    "notice_date", "fcf", "roic", "total_shares")

    def update_extra_fields(self, code: str, report_date: str,
                            values: dict) -> int:
        """只填 NULL 的补充字段（``COALESCE`` 保序），返回受影响行数。

        - 列白名单（``EXTRA_FIELDS``）：防止拼错列名写坏库。
        - 已有值**不覆盖**（幂等；重跑安全）。
        - 只作用于年报行（``report_type='A'``）。
        """
        cols = [k for k in self.EXTRA_FIELDS if values.get(k) is not None]
        if not cols:
            return 0
        sets = ", ".join(f"{c} = COALESCE({c}, ?)" for c in cols)
        params = [values[c] for c in cols] + [code, report_date]
        with db_conn() as conn:
            cur = conn.execute(
                f"UPDATE financial_history SET {sets} "
                "WHERE stock_code = ? AND report_date = ? AND report_type = 'A'",
                params)
            return cur.rowcount

    def targets_missing_notice_quarterly(self, limit: int | None = None,
                                         offset: int = 0, task: str | None = None,
                                         retry_no_data: bool = False,
                                         retry_partial: bool = False) -> list[tuple]:
        """``[(股票代码, 该股最新季报报告期)]``——季报披露日回填的目标集。

        入选条件：该股有 ``report_type='Q'`` 且 notice_date 为空/空白的行。

        - 第二个返回值同时当进度表的 ``covered_report_date``：新季报一到，
          ``covered < 新报告期`` 自动重新入选，不会被进度表永久锁死
          （与年报补充字段回填同一套语义）。
        - ``task`` 给了就按 ``backfill_progress`` 排除已处理过的股票；上游只回
          ~20 年历史，早年季度行可能永远填不上，不靠进度表这轮目标集永不收敛。
        """
        sql = ("SELECT stock_code, MAX(report_date) AS latest_q FROM financial_history"
               " WHERE report_type = 'Q'")
        params: list = []
        if task:
            skip = ["done"]
            if not retry_no_data:
                skip.append("no_data")
            if not retry_partial:
                skip.append("partial")
            marks = ", ".join("?" for _ in skip)
            sql += (" AND NOT EXISTS (SELECT 1 FROM backfill_progress p"
                    " WHERE p.task = ? AND p.code = financial_history.stock_code"
                    f" AND p.status IN ({marks})"
                    " AND COALESCE(p.covered_report_date, '') >="
                    " (SELECT MAX(f2.report_date) FROM financial_history f2"
                    "  WHERE f2.stock_code = financial_history.stock_code"
                    "    AND f2.report_type = 'Q'))")
            params.append(task)
            params.extend(skip)
        sql += (" GROUP BY stock_code"
                " HAVING SUM(CASE WHEN notice_date IS NULL OR TRIM(notice_date) = ''"
                "            THEN 1 ELSE 0 END) > 0"
                " ORDER BY stock_code")
        if limit is not None:
            sql += " LIMIT ? OFFSET ?"
            params += [limit, offset]
        with db_conn() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [(r["stock_code"], r["latest_q"]) for r in rows]

    def fill_quarterly_notice_dates(self, code: str, notices: dict,
                                    dry_run: bool = False) -> int:
        """按 ``{报告期: 披露日}`` 只填**季报行**的空缺 notice_date，返回填进行数。

        三重限制都不可省：``report_type='Q'`` 不碰年报行（年报有自己那条
        ``update_extra_fields`` 路径与口径）；``notice_date`` 已有值不覆盖（幂等、
        重跑安全）；报告期与披露日全走绑定参数，不拼进 SQL 文本。
        库里不存在的报告期命中 0 行——绝不因回填造出半截行。

        ``dry_run=True`` 用**同一个谓词**数"这次能填几行"而不写，所以预测不会
        与真实写入漂移（分成两条 SQL 迟早对不上）。
        """
        predicate = ("stock_code = ? AND report_date = ? AND report_type = 'Q'"
                     " AND (notice_date IS NULL OR TRIM(notice_date) = '')")
        touched = 0
        with db_conn() as conn:
            for report_date, notice in notices.items():
                if not notice:
                    continue
                if dry_run:
                    touched += conn.execute(
                        f"SELECT COUNT(*) FROM financial_history WHERE {predicate}",
                        (code, report_date)).fetchone()[0]
                    continue
                cur = conn.execute(
                    f"UPDATE financial_history SET notice_date = ? WHERE {predicate}",
                    (notice, code, report_date))
                touched += cur.rowcount
        return touched

    def targets_missing_deep_fields(self, fields: tuple, window: int,
                                    limit: int | None = None, offset: int = 0,
                                    task: str | None = None,
                                    retry_no_data: bool = False,
                                    retry_partial: bool = False) -> list[tuple]:
        """``[(股票代码, 最新报告期)]``——近 ``window`` 期里 ``fields`` 仍有 NULL 的股票。

        窗口口径与采集侧 ``_em_sheets_needed`` 一致（都只看最近 window 个报告期，
        老期缺口不绑架请求）；差别只在**不看冷却**：周六全量重拉就是给平日拉不上
        的股票再一次机会（批19-b）。``window<=0`` 钳到 1 期，与批17-a H3 建议①同规矩。

        ``fields`` 由调用方传（采集侧 ``EM_DEEP_FIELDS`` 单一来源）；列名要拼进 SQL，
        所以逐个过 ``DEEP_FIELD_COLUMNS`` 白名单（批8 P1-2）。
        """
        unknown = [f for f in fields if f not in self.DEEP_FIELD_COLUMNS]
        if unknown:
            raise ValueError(f"非白名单深度字段：{unknown}")
        cols = ", ".join(fields)
        having = " OR ".join(f"SUM({f} IS NULL) > 0" for f in fields)
        sql = f"""
            WITH ranked AS (
                SELECT stock_code, report_date, {cols},
                       ROW_NUMBER() OVER (PARTITION BY stock_code
                                          ORDER BY report_date DESC) AS rn
                FROM financial_history)
            SELECT stock_code, MAX(report_date) AS latest FROM ranked
            WHERE rn <= ?"""
        params: list = [max(1, int(window))]
        if task:
            skip = ["done"]
            if not retry_no_data:
                skip.append("no_data")
            if not retry_partial:
                skip.append("partial")
            marks = ", ".join("?" for _ in skip)
            sql += (" AND NOT EXISTS (SELECT 1 FROM backfill_progress p"
                    " WHERE p.task = ? AND p.code = ranked.stock_code"
                    f" AND p.status IN ({marks})"
                    " AND COALESCE(p.covered_report_date, '') >="
                    " (SELECT MAX(f2.report_date) FROM financial_history f2"
                    "  WHERE f2.stock_code = ranked.stock_code))")
            params.append(task)
            params.extend(skip)
        sql += f" GROUP BY stock_code HAVING {having} ORDER BY stock_code"
        if limit is not None:
            sql += " LIMIT ? OFFSET ?"
            params += [limit, offset]
        with db_conn() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [(r["stock_code"], r["latest"]) for r in rows]

    def targets_missing_interest_coverage(self, limit: int | None = None,
                                          offset: int = 0, task: str | None = None,
                                          retry_no_data: bool = False,
                                          retry_partial: bool = False) -> list[tuple]:
        """``[(股票代码, 该股最新报告期)]``——利息保障倍数回填的目标集（批19-c）。

        入选条件：该股**任一报告期**（年报 + 季报都算）``interest_coverage`` 为 NULL。
        与 ``targets_missing_notice_quarterly`` 的差别就在这一点：ic 的缺口在季报行
        （产线 2026 三个季度全空），只筛 ``report_type='Q'`` 会漏掉年报里同样空的行，
        只筛 ``'A'`` 则正好把派工单点名的那三格排除在外。

        第二个返回值同时当进度表的 ``covered_report_date``：新报告期一到，
        ``covered < 新报告期`` 自动重新入选，不会被进度表永久锁死。
        """
        sql = ("SELECT stock_code, MAX(report_date) AS latest FROM financial_history")
        params: list = []
        if task:
            skip = ["done"]
            if not retry_no_data:
                skip.append("no_data")
            if not retry_partial:
                skip.append("partial")
            marks = ", ".join("?" for _ in skip)
            sql += (" WHERE NOT EXISTS (SELECT 1 FROM backfill_progress p"
                    " WHERE p.task = ? AND p.code = financial_history.stock_code"
                    f" AND p.status IN ({marks})"
                    " AND COALESCE(p.covered_report_date, '') >="
                    " (SELECT MAX(f2.report_date) FROM financial_history f2"
                    "  WHERE f2.stock_code = financial_history.stock_code))")
            params.append(task)
            params.extend(skip)
        sql += (" GROUP BY stock_code"
                " HAVING SUM(interest_coverage IS NULL) > 0"
                " ORDER BY stock_code")
        if limit is not None:
            sql += " LIMIT ? OFFSET ?"
            params += [limit, offset]
        with db_conn() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [(r["stock_code"], r["latest"]) for r in rows]

    def fill_interest_coverage(self, code: str, values: dict,
                               dry_run: bool = False) -> int:
        """按 ``{报告期: ic}`` 只填 ``interest_coverage`` 为 NULL 的行，返回填进行数。

        与 ``fill_quarterly_notice_dates`` 同口径，但**不限 report_type**：本件要修
        的就是季报 + 年报两种行。已有值不覆盖（幂等、重跑安全）；报告期与数值全走
        绑定参数；库里不存在的报告期命中 0 行——绝不因回填造出半截行。

        ``ic == 0`` 是合法值（营业利润为零），所以判空用 ``is None`` 而不是真值判断。
        ``dry_run=True`` 用**同一个谓词**数"这次能填几行"而不写，预测不会与写入漂移。
        """
        predicate = ("stock_code = ? AND report_date = ?"
                     " AND interest_coverage IS NULL")
        touched = 0
        with db_conn() as conn:
            for report_date, ic in values.items():
                if ic is None:
                    continue
                if dry_run:
                    touched += conn.execute(
                        f"SELECT COUNT(*) FROM financial_history WHERE {predicate}",
                        (code, report_date)).fetchone()[0]
                    continue
                cur = conn.execute(
                    f"UPDATE financial_history SET interest_coverage = ?"
                    f" WHERE {predicate}", (ic, code, report_date))
                touched += cur.rowcount
        return touched

    def get_codes_missing_extra(self, limit: int | None = None,
                                offset: int = 0, task: str | None = None,
                                retry_no_data: bool = False,
                                retry_partial: bool = False) -> list[str]:
        """返回"年报补充字段仍有 NULL"的股票代码（按 code 升序，可断点续跑）。

        判定：任一字段（cash / capex / notice_date）在该股任一年报为 NULL。

        - ``task``：给了就用 ``backfill_progress`` 排除**已处理过**的股票
          （否则老股票因上游只回 10 年、老年份永远 NULL 而永不消失）。
          只有进度记录覆盖到该股当前最新年报时才排除；新报告期到达后自动重新入选。
        - ``retry_no_data`` / ``retry_partial``：把上次对应状态的股票重新纳入
          （``partial`` = 至少一个数据源失败或返回空，字段可能没填全）。
        """
        sql = "SELECT stock_code FROM financial_history WHERE report_type = 'A'"
        params: list = []
        if task:
            skip = ["done"]
            if not retry_no_data:
                skip.append("no_data")
            if not retry_partial:
                skip.append("partial")
            marks = ", ".join("?" for _ in skip)
            # 只有进度记录覆盖到"当前最新年报"时才排除；新报告期到达后自动重新入选
            sql += (" AND NOT EXISTS (SELECT 1 FROM backfill_progress p"
                    " WHERE p.task = ? AND p.code = financial_history.stock_code"
                    f" AND p.status IN ({marks})"
                    " AND COALESCE(p.covered_report_date, '') >="
                    " (SELECT MAX(f2.report_date) FROM financial_history f2"
                    "  WHERE f2.stock_code = financial_history.stock_code"
                    "    AND f2.report_type = 'A'))")
            params.append(task)
            params.extend(skip)
        sql += """
            GROUP BY stock_code
            HAVING SUM(cash IS NULL) > 0
                OR SUM(capex IS NULL) > 0
                OR SUM(notice_date IS NULL) > 0
            ORDER BY stock_code
        """
        if limit is not None:
            sql += " LIMIT ? OFFSET ?"
            params += [limit, offset]
        with db_conn() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [r["stock_code"] for r in rows]

    def mark_backfill_done(self, task: str, code: str, updated_rows: int = 0,
                           status: str = "done",
                           covered_report_date: str | None = None) -> None:
        """记录回填进度（``task``+``code`` 唯一，幂等覆盖）。

        status：``done``（三源都返回数据）/ ``partial``（至少一源失败或空，
        字段可能漏填，需重试）/ ``no_data``（整只无数据）。

        ``covered_report_date`` 缺省取该股当前最新年报日期；查询目标集时只有
        覆盖到最新报告期才排除该股票 —— 否则未来年报会被进度表永久锁死。
        """
        with db_conn() as conn:
            if covered_report_date is None:
                row = conn.execute(
                    "SELECT MAX(report_date) AS rd FROM financial_history"
                    " WHERE stock_code = ? AND report_type = 'A'",
                    (code,)).fetchone()
                covered_report_date = row["rd"] if row else None
            conn.execute(
                "INSERT OR REPLACE INTO backfill_progress"
                " (task, code, updated_rows, status, covered_report_date, updated_at)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (task, code, updated_rows, status, covered_report_date,
                 now_cn().isoformat()))

    def backfill_progress_summary(self, task: str) -> dict:
        """某任务的进度汇总：{done, partial, no_data, updated_rows}。"""
        with db_conn() as conn:
            row = conn.execute(
                "SELECT SUM(status = 'done') AS done,"
                "       SUM(status = 'partial') AS partial,"
                "       SUM(status = 'no_data') AS no_data,"
                "       SUM(updated_rows) AS updated_rows"
                " FROM backfill_progress WHERE task = ?", (task,)).fetchone()
        return {"done": row["done"] or 0, "partial": row["partial"] or 0,
                "no_data": row["no_data"] or 0,
                "updated_rows": row["updated_rows"] or 0}

    def get_all_annual(self, min_year: int = 2016) -> list[dict]:
        """获取所有股票的年报数据（默认2016起，覆盖10年）"""
        with db_conn() as conn:
            rows = conn.execute("""
                SELECT * FROM financial_history
                WHERE report_type = 'A' AND substr(report_date, 1, 4) >= ?
                ORDER BY stock_code, report_date
            """, (str(min_year),)).fetchall()
        return [dict(r) for r in rows]

    def get_annual_by_codes(self, codes: list[str],
                            min_year: int = 2016) -> list[dict]:
        """按代码取年报（过滤条件与排序同 get_all_annual，只缩小扫描范围）。

        审计 N20：钉选 1 只票的 summary 重建不该把 10 万+ 行全表读进内存。
        """
        uniq = [c for c in dict.fromkeys(codes) if c]
        out: list[dict] = []
        with db_conn() as conn:
            for i in range(0, len(uniq), 450):  # SQLite 变量上限 999
                chunk = uniq[i:i + 450]
                marks = ','.join('?' * len(chunk))
                rows = conn.execute(
                    f"SELECT * FROM financial_history "
                    f"WHERE report_type = 'A' "
                    f"AND substr(report_date, 1, 4) >= ? "
                    f"AND stock_code IN ({marks}) "
                    f"ORDER BY stock_code, report_date",
                    (str(min_year), *chunk)).fetchall()
                out.extend(dict(r) for r in rows)
        return out

    def count_stocks_with_data(self) -> int:
        """有历史数据的股票数量"""
        with db_conn() as conn:
            row = conn.execute(
                "SELECT COUNT(DISTINCT stock_code) as cnt FROM financial_history"
            ).fetchone()
        return row['cnt'] if row else 0

    def get_data_years(self, code: str) -> tuple:
        """数据覆盖区间"""
        with db_conn() as conn:
            row = conn.execute(
                "SELECT MIN(report_date) as min_d, MAX(report_date) as max_d "
                "FROM financial_history WHERE stock_code = ?", (code,)
            ).fetchone()
        if row and row['min_d']:
            return (row['min_d'][:4], row['max_d'][:4])
        return (None, None)

    def has_code(self, code: str) -> bool:
        """是否已有历史数据"""
        with db_conn() as conn:
            row = conn.execute(
                "SELECT 1 FROM financial_history WHERE stock_code = ? LIMIT 1",
                (code,)
            ).fetchone()
        return row is not None

    def get_latest_report_dates(self, codes: list[str]) -> dict[str, str]:
        """批量获取每只股票最新的报告期，返回 {code: report_date}。"""
        if not codes:
            return {}
        placeholders = ','.join('?' * len(codes))
        with db_conn() as conn:
            rows = conn.execute(
                f"""SELECT stock_code, MAX(report_date) as max_date
                    FROM financial_history
                    WHERE stock_code IN ({placeholders})
                    GROUP BY stock_code""",
                codes,
            ).fetchall()
        return {r['stock_code']: r['max_date'] for r in rows}

    # 深度字段列白名单（f-string 会把列名拼进 SQL，只允许这些；采集侧传进来的
    # 清单必须逐个在这里出现，Hermes H3 小建议②的落点）
    DEEP_FIELD_COLUMNS = ("interest_coverage", "fcf", "total_shares", "roic",
                          "ocf_per_share")

    def get_deep_field_dates(self, codes: list[str],
                             fields: tuple) -> dict[str, dict[str, set]]:
        """批量返回"哪些报告期已经有深度字段"，供增量采集判定要不要发请求。

        返回 ``{code: {字段名: {已有该字段的报告期}}}``。
        用**报告期集合**而不是"这只票填满了没"的布尔：新披露一期，布尔会立刻过期
        （老期填满≠新期有值），而集合天然把新期算成"缺"。
        ``fields`` 由调用方（采集侧 `EM_DEEP_FIELDS`）传入，本方法不再自带字段清单——
        判据用哪几列与查询取哪几列从此是同一份，新增列时漏一边会被用例打红。
        """
        if not codes:
            return {}
        unknown = [f for f in fields if f not in self.DEEP_FIELD_COLUMNS]
        if unknown:
            raise ValueError(f"非白名单深度字段：{unknown}")
        placeholders = ','.join('?' * len(codes))
        cols = ', '.join(fields)
        out: dict[str, dict[str, set]] = {}
        with db_conn() as conn:
            rows = conn.execute(
                f"""SELECT stock_code, report_date, {cols}
                    FROM financial_history
                    WHERE stock_code IN ({placeholders})""",
                codes,
            ).fetchall()
        for r in rows:
            d = out.setdefault(r['stock_code'], {f: set() for f in fields})
            for f in fields:
                if r[f] is not None:
                    d[f].add(r['report_date'])
        return out

    def get_report_dates(self, codes: list[str]) -> dict[str, list[str]]:
        """批量返回每只股票库内**全部报告期**（新→旧）。

        与 ``get_deep_field_dates`` 配对使用：后者给"哪些期已有深度字段"，
        本方法给"这只票有哪些期"，两者一起才能判"近 N 期里有没有缺"
        （批19-a 的 todo 判定）。一次查询取回，不在采集循环里逐只查。
        """
        if not codes:
            return {}
        placeholders = ','.join('?' * len(codes))
        out: dict[str, list[str]] = {}
        with db_conn() as conn:
            rows = conn.execute(
                f"""SELECT stock_code, report_date FROM financial_history
                    WHERE stock_code IN ({placeholders})
                    ORDER BY stock_code, report_date DESC""",
                codes,
            ).fetchall()
        for r in rows:
            out.setdefault(r['stock_code'], []).append(r['report_date'])
        return out

    def get_backfill_marks(self, task: str, codes: list[str]) -> dict[str, dict]:
        """批量取进度表标记 ``{code: {status, covered_report_date}}``。

        增量采集用它做"同一报告期拉过就冷却"（母方 2026-11-05 EM 冷却裁定）：
        上游确实供不出这个字段时，不冷却就会每天白拉同一只票。
        """
        if not codes:
            return {}
        placeholders = ','.join('?' * len(codes))
        with db_conn() as conn:
            rows = conn.execute(
                f"""SELECT code, status, covered_report_date
                    FROM backfill_progress
                    WHERE task = ? AND code IN ({placeholders})""",
                [task, *codes],
            ).fetchall()
        return {r['code']: {'status': r['status'],
                            'covered_report_date': r['covered_report_date']}
                for r in rows}


class FinancialSummaryDAO:
    """财务汇总快照 DAO"""

    def save(self, code: str, summary: dict):
        now = now_cn().isoformat()
        with db_conn() as conn:
            conn.execute("""
                INSERT OR REPLACE INTO financial_summary
                (stock_code, roe_5y_avg, roe_5y_count, gross_margin_5y_avg,
                 net_margin_5y_avg, ocf_5y_trend, ocf_latest,
                 ocf_positive_years, debt_ratio_latest, net_profit_5y_sum,
                 ocf_5y_sum,
                 intcov_5y_avg, fcf_5y_sum, share_dilution_5y, roic_5y_avg,
                 roe_10y_avg, net_margin_10y_avg, intcov_10y_avg,
                 fcf_10y_sum, share_dilution_10y, fcf_positive_years_10,
                 roe_volatility, roe_improvement, roic_10y_avg,
                 roe_unavailable_reason, data_years, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                        ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                code,
                summary.get('roe_5y_avg'),
                summary.get('roe_5y_count'),
                summary.get('gross_margin_5y_avg'),
                summary.get('net_margin_5y_avg'),
                summary.get('ocf_5y_trend'),
                summary.get('ocf_latest'),
                summary.get('ocf_positive_years'),
                summary.get('debt_ratio_latest'),
                summary.get('net_profit_5y_sum'),
                # N5①（2026-10-29）：与 net_profit_5y_sum 同窗配对的 OCF 累计——
                # 此前该键被这份显式列清单静默丢弃（rebuild 算了也落不了库）
                summary.get('ocf_5y_sum'),
                summary.get('intcov_5y_avg'),
                summary.get('fcf_5y_sum'),
                summary.get('share_dilution_5y'),
                summary.get('roic_5y_avg'),
                # 10年新增字段
                summary.get('roe_10y_avg'),
                summary.get('net_margin_10y_avg'),
                summary.get('intcov_10y_avg'),
                summary.get('fcf_10y_sum'),
                summary.get('share_dilution_10y'),
                summary.get('fcf_positive_years_10'),
                summary.get('roe_volatility'),
                summary.get('roe_improvement'),
                summary.get('roic_10y_avg'),
                summary.get('roe_unavailable_reason'),
                summary.get('data_years'),
                now
            ))

    def get(self, code: str) -> Optional[dict]:
        with db_conn() as conn:
            row = conn.execute(
                "SELECT * FROM financial_summary WHERE stock_code = ?", (code,)
            ).fetchone()
        return dict(row) if row else None

    def get_batch(self, codes: list[str]) -> dict[str, dict]:
        if not codes:
            return {}
        placeholders = ','.join('?' * len(codes))
        with db_conn() as conn:
            rows = conn.execute(
                f"SELECT * FROM financial_summary WHERE stock_code IN ({placeholders})",
                codes
            ).fetchall()
        return {r['stock_code']: dict(r) for r in rows}

class WatchlistDAO:
    """用户钉选的股票（不受每日 Top20 限制，用于长期跟踪已关注的标的）"""

    def add(self, code: str, name: str, note: str = None) -> bool:
        """加入钉选（已存在则忽略）"""
        with db_conn() as conn:
            cur = conn.execute(
                "INSERT OR IGNORE INTO watchlist (code, name, added_at, note) VALUES (?, ?, ?, ?)",
                (code, name, now_cn().isoformat(), note)
            )
            return cur.rowcount > 0

    def remove(self, code: str) -> bool:
        """取消钉选"""
        with db_conn() as conn:
            cur = conn.execute("DELETE FROM watchlist WHERE code = ?", (code,))
            return cur.rowcount > 0

    def list_all(self) -> list[dict]:
        """返回所有钉选股票（按加入时间倒序，含 stock_snapshot 的最新行情作 fallback）"""
        with db_conn() as conn:
            rows = conn.execute(
                "SELECT w.*, s.pe, s.pb, s.roe, s.revenue_growth, "
                "s.profit_growth, s.debt_ratio, s.dividend_yield, s.dividend_years, "
                "s.dividend_year, s.market_cap, s.current_price as snapshot_price "
                "FROM watchlist w "
                "LEFT JOIN stock_snapshot s ON w.code = s.code "
                "ORDER BY w.added_at DESC"
            ).fetchall()
        return [dict(r) for r in rows]

    def is_watched(self, code: str) -> bool:
        with db_conn() as conn:
            row = conn.execute(
                "SELECT 1 FROM watchlist WHERE code = ?", (code,)
            ).fetchone()
        return row is not None

    def get_watched_codes(self) -> set:
        """返回所有已钉选的 code 集合（供批量查询用）"""
        with db_conn() as conn:
            rows = conn.execute("SELECT code FROM watchlist").fetchall()
        return {r[0] for r in rows}

    def update_price(self, code: str, price: float):
        """更新最新价（调度器每日拉行情后调用）"""
        with db_conn() as conn:
            conn.execute(
                "UPDATE watchlist SET latest_price = ?, last_updated = ? WHERE code = ?",
                (price, now_cn().isoformat(), code)
            )

    def update_signal(self, code: str, signal: str):
        """更新最近一次 AI 信号"""
        with db_conn() as conn:
            conn.execute(
                "UPDATE watchlist SET last_signal = ?, last_updated = ? WHERE code = ?",
                (signal, now_cn().isoformat(), code)
            )

    def add_note(self, code: str, note: str, note_type: str = "weekly",
                 model: str = None) -> bool:
        """添加投资笔记（AI 或用户）。model 为撰写方模型标识（外部 AI 必填溯源）。"""
        with db_conn() as conn:
            cur = conn.execute(
                "INSERT INTO watchlist_notes (code, note, note_type, model, created_at) VALUES (?, ?, ?, ?, ?)",
                (code, note, note_type, model, now_cn().isoformat())
            )
            return cur.rowcount > 0

    def list_notes(self, code: str, limit: int = 10) -> list[dict]:
        """获取某只股票的投资笔记列表"""
        with db_conn() as conn:
            rows = conn.execute(
                "SELECT * FROM watchlist_notes WHERE code = ? ORDER BY created_at DESC LIMIT ?",
                (code, limit)
            ).fetchall()
        return [dict(r) for r in rows]

    def clear(self):
        """清空钉选"""
        with db_conn() as conn:
            conn.execute("DELETE FROM watchlist")


def _price_cell(value):
    """价格列的入库闸门：只有 **>0** 才算一个价。

    上游（新浪/东财）把无成交、停牌日写成 ``0.00``——产线实证 184 行（全在
    920xxx 北交所，夹在正常价之间）。0 进契约列会把收益序列变成 ``-100%/+900%``，
    而真值是"那几天没有成交"，所以非正数在这里降成 None：新行存 NULL（与母方对
    存量的处置同形），已有行的 COALESCE 就不会被 0 覆盖掉真价。
    注意 ``volume``/``amount`` **不走这个闸门**——它们的 0 是真实无成交。
    """
    if isinstance(value, bool) or value is None:
        return None
    return value if isinstance(value, (int, float)) and value > 0 else None


class KlineDAO:
    """K线日线数据 DAO（2026-09-28 从 WatchlistDAO 迁回：历史重构误删类，致 routes/scheduler ImportError）"""
    def upsert_many(self, code: str, records: list[dict]) -> int:
        """批量写入日K（UPSERT）

        records 字段：trade_date, open, close, high, low, volume, amount,
        turnover, close_raw, close_adj, shares。
        2026-10-26 起：只带 close 的旧调用不会清空 raw/adj/shares（COALESCE）。

        **契约列写路径维护（2026-10-27，Issue #4/#8 审计 F1；同日 Hermes P0-1 收口）**：
        - ``close_qfq``：契约恒等于 ``close``（§9.1 close 展示列=close_qfq）。
          **强制** close_qfq := close（忽略调用方传入的 close_qfq——调用方
          分叉值会直接违反契约；冲突更新镜像的是**这次落库的那个 close**：
          传入空/0 时 close 保留旧值，close_qfq 也跟着保留，不留
          "close 有值而 qfq 发散"的态）。
        - ``market``/``instrument_id``：6 位数字代码推导 ``CN``/``CN:xxxxxx``
          （§9.2 契约）；非 6 位数字（未来港股/美股）不推导，保持 NULL
          （不臆造），由该市场接入时显式传入。
        - 冲突更新均用 COALESCE 保留旧值。

        **零价不进价格列（批13-e，2026-11-03）**：上游把无成交/停牌日写成 ``0.00``
        （产线实证：北交所 184 行 close=0，夹在正常价之间）。0 破坏比值与收益，
        所以价格列是**三态**而不是"非空即写"：``>0`` 覆盖、``<=0``（含负数）
        **保留已有真价**、调用方显式给 NULL 才清空。

        第三种区分不能省：Hermes P0-1 要求"close 被传空 → close_qfq 同步空"，
        13-e 要求"上游的 0 不许抹掉已有的价"——两件事都发生在冲突分支，所以 SET
        里判的是**原始入参** ``:raw_*``，而不是降过值的 ``excluded.*``（在 excluded
        上 0 和 NULL 长得一样，一合并就违反其中一条契约）。新行侧没有这个歧义：
        ``_price_cell`` 把非正数降成 NULL 存进去，与母方对存量的处置同形。
        ``volume``/``amount`` 不在闸门内：**0 是真实的无成交**，照写不误。
        """
        if not records:
            return 0
        with db_conn() as conn:
            for r in records:
                # 契约列推导：close_qfq 强制镜像 close（P0-1）；
                # market/instrument_id 由 code 推导（不臆造）
                raw = {k: r.get(k) for k in ("open", "close", "high", "low")}
                iid = r.get('instrument_id')
                if iid is None and len(code) == 6 and code.isdigit():
                    iid = f"CN:{code}"
                elif iid is None:
                    # 保持 NULL（不臆造），但不再无声——审计 P1-1
                    _warn_unsupported_code(code)
                mkt = r.get('market')
                if mkt is None and iid and str(iid).startswith("CN:"):
                    mkt = "CN"
                params = {
                    "code": code, "trade_date": r['trade_date'],
                    "open": _price_cell(raw["open"]),
                    "close": _price_cell(raw["close"]),
                    "high": _price_cell(raw["high"]),
                    "low": _price_cell(raw["low"]),
                    "raw_open": raw["open"], "raw_close": raw["close"],
                    "raw_high": raw["high"], "raw_low": raw["low"],
                    "volume": r.get('volume'), "amount": r.get('amount'),
                    "turnover": r.get('turnover'),
                    "close_raw": _price_cell(r.get('close_raw')),
                    "close_adj": _price_cell(r.get('close_adj')),
                    "shares": r.get('shares'),
                    "market": mkt, "instrument_id": iid,
                }
                conn.execute("""
                    INSERT INTO kline_daily
                    (code, trade_date, open, close, high, low, volume, amount,
                     turnover, close_raw, close_adj, shares,
                     close_qfq, market, instrument_id)
                    VALUES (:code, :trade_date, :open, :close, :high, :low,
                            :volume, :amount, :turnover, :close_raw,
                            :close_adj, :shares, :close, :market, :instrument_id)
                    ON CONFLICT(code, trade_date) DO UPDATE SET
                        open = CASE WHEN :raw_open IS NULL THEN NULL
                                    WHEN :raw_open > 0 THEN :open
                                    ELSE open END,
                        close = CASE WHEN :raw_close IS NULL THEN NULL
                                     WHEN :raw_close > 0 THEN :close
                                     ELSE close END,
                        high = CASE WHEN :raw_high IS NULL THEN NULL
                                    WHEN :raw_high > 0 THEN :high
                                    ELSE high END,
                        low = CASE WHEN :raw_low IS NULL THEN NULL
                                   WHEN :raw_low > 0 THEN :low
                                   ELSE low END,
                        volume = :volume,
                        amount = :amount,
                        turnover = COALESCE(:turnover, turnover),
                        close_raw = COALESCE(:close_raw, close_raw),
                        close_adj = COALESCE(:close_adj, close_adj),
                        shares = COALESCE(:shares, shares),
                        -- 镜像本次落库的那个 close（正数=新值，空=空，非正=保留值）
                        close_qfq = CASE WHEN :raw_close IS NULL THEN NULL
                                         WHEN :raw_close > 0 THEN :close
                                         ELSE close END,
                        market = COALESCE(:market, market),
                        instrument_id = COALESCE(:instrument_id, instrument_id)
                """, params)
        return len(records)

    def get_daily(self, code: str, limit: int = 250) -> list[dict]:
        """按日期升序返回日K（最近 limit 条）"""
        with db_conn() as conn:
            rows = conn.execute(
                "SELECT * FROM kline_daily WHERE code = ? "
                "ORDER BY trade_date DESC LIMIT ?",
                (code, limit)
            ).fetchall()
        # 反转为升序（API 需要）
        return [dict(r) for r in reversed(rows)]

    def get_latest_date(self, code: str) -> str | None:
        """获取该股票最新已缓存日期"""
        with db_conn() as conn:
            row = conn.execute(
                "SELECT MAX(trade_date) as max_date FROM kline_daily WHERE code = ?",
                (code,)
            ).fetchone()
        return row['max_date'] if row else None


class DailyCloseDAO:
    """当日全市场收盘覆盖层（F2，2026-10-30；raw 口径，见 daily_close DDL 注释）。"""

    def upsert_batch(self, quotes: list[dict], trade_date: str) -> int:
        """批量落当日收盘。行情 dict 兼容三种键名：主路径腾讯 parse_tc_line 给
        ``current_price``，自算兜底给 ``price``，直给 ``close`` 也收——三套并存
        是既有事实，测试与覆盖层回填都可能用不同形状喂。"""
        rows = []
        for q in quotes:
            code = q.get('code')
            close = q.get('price')
            if close is None:
                close = q.get('current_price')
            if close is None:
                close = q.get('close')
            if not code or close is None:
                continue
            rows.append((code, trade_date, close,
                         q.get('amount'), q.get('volume')))
        if not rows:
            return 0
        with db_conn() as conn:
            conn.executemany(
                "INSERT OR REPLACE INTO daily_close "
                "(code, trade_date, close, amount, volume) VALUES (?,?,?,?,?)",
                rows)
        return len(rows)

    def closes_for(self, trade_date: str) -> dict[str, dict]:
        """某日覆盖层：{code: {close, amount, volume}}。"""
        with db_conn() as conn:
            rows = conn.execute(
                "SELECT code, close, amount, volume FROM daily_close "
                "WHERE trade_date = ?", (trade_date,)).fetchall()
        return {r["code"]: {"close": r["close"], "amount": r["amount"],
                            "volume": r["volume"]} for r in rows}


class BenchmarkDailyDAO:
    """基准指数日线（价格指数，不含分红）。"""

    def upsert_many(self, code: str, records: list[dict]) -> int:
        rows = [(code, r['trade_date'], r['close']) for r in records
                if r.get('trade_date') and r.get('close') is not None]
        if not rows:
            return 0
        with db_conn() as conn:
            conn.executemany(
                "INSERT OR REPLACE INTO benchmark_daily "
                "(code, trade_date, close) VALUES (?, ?, ?)", rows)
        return len(rows)

    def get_series(self, code: str) -> list[dict]:
        """按日期升序返回全部日线；无数据返回 []。"""
        with db_conn() as conn:
            rows = conn.execute(
                "SELECT trade_date, close FROM benchmark_daily "
                "WHERE code = ? ORDER BY trade_date", (code,)).fetchall()
        return [dict(r) for r in rows]

    def latest_date(self, code: str) -> Optional[str]:
        with db_conn() as conn:
            row = conn.execute(
                "SELECT MAX(trade_date) AS d FROM benchmark_daily WHERE code = ?",
                (code,)).fetchone()
        return row['d'] if row else None


class DividendDAO:
    """年度现金分红（东财 stock_fhps_em 落库）。"""

    def upsert_many(self, records: list[dict]) -> int:
        now = now_cn().isoformat()
        rows = [(
            r['stock_code'], r['report_date'], r.get('cash_per_share'),
            r.get('eps'), r.get('reported_yield'),
            r.get('source', 'eastmoney'), now,
        ) for r in records if r.get('stock_code') and r.get('report_date')]
        if not rows:
            return 0
        with db_conn() as conn:
            conn.executemany("""
                INSERT OR REPLACE INTO dividend_annual
                (stock_code, report_date, cash_per_share, eps,
                 reported_yield, source, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, rows)
        return len(rows)

    def latest_by_codes(self, codes: list[str],
                        report_date: str | None = None) -> dict[str, dict]:
        """批量取分红；report_date 为空时取每只股票最新一期。"""
        if not codes:
            return {}
        out: dict[str, dict] = {}
        uniq = list(dict.fromkeys(codes))
        for i in range(0, len(uniq), 450):  # SQLite 变量上限 999
            chunk = uniq[i:i + 450]
            marks = ','.join('?' * len(chunk))
            with db_conn() as conn:
                if report_date:
                    sql = (f"SELECT * FROM dividend_annual WHERE report_date = ? "
                           f"AND stock_code IN ({marks})")
                    rows = conn.execute(sql, [report_date, *chunk]).fetchall()
                else:
                    sql = (f"SELECT * FROM dividend_annual WHERE stock_code IN ({marks}) "
                           f"AND report_date = (SELECT MAX(report_date) FROM dividend_annual x "
                           f"WHERE x.stock_code = dividend_annual.stock_code)")
                    rows = conn.execute(sql, chunk).fetchall()
            for r in rows:
                out[r['stock_code']] = dict(r)
        return out

    def get_latest(self, code: str) -> Optional[dict]:
        with db_conn() as conn:
            row = conn.execute(
                "SELECT * FROM dividend_annual WHERE stock_code = ? "
                "ORDER BY report_date DESC LIMIT 1", (code,)).fetchone()
        return dict(row) if row else None

    def count(self, report_date: str | None = None) -> int:
        with db_conn() as conn:
            if report_date:
                row = conn.execute(
                    "SELECT COUNT(*) AS c FROM dividend_annual WHERE report_date = ?",
                    (report_date,)).fetchone()
            else:
                row = conn.execute(
                    "SELECT COUNT(*) AS c FROM dividend_annual").fetchone()
        return row['c'] if row else 0

    def last_updated(self) -> Optional[str]:
        with db_conn() as conn:
            row = conn.execute(
                "SELECT MAX(updated_at) AS u FROM dividend_annual").fetchone()
        return row['u'] if row else None


class AnalysisOutcomeDAO:
    """AI 分析信号的前向收益（每条分析 × 每个基准一行）。"""

    _FIELDS = (
        'analysis_id', 'benchmark_code', 'stock_code', 'stock_name',
        'analysis_date', 'signal', 'confidence', 'verdict',
        'entry_date', 'entry_price', 'mos_at_entry',
        'ret_20', 'ret_60', 'ret_120',
        'bench_20', 'bench_60', 'bench_120',
        'excess_20', 'excess_60', 'excess_120',
    )

    def upsert_many(self, rows: list[dict]) -> int:
        if not rows:
            return 0
        now = now_cn().isoformat()
        values = [tuple(r.get(k) for k in self._FIELDS) + (now,) for r in rows]
        marks = ','.join('?' * (len(self._FIELDS) + 1))
        with db_conn() as conn:
            conn.executemany(
                f"INSERT OR REPLACE INTO analysis_outcome "
                f"({','.join(self._FIELDS)}, updated_at) VALUES ({marks})",
                values)
        return len(values)

    def get_all(self, benchmark_code: str | None = None) -> list[dict]:
        sql = "SELECT * FROM analysis_outcome"
        args: list = []
        if benchmark_code:
            sql += " WHERE benchmark_code = ?"
            args.append(benchmark_code)
        sql += " ORDER BY analysis_date, analysis_id"
        with db_conn() as conn:
            rows = conn.execute(sql, args).fetchall()
        return [dict(r) for r in rows]

    def get(self, analysis_id: int, benchmark_code: str) -> Optional[dict]:
        with db_conn() as conn:
            row = conn.execute(
                "SELECT * FROM analysis_outcome WHERE analysis_id = ? "
                "AND benchmark_code = ?", (analysis_id, benchmark_code)).fetchone()
        return dict(row) if row else None

    def list_recent(self, limit: int = 50,
                    benchmark_code: str | None = None) -> list[dict]:
        sql = "SELECT * FROM analysis_outcome"
        args: list = []
        if benchmark_code:
            sql += " WHERE benchmark_code = ?"
            args.append(benchmark_code)
        sql += " ORDER BY analysis_date DESC, analysis_id DESC LIMIT ?"
        args.append(limit)
        with db_conn() as conn:
            rows = conn.execute(sql, args).fetchall()
        return [dict(r) for r in rows]

    def delete_without_signal(self) -> int:
        """清理无 Signal 的占位行（老分析落库为空 JSON，无法验证方向）。"""
        with db_conn() as conn:
            cur = conn.execute(
                "DELETE FROM analysis_outcome "
                "WHERE signal IS NULL OR TRIM(signal) = ''")
            return cur.rowcount


class WatchlistThesisDAO:
    """论文（论点+假设+红线+卖出条件）：每股一行，复盘更新假设状态。"""

    @staticmethod
    def _row_to_dict(row) -> dict:
        return {
            "code": row["code"],
            "core_thesis": row["core_thesis"],
            "assumptions": json.loads(row["assumptions"] or "[]"),
            "red_lines": json.loads(row["red_lines"] or "[]"),
            "sell_conditions": json.loads(row["sell_conditions"] or "[]"),
            "source": row["source"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    @staticmethod
    def upsert(code: str, core_thesis: str, assumptions: list, red_lines: list,
               sell_conditions: list, source: str = "ai_analysis") -> dict:
        now = now_cn().isoformat(timespec="seconds")
        a_json = json.dumps(assumptions or [], ensure_ascii=False)
        r_json = json.dumps(red_lines or [], ensure_ascii=False)
        s_json = json.dumps(sell_conditions or [], ensure_ascii=False)
        with db_conn() as conn:
            row = conn.execute(
                "SELECT id FROM watchlist_thesis WHERE code=?", (code,)
            ).fetchone()
            if row:
                conn.execute(
                    "UPDATE watchlist_thesis SET core_thesis=?, assumptions=?, "
                    "red_lines=?, sell_conditions=?, source=?, updated_at=? "
                    "WHERE code=?",
                    (core_thesis, a_json, r_json, s_json, source, now, code),
                )
            else:
                conn.execute(
                    "INSERT INTO watchlist_thesis (code, core_thesis, assumptions, "
                    "red_lines, sell_conditions, source, created_at, updated_at) "
                    "VALUES (?,?,?,?,?,?,?,?)",
                    (code, core_thesis, a_json, r_json, s_json, source, now, now),
                )
        return WatchlistThesisDAO.get(code)

    @staticmethod
    def get(code: str) -> Optional[dict]:
        with db_conn() as conn:
            conn.row_factory = sqlite3.Row
            row = conn.execute(
                "SELECT * FROM watchlist_thesis WHERE code=?", (code,)
            ).fetchone()
        return WatchlistThesisDAO._row_to_dict(row) if row else None

    @staticmethod
    def get_many(codes: list) -> dict:
        """按 code 批量取论文（复盘注入用），返回 {code: thesis}。"""
        if not codes:
            return {}
        marks = ",".join("?" * len(codes))
        with db_conn() as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(
                f"SELECT * FROM watchlist_thesis WHERE code IN ({marks})", codes
            ).fetchall()
        return {r["code"]: WatchlistThesisDAO._row_to_dict(r) for r in rows}

    @staticmethod
    def apply_updates(code: str, assumptions: Optional[list],
                      red_lines: Optional[list]) -> Optional[dict]:
        """复盘写回：替换假设/红线状态（无论文时返回 None，不新建）。"""
        current = WatchlistThesisDAO.get(code)
        if not current:
            return None
        now = now_cn().isoformat(timespec="seconds")
        with db_conn() as conn:
            if assumptions is not None:
                conn.execute(
                    "UPDATE watchlist_thesis SET assumptions=?, updated_at=? WHERE code=?",
                    (json.dumps(assumptions, ensure_ascii=False), now, code),
                )
            if red_lines is not None:
                conn.execute(
                    "UPDATE watchlist_thesis SET red_lines=?, updated_at=? WHERE code=?",
                    (json.dumps(red_lines, ensure_ascii=False), now, code),
                )
        return WatchlistThesisDAO.get(code)


# 注：Paper*DAO（M4a 纸盘）已随 2026-09-20 路线调整删除（git 历史可查）。
