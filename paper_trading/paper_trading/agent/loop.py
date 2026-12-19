"""AI 交易员（固定运行时刻 + 收盘计划 + 开盘执行 + 事件复盘）。

与 TradingBridge.run_daily（MA 规则）互斥：同一账户同一天只跑其一，
由 cron 二选一。本循环自带“今日已决策”幂等闸。

运行节奏由 `agent.runtime` 决定，不读 `strategy.local.yaml` 的旧队列：
- 09:30–10:00 开盘执行：只消费当天已存计划，不临时问模型；
- 16:30–20:30 收盘计划：行情定稿到今天才问模型，成功后按计划日幂等；
- 其他时间 tick 静默跳过，不写无到点动作的 `ai:decide` 噪音流水。
"""
from __future__ import annotations

import json as _json
import math
import os
import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any, Optional

if TYPE_CHECKING:
    from paper_trading.cli import TradingBridge

from paper_trading.agent.prompts import MOTHER_RULES, TRADER_SYSTEM, USER_TMPL
from paper_trading.agent.runtime import due_action
from paper_trading.utils.market_time import in_open_exec_window
from paper_trading.utils.trading_calendar import (
    calendar_covers, is_trading_day, next_trading_day,
)

#: T96：候选池"当日定稿"覆盖率下限。低于它不出计划/不现决——旧实现取
#: `max(asof)`，只要 1 只有当日 K 线就放行，其余标的停在几天前也照样进 LLM
#: 上下文（与母库 issue #5 同类）。持仓另有一条更硬的线：必须全部当日。
FRESH_COVERAGE_MIN = 0.80

#: LLM 429/1305 后退避：避免 16:30–20:30 每 5 分钟重试把配额打满。
#: 失败一次后默认 30 分钟内不再问模型；成功出计划后清除。
#: `PAPER_AI_BACKOFF_MINUTES` 可覆盖（母项目 cron 用 5 分钟在计划窗口内重试）。
AI_BACKOFF_REL = Path("var") / "ai_backoff.json"


def _env_minutes(name: str, default: int) -> int:
    """读正整数环境变量；非法/缺失回退默认，避免启动被一个脏值打挂。"""
    try:
        return max(1, int(os.getenv(name, str(default))))
    except (TypeError, ValueError):
        return int(default)


AI_BACKOFF_MINUTES = _env_minutes("PAPER_AI_BACKOFF_MINUTES", 30)


def _backoff_path() -> Path:
    return AI_BACKOFF_REL


def _backoff_until(now: datetime) -> Optional[datetime]:
    """当前是否处于 LLM 退避期；返回退避截止时间或 None。"""
    try:
        raw = _json.loads(_backoff_path().read_text(encoding="utf-8"))
        until = datetime.fromisoformat(str(raw.get("until")))
    except (OSError, ValueError, TypeError):
        return None
    return until if until > now else None


def _set_backoff(now: datetime, reason: str = "") -> datetime:
    until = now + timedelta(minutes=AI_BACKOFF_MINUTES)
    try:
        p = _backoff_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(_json.dumps({
            "until": until.isoformat(timespec="seconds"),
            "reason": str(reason)[:200],
            "set_at": now.isoformat(timespec="seconds"),
        }, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass
    return until


def _clear_backoff() -> None:
    try:
        _backoff_path().unlink()
    except OSError:
        pass


def freshness_of(all_bars: dict, symbols: list[str], holdings: list[str],
                 required: str) -> dict:
    """逐只 K 线末根日期 → 新鲜度画像（不复用 max，避免掩盖个股陈旧）。

    返回 `{required,total,fresh,coverage,oldest,stale,holdings_stale,per_symbol}`。
    `stale` 是 `{symbol: 末根日期}`；`holdings_stale` 只含持仓里的陈旧项。
    """
    per: dict[str, Optional[str]] = {}
    for s in symbols:
        bars = all_bars.get(s) or []
        try:
            per[s] = bars[-1].timestamp.date().isoformat() if bars else None
        except Exception:                       # noqa: BLE001 - 坏 bar 当缺失
            per[s] = None
    fresh = [s for s in symbols if per.get(s) and per[s] >= required]
    stale = {s: per.get(s) for s in symbols if s not in fresh}
    hold_set = set(holdings or ())
    return {
        "required": required,
        "total": len(symbols),
        "fresh": len(fresh),
        "coverage": round(len(fresh) / len(symbols), 4) if symbols else 1.0,
        "oldest": min((v for v in per.values() if v), default=None),
        "stale": stale,
        "holdings_stale": {s: per.get(s) for s in hold_set if s not in fresh},
        "per_symbol": per,
    }


@dataclass
class AgentConfig:
    enabled: bool = True
    max_orders_per_run: int = 3
    max_order_value: float = 20000.0
    # G2-7：卖出切片（ADV 参与率；0=不切片）。只影响 rqalpha 子单节奏。
    sell_participation: float = 0.10
    sell_slice_interval_min: int = 5
    daily_loss_halt_pct: float = 0.05  # 累计浮亏超此比例，当天停手
    llm_timeout: float = 120.0  # 决策上下文大，放宽单次超时
    llm_retries: int = 1  # 仅超时重试一次，其他错误直接失败
    llm_max_tokens: int = 8192  # 答案区预算（实测推理 3000+ thinking 会挤掉答案）
    #: 问答（面板/CLI）的输出预算。与决策用的 8192 刻意不同：实测该端点的响应时间
    #: 跟着 max_tokens **上限**走（11-03：4096→82.4s、1536→45.5s、1200→28.3s，而真实
    #: 输出都约 650 token），决策要 JSON 预算、问答要快，两个数不该是同一个。
    #: 答案被这个上限掐断时 `llm_ask` 会显式标注（T67），不再静默。
    ask_max_tokens: int = 1536
    llm_thinking: str = "disabled"  # 格式受限决策默认关 thinking，又快又省又稳
    picks_enabled: bool = True   # AI 自主提名池外标的（候选之外也允许它选股）
    picks_max: int = 5           # 单轮最多提名多少只（1-10）
    #: 提名（picks）的输出预算。推理模型会把预算先花在 reasoning 上，
    #: 2048 在 Nemotron 上偏紧；8192 给 4x 余量，仍受 llm_max_tokens 封顶。
    picks_max_tokens: int = 8192
    # 决策可审计：每条 buy/sell 必须引用上下文里真实存在的数据字段（basis）
    require_basis: bool = False  # True=缺 basis 直接拒单（fail-closed）；False=只记录
    require_stop: bool = False   # True=买入必须有 risk_stop 或卖出条件，否则拒单
    #: 执行价 vs 基准价最大允许偏差（小数；0.30=A股最大日波幅 30%）。
    #: 超过即拒单——挡复权口径/取错列一类的尺度错误（2026-10-27 事故：
    #: price_map 取母库后复权 175.96 买入真实价 22.25 的票，虚付 7.9 倍）。
    max_price_deviation: float = 0.30
    context_budget: int = 8000   # 上下文 token 预算（压缩用；当前仅记录，P3 启用）
    # AI 条件单：LLM 只出触发条件，引擎盘中每分钟执行（实时层）
    conditions_enabled: bool = True
    max_conditions: int = 5
    condition_max_days: int = 3
    # 事件驱动复盘：只有异动才叫 LLM，避免按分钟空跑
    event_enabled: bool = True
    event_price_move_pct: float = 3.0
    event_drawdown_pct: float = 5.0
    event_cooldown_min: int = 30
    event_min_interval_min: int = 15
    event_max_calls_per_day: int = 6
    event_max_conditions: int = 3
    # 要闻/政策快讯：给模型判断“催化”用（外部原文，仅作信息；失败回空）
    news_enabled: bool = True
    news_limit: int = 12        # 进 prompt 的条数上限（政策类排前）
    news_timeout_sec: float = 15.0  # 抓取硬超时：连不上的源按超时回空，不挂死
    #: 策略健康策略：off=不注入；advisory=只注入建议（默认）；enforce=demote 时
    #: 拒绝新买入（卖出/持有不受影响）。enforce 是**用户显式策略**，不是默认。
    health_policy: str = "advisory"
    #: 周频调仓（立项口径：日频选股、周复盘调仓、持有 10–30 个交易日）。
    #: 代码默认关闭以兼容回测/测试；生产 config.yaml 显式开启。开启后：
    #: 常规买卖只在 rebalance_weekday（默认周一，遇假日顺延）执行；
    #: 非调仓日只允许止损/止盈/论点破坏卖出，不新开仓、不挂买入条件；
    #: 持有未满 min_holding_days 的常规卖出被拒（硬止损/论点破坏/止盈除外）。
    rebalance_enabled: bool = False
    rebalance_weekday: int = 0
    min_holding_days: int = 10
    #: 决策摘要返工：发现摘要与最终动作不一致时，让 AI 只重写摘要（不改动作）。
    #: 0=关闭；默认 1 次，失败降级为确定性摘要并留痕。
    summary_rework_attempts: int = 1

    def __post_init__(self):
        hp = str(self.health_policy or "advisory").strip().lower()
        if hp not in ("off", "advisory", "enforce"):
            raise ValueError(
                f"agent.health_policy 非法：{self.health_policy!r}"
                "（可选 off/advisory/enforce）")
        self.health_policy = hp
        try:
            self.rebalance_weekday = max(0, min(4, int(self.rebalance_weekday)))
        except (TypeError, ValueError):
            self.rebalance_weekday = 0
        try:
            self.min_holding_days = max(0, int(self.min_holding_days))
        except (TypeError, ValueError):
            self.min_holding_days = 10


#: basis 允许引用的上下文顶层字段（前缀校验，防止 AI 编造数据字段）
_BASIS_PREFIXES = frozenset({
    "account", "positions", "recent_closes", "recent_nav", "recent_ops",
    "value_view", "stock_cards", "financial_summary", "dividend", "outcomes",
    "thesis", "fundamentals", "screening", "market_regime", "data_provenance",
    "news", "intraday", "portfolio", "strategy_health", "strategy_allocations",
    "ai_scorecard", "value_cards",
})


def _normalize_basis(raw) -> tuple[list, str]:
    """把 basis 规范化成字段名列表；类型非法时返回 ( [], 错误信息 )。"""
    if raw is None:
        return [], ""
    if isinstance(raw, str):
        raw = [raw]
    if not isinstance(raw, (list, tuple)):
        return [], "basis 须为字段名数组"
    # 模型常把上下文里的 `screening.ai_trade_strategy` 写成顶层
    # `ai_trade_strategy.*`（2026-12-02/03 :8081 买入被这条连续拒单）。
    # 这是同一数据域的简写，统一补回 screening. 前缀，既不放宽白名单，
    # 又让审计记录指向真实上下文。
    aliases = {"ai_trade_strategy": "screening.ai_trade_strategy"}
    out = []
    for x in raw:
        s = str(x or "").strip()
        if not s:
            continue
        for short, full in aliases.items():
            if s == short or s.startswith(short + "."):
                s = full + s[len(short):]
                break
        out.append(s[:80])
    return out[:10], ""


def _basis_known(name: str) -> bool:
    """basis 字段是否引用了上下文里真实存在的数据域。"""
    return str(name).split(".", 1)[0] in _BASIS_PREFIXES


def _has_sell_condition(conditions, sym: str) -> bool:
    """该标的是否已有卖出条件单（用于买入止损门禁）。"""
    for c in conditions or []:
        if (isinstance(c, dict) and str(c.get("symbol", "")) == sym
                and str(c.get("side", "")).lower() == "sell"):
            return True
    return False


def _as_float(v) -> Optional[float]:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _as_int(v) -> Optional[int]:
    f = _as_float(v)
    return int(f) if f is not None else None


def _ask_llm(cfg, prompt: str, system: str, timeout: float, retries: int,
             max_tokens: int = 8192, thinking: str = "disabled") -> str:
    """决策路径的 LLM 调用：现在是 `provider.chat_with_retry` 的薄壳（T64）。

    原来这段自己实现超时重试 + thinking 透传降级，问答路径另写一份且没抄全，
    于是出现"决策带 timeout、问答用 LLMConfig 默认"的接线断层（30 秒超时那次）。
    逻辑提到 provider 之后两条路径共用同一份落点，签名保持不变是因为
    既有测试与调用点都按位置传参。
    """
    from paper_trading.llm.provider import chat_with_retry

    return chat_with_retry(cfg, [{"role": "user", "content": prompt}], system,
                           timeout=timeout, retries=retries,
                           max_tokens=max_tokens, thinking=thinking)


def today_str() -> str:
    """今日日期 YYYY-MM-DD（计划/幂等键用）。"""
    return datetime.now().date().isoformat()


def _extract_json(text: str) -> Optional[dict]:
    """从 LLM 输出中提取第一个 {...} 并解析，失败返回 None（fail-closed）。"""
    try:
        start = text.index("{")
        end = text.rindex("}") + 1
        obj = _json.loads(text[start:end])
        return obj if isinstance(obj, dict) else None
    except Exception:
        return None


#: 摘要返工只改文案，不改动作/成交；默认最多 1 次，失败降级为确定性摘要。
SUMMARY_REWORK_ATTEMPTS = 1

#: 这些词所在的从句是“计划/未执行/等待”，不算完成态，避免误报。
_SKIP_CLAUSE_WORDS = ("未执行", "未买入", "未卖出", "未成交", "计划",
                      "等待", "条件", "暂不", "不买", "不卖", "观望",
                      "已入队", "待执行")
_BUY_CLAIM_WORDS = ("新买入", "已买入", "买入")
_SELL_CLAIM_WORDS = ("已卖出", "卖出")
#: 周频调仓：这些卖出属于“风险管理”，不受“非调仓日/最短持有期”限制。
_EARLY_EXIT_TYPES = frozenset({"stop_loss", "take_profit", "thesis_break",
                               "time_stop", "mother_avoid"})


def _summary_clauses(text: str) -> list[str]:
    return [c.strip() for c in re.split(r"[；;。\n，,]", str(text or ""))
            if c.strip()]


def summary_issues(summary: str, decided: list[dict]) -> list[str]:
    """粗校验：摘要里的完成态买卖必须有最终“已成交”凭据。

    只做高置信度检查，避免把“等待买入/计划买入/未执行买入”误判；
    真正的改写由 `finalize_summary()` 让 AI 返工或降级确定性摘要。
    """
    issues: list[str] = []
    clauses = [c for c in _summary_clauses(summary)
               if not any(w in c for w in _SKIP_CLAUSE_WORDS)]
    filled_buys = [d for d in decided
                   if str(d.get("action")) == "buy"
                   and "已成交" in str(d.get("status") or "")]
    filled_sells = [d for d in decided
                    if str(d.get("action")) == "sell"
                    and "已成交" in str(d.get("status") or "")]
    buy_claims = [c for c in clauses if any(w in c for w in _BUY_CLAIM_WORDS)]
    sell_claims = [c for c in clauses if any(w in c for w in _SELL_CLAIM_WORDS)]
    if buy_claims and not filled_buys:
        issues.append("摘要出现买入完成态，但最终没有已成交买入："
                      + "；".join(buy_claims)[:80])
    if sell_claims and not filled_sells:
        issues.append("摘要出现卖出完成态，但最终没有已成交卖出："
                      + "；".join(sell_claims)[:80])
    # 摘要里带 6 位代码时，逐只核对最终成交；名称无法稳定映射，退回粗校验。
    filled_buy_syms = {str(d.get("symbol")) for d in filled_buys}
    filled_sell_syms = {str(d.get("symbol")) for d in filled_sells}
    for clause in buy_claims:
        missing = [s for s in re.findall(r"\d{6}", clause)
                   if s not in filled_buy_syms]
        if missing:
            issues.append("摘要称买入 " + "、".join(missing)
                          + "，但最终无该标的成交买入")
    for clause in sell_claims:
        missing = [s for s in re.findall(r"\d{6}", clause)
                   if s not in filled_sell_syms]
        if missing:
            issues.append("摘要称卖出 " + "、".join(missing)
                          + "，但最终无该标的成交卖出")
    return issues


def plan_summary_issues(summary: str, actions: list[dict]) -> list[str]:
    """计划阶段粗校验：摘要声称买入/卖出的代码，必须有同方向的动作。

    与 `summary_issues` 不同：计划阶段动作还没成交，不能要求“已成交”；
    只要求“摘要说买/卖的标的，actions 里确实是 buy/sell”。
    （2026-12-08 :8081 plan #30：摘要说买 002215 100 股，actions 是 hold。）
    """
    by_sym: dict[str, set[str]] = {}
    for a in actions or []:
        if not isinstance(a, dict):
            continue
        sym = str(a.get("symbol") or "")
        act = str(a.get("action") or "").lower()
        if sym and act in ("buy", "sell"):
            by_sym.setdefault(sym, set()).add(act)
    clauses = [c for c in _summary_clauses(summary)
               if not any(w in c for w in _SKIP_CLAUSE_WORDS)]
    issues: list[str] = []
    for clause in clauses:
        if any(w in clause for w in _BUY_CLAIM_WORDS):
            for sym in re.findall(r"\d{6}", clause):
                if "buy" not in by_sym.get(sym, set()):
                    issues.append(f"摘要称买入 {sym}，但 actions 无该标的买入")
        if any(w in clause for w in _SELL_CLAIM_WORDS):
            for sym in re.findall(r"\d{6}", clause):
                if "sell" not in by_sym.get(sym, set()):
                    issues.append(f"摘要称卖出 {sym}，但 actions 无该标的卖出")
    return issues


_QUOTA_CLAIM_RE = re.compile(
    r"(?:已用|用了|占用|使用).{0,8}(?:买入|下单|交易)?.{0,4}额度"
    r"|已用\s*\d+\s*笔"
    r"|单日.{0,6}(?:上限|额度).{0,8}(?:已满|用满|用完|已用)"
    r"|(?:今日|今天|当日).{0,6}(?:已买入|已买|已成交)")


def plan_claim_issues(summary: str, actions: list[dict], *,
                      buys_today: int = 0) -> list[str]:
    """计划阶段事实校验：拒绝与当日成交事实不符的“已用额度/今日已买入”断言。

    2026-12-19 母侧 Issue #21：plan #35/#36 以“今日已用1笔买入额度”为由
    不买/清仓（当日实际 0 笔买入成交）；plan #38/#39 把昨日买入说成“今日”。
    这里只标事实不符（供审计/面板/日志），动作层面的清仓由 sell_violation
    拦截；不静默改动作。"""
    issues: list[str] = []
    seen: set[str] = set()
    texts: list[tuple[str, str]] = [("summary", str(summary or ""))]
    for a in actions or []:
        if isinstance(a, dict):
            who = f"{a.get('symbol') or '?'}:{a.get('action') or '?'}"
            texts.append((who, str(a.get("reason") or "")))
    for who, text in texts:
        if not text or not _QUOTA_CLAIM_RE.search(text):
            continue
        m = re.search(r"已用\s*(\d+)\s*笔", text)
        if buys_today <= 0:
            msg = f"{who} 声称已用买入额度/今日已买入，但当日实际买入成交 0 笔"
        elif m and int(m.group(1)) != buys_today:
            msg = (f"{who} 声称已用 {m.group(1)} 笔买入额度，但当日实际"
                   f"买入成交 {buys_today} 笔")
        else:
            continue
        if msg not in seen:
            seen.add(msg)
            issues.append(msg)
    return issues


def deterministic_plan_summary(actions: list[dict]) -> str:
    """计划阶段摘要兜底：只写 actions 里真实存在的买卖，绝不写 hold。"""
    parts = []
    for a in actions or []:
        if not isinstance(a, dict):
            continue
        act = str(a.get("action") or "").lower()
        if act not in ("buy", "sell"):
            continue
        sym = str(a.get("symbol") or "")
        vol = a.get("volume")
        parts.append(f"{'买入' if act == 'buy' else '卖出'}{sym}"
                     + (f" {int(vol)}股" if str(vol).isdigit() else ""))
    return ("；".join(parts) + "；其余持有" if parts
            else "无买卖；其余持有")[:200]


def deterministic_summary(decided: list[dict]) -> str:
    """从最终动作/状态生成确定性摘要（返工失败时的兜底）。"""
    sells = [d for d in decided if str(d.get("action")) == "sell"]
    buys = [d for d in decided if str(d.get("action")) == "buy"]
    holds = [d for d in decided if str(d.get("action")) == "hold"]
    parts: list[str] = []
    for d in sells + buys:
        sym = str(d.get("symbol") or "")
        st = str(d.get("status") or "")
        act = "卖出" if str(d.get("action")) == "sell" else "买入"
        if "已成交" in st:
            parts.append(f"{act}{sym}（{st}）")
        elif "已入意图队列" in st:
            parts.append(f"{act}{sym}已入队待执行")
        elif "拒绝" in st or "未" in st:
            parts.append(f"未执行{act}{sym}")
        else:
            parts.append(f"{act}{sym}（{st[:40]}）")
    if holds:
        syms = [str(d.get("symbol") or "") for d in holds if d.get("symbol")]
        if syms:
            parts.append("持有" + "、".join(syms))
    return ("；".join(parts)[:200] if parts else "无交易")


def _rework_prompt(summary: str, decided: list[dict],
                   issues: list[str]) -> str:
    facts = [{"symbol": d.get("symbol"), "action": d.get("action"),
              "volume": d.get("volume"), "status": d.get("status"),
              "filled_price": d.get("filled_price")} for d in decided]
    return (
        "下面是已经执行完的最终动作（status 是唯一事实）：\n"
        + _json.dumps(facts, ensure_ascii=False)
        + "\n\n原始摘要：\n" + str(summary or "")[-400:]
        + "\n\n校验问题：\n" + "\n".join(issues)
        + "\n\n请只重写一句不超过 200 字的中文摘要："
          "已成交才写买入/卖出；已入队未成交写“已入队待执行”；"
          "被拒绝或未执行写“未执行”；不要把计划买入写成已完成；"
          "不要新增任何未出现在最终动作里的标的。"
          "只输出 {\"summary\": \"...\"}。"
    )


def finalize_summary(summary: str, decided: list[dict], *,
                     llm_cfg=None, agent_cfg=None,
                     issues: Optional[list[str]] = None,
                     logger=None) -> tuple[str, dict]:
    """校验并按需让 AI 返工摘要；失败降级为确定性摘要。

    边界：**只改 summary 文案，不碰 actions/orders/fills**。调用方必须在
    动作执行完成后调用，且不能把返工结果回写到交易路径。
    """
    issues = list(issues if issues is not None
                  else summary_issues(summary, decided))
    meta = {"source": "llm", "attempts": 0, "issues": issues,
            "original": str(summary or "")[:200]}
    if not issues:
        return summary, meta
    attempts = max(0, int(getattr(agent_cfg, "summary_rework_attempts",
                                  SUMMARY_REWORK_ATTEMPTS) or 0))
    current = summary
    for i in range(attempts):
        if llm_cfg is None:
            break
        try:
            _rework_max = min(1024, max(
                128, int(getattr(agent_cfg, "llm_max_tokens", 8192) or 8192)))
            _rework_thinking = str(
                getattr(agent_cfg, "llm_thinking", "disabled"))
            raw = _ask_llm(
                llm_cfg, _rework_prompt(current, decided, issues),
                "你是交易决策摘要校对器；只输出 JSON，不解释。",
                timeout=float(getattr(agent_cfg, "llm_timeout", 120.0) or 120.0),
                retries=int(getattr(agent_cfg, "llm_retries", 0) or 0),
                max_tokens=_rework_max,
                thinking=_rework_thinking)
        except Exception as exc:                # noqa: BLE001 - 返工失败必须可降级
            if logger:
                logger.warning("summary rework failed: %s", exc)
            break
        obj = _extract_json(raw or "")
        cand = str((obj or {}).get("summary") or "").strip()[:200]
        if not cand:
            break
        current = cand
        meta["attempts"] = i + 1
        issues = summary_issues(current, decided)
        if not issues:
            meta.update(source="llm_reworked", issues=[])
            return current, meta
    fallback = deterministic_summary(decided)
    meta.update(source="deterministic_fallback", issues=issues,
                reworked=str(current or "")[:200])
    return fallback, meta


def parse_picks(raw: Optional[str], cap: int = 5) -> list[dict]:
    """解析 LLM 提名（pass1）：只取 query 字段，脏输出/坏 JSON 一律返回 []。"""
    obj = _extract_json(raw or "")
    if not obj:
        return []
    picks = obj.get("picks")
    if not isinstance(picks, list):
        return []
    out: list[dict] = []
    for p in picks:
        if isinstance(p, str):
            q, reason = p, ""
        elif isinstance(p, dict):
            q, reason = p.get("query") or p.get("name") or p.get("symbol") or "", \
                str(p.get("reason") or "")[:120]
        else:
            continue
        q = str(q).strip()
        if q:
            out.append({"query": q, "reason": reason})
        if len(out) >= max(1, cap):
            break
    return out


class AgentTrader:
    """日内一次的 AI 决策循环。"""

    def __init__(self, bridge: "TradingBridge", cfg: Optional[AgentConfig] = None) -> None:
        self.bridge = bridge
        self.cfg = cfg or AgentConfig()

    def _today_ops(self, day: Optional[str] = None) -> list[dict]:
        """今日全量流水（按日期查，不用最近 N 条窗口——窗口会被面板问答挤爆）。"""
        day = day or datetime.now().date().isoformat()
        return self.bridge.broker.get_op_log_day(day)

    def _live_runs_today(self, day: Optional[str] = None) -> list[str]:
        """今日实盘实质决策时刻表（HH:MM；试运行/dry 不计入，不消耗定时次数）。"""
        today = day or datetime.now().date().isoformat()
        out: list[str] = []
        for o in self._today_ops(today):
            if o["action"] != "ai:decide" or not o["ok"]:
                continue
            if str(o["timestamp"])[:10] != today:
                continue
            try:
                import json as _json

                res = _json.loads(o["result"] or "{}")
                prm = _json.loads(o["params"] or "{}")
            except Exception:
                res, prm = {}, {}
            if "skipped" in res or prm.get("mode", "live") == "dry":
                continue
            out.append(str(o["timestamp"])[11:16])
        return sorted(out)

    def _decided_today(self) -> bool:
        """今日是否已有实质决策（跳过类流水不算，避免早盘空跑锁死午后真跑）。"""
        return len(self._live_runs_today()) > 0

    def _scheme_txt(self) -> str:
        from paper_trading.agent.prompts import SCHEME_TMPL

        s = self.bridge.scheme
        txt = SCHEME_TMPL.format(title=s.title or s.name, name=s.name,
                                 desc=s.desc or "（无说明）",
                                 rules=s.rules or "（无额外规则，按通用风控与离场纪律执行）",
                                 exits=s.exits_note or "MA 死叉离场")
        if s.name == "custom" and (s.instruction or "").strip():
            txt += ("\n用户自定义交易指令（最高优先级，风控与合规除外）：\n"
                    + s.instruction.strip()[:2000])
        return txt

    def _health_snapshot(self) -> dict | None:
        """决策时的健康度原样快照（回放用；失败返回 unavailable，不阻断）。"""
        try:
            from paper_trading.strategy.health import health_payload

            h = health_payload(self.bridge.account_db_path)
        except Exception as exc:                # noqa: BLE001
            return {"available": False, "reason": f"{type(exc).__name__}: {exc}"}
        return {"available": bool(h.get("available")), "health": h.get("health"),
                "recommendation": h.get("recommendation"),
                "reasons": h.get("reasons") or [],
                "window": h.get("window"),
                "metrics": h.get("metrics") or {},
                "stale": h.get("stale"),
                **({"reason": h.get("reason")} if h.get("reason") else {})}

    def _prompt_order_cap(self, symbols: list[str]) -> float:
        """给 AI 看的实际单笔买入上限（G2-6：agent 护栏 ∩ risk NAV%）。"""
        try:
            nav = self.bridge.broker.get_nav(
                self.bridge.price_map(symbols)).total_value
        except Exception:                   # noqa: BLE001 - 取不到退回护栏
            nav = 0.0
        return min(float(self.cfg.max_order_value),
                   self.bridge.risk.buy_order_cap(float(nav)))

    def _is_rebalance_day(self, day: str) -> bool:
        """本周调仓日判定；功能关闭时恒为 True（旧行为）。"""
        if not bool(getattr(self.cfg, "rebalance_enabled", False)):
            return True
        from paper_trading.strategy.cadence import is_rebalance_day

        try:
            holidays = self.bridge.broker._holidays()
        except Exception:                   # noqa: BLE001 - 日历不可用按周末
            holidays = set()
        try:
            return is_rebalance_day(
                day, weekday=int(getattr(self.cfg, "rebalance_weekday", 0)),
                holidays=holidays)
        except Exception:                   # noqa: BLE001 - 判定失败不阻断执行
            return True

    def _held_trading_days(self, sym: str, today: str,
                           bars: Optional[list]) -> Optional[int]:
        """持有满多少个交易日（entry_day 起，含建仓日、不含今天）。

        entry_day 缺失/无日线时返回 None（不做持有期闸门，避免数据缺口锁仓）。
        """
        try:
            pos = self.bridge.broker.get_position(sym)
        except Exception:                   # noqa: BLE001
            pos = None
        entry = str(getattr(pos, "entry_day", "") or "")[:10]
        if not pos or pos.total_volume <= 0 or not entry:
            return None
        if not bars:
            return None
        try:
            first = min(b.timestamp.date().isoformat() for b in bars)
            if entry < first:
                # 调用方只取了 30 根日线；entry 更早时这个窗口覆盖不到建仓日，
                # 直接数会把 30 天当全部（min_holding_days>30 时错误锁仓）。
                # 补足到 min_holding_days 以上再数；仍覆盖不到才放弃闸门。
                limit = max(40, int(getattr(self.cfg, "min_holding_days", 0) or 0) + 10)
                bars = self.bridge.bar_source.get_bars(sym, limit=limit)
                if not bars:
                    return None
                first = min(b.timestamp.date().isoformat() for b in bars)
                if entry < first:
                    return None
            return sum(1 for b in bars
                       if entry <= b.timestamp.date().isoformat() < str(today)[:10])
        except Exception:                   # noqa: BLE001
            return None

    @staticmethod
    def _sell_exit_type(a: dict, px: float, risk_stop: Optional[float]) -> str:
        """卖出类型：优先 AI 显式字段；缺省按止损价/理由保守推断。"""
        from paper_trading.agent.mother_strategy import classify_exit_type

        return classify_exit_type(a, px, risk_stop)

    def _alloc_snapshot(self, nav_total: float) -> dict:
        from paper_trading.strategy.allocation import allocations_payload

        try:
            return allocations_payload(self._alloc_weights(),
                                       getattr(self.bridge, "alloc_book", None),
                                       nav_total)
        except Exception as exc:                # noqa: BLE001
            return {"enabled": bool(self._alloc_weights()), "available": False,
                    "reason": f"{type(exc).__name__}: {exc}"}

    def _is_mother(self) -> bool:
        """当前方案是否母项目价值策略（决定参考信号与买入闸门）。"""
        return str(getattr(self.bridge.scheme, "source", "")) == "mother"

    def _health_block(self) -> dict | None:
        """enforce 且健康 demote 时返回 payload；其他情况 None。

        `enforce` 是用户显式策略；健康不可用时**fail-open**（健康度是参考数据，
        不是安全门禁，不能因为基准源缺失就冻结买入），但上下文会显示 unavailable。
        """
        if str(getattr(self.cfg, "health_policy", "advisory")) != "enforce":
            return None
        try:
            from paper_trading.strategy.health import health_payload

            h = health_payload(self.bridge.account_db_path)
        except Exception:                   # noqa: BLE001 - 参考数据，不阻断交易
            return None
        return h if (h.get("available") and h.get("health") == "demote") else None

    def _apply_health_policy(self, ctx: dict) -> dict:
        """off=移除健康块；enforce=在上下文里标明本轮新买入会被拒。"""
        hp = str(getattr(self.cfg, "health_policy", "advisory"))
        if hp == "off":
            ctx.pop("strategy_health", None)
        elif hp == "enforce":
            sh = ctx.get("strategy_health") or {}
            if sh.get("health") == "demote":
                sh["enforce"] = True
                sh["note"] = ("enforce：本轮新买入将被拒绝（仅观察），"
                              "卖出/持有不受影响")
        return ctx

    def _alloc_weights(self) -> dict:
        """当前分配权重（空=未启用；桥接对象可能来自旧测试桩）。"""
        return dict(getattr(self.bridge, "allocations", {}) or {})

    def _alloc_guard(self, strategy: str, order_value: float, nav_total: float,
                     run_spent: dict) -> tuple[bool, str]:
        """统一买入额度入口：未配置分配=放行（旧行为）。"""
        from paper_trading.strategy.allocation import check_buy

        weights = self._alloc_weights()
        if not weights:
            return True, ""
        return check_buy(weights, self.bridge.alloc_book, strategy=strategy,
                         order_value=order_value, nav_total=nav_total,
                         run_spent=run_spent)

    def _filter_alloc_actions(self, actions: list, nav_total: float) -> tuple[list, list]:
        """计划阶段按额度裁剪新买入（卖出/持有原样保留）。

        顺序按模型原序；同轮多笔买入共享 `spent`，避免"每笔单独都不超、
        合起来超"的漏洞。被裁条目进 `actions_rejected`，不静默丢弃。
        """
        weights = self._alloc_weights()
        if not weights:
            return list(actions), []
        keep: list = []
        rejected: list = []
        spent: dict[str, float] = {}
        for a in actions:
            if not (isinstance(a, dict)
                    and str(a.get("action", "")).lower() == "buy"):
                keep.append(a)
                continue
            sym = str(a.get("symbol", ""))
            try:
                vol = int(a.get("volume") or 0)
                px = float(a.get("price") or 0.0)
            except (TypeError, ValueError):
                keep.append(a)          # 交给执行层按既有规则拒（保持单一职责）
                continue
            value = vol * px
            name = str(a.get("strategy") or "").strip()
            ok, why = self._alloc_guard(name, value, nav_total, spent)
            if not ok:
                rejected.append({**a, "reject_reason": f"资金分配：{why}"})
                continue
            spent[name] = spent.get(name, 0.0) + value
            keep.append(a)
        return keep, rejected

    def _mother_refs(self) -> tuple[dict[str, dict], Optional[str]]:
        """母筛选最新一轮的策略引用 -> ({code: refs}, asof)。"""
        from paper_trading.agent.mother_strategy import current_refs

        return current_refs()

    def _mother_block(self, sym: str, price: float) -> Optional[str]:
        """买入闸门：母策略视角下不合规就返回原因（非母方案恒 None）。"""
        if not self._is_mother():
            return None
        from paper_trading.agent.mother_strategy import buy_violation

        refs, asof = self._mother_refs()
        return buy_violation(sym, price, refs, asof=asof,
                             today=datetime.now().date().isoformat())

    def _mother_sell_block(self, sym: str, price: float, exit_type: str) -> Optional[str]:
        """卖出闸门：母策略视角下不合规就返回原因（非母方案恒 None）。"""
        if not self._is_mother():
            return None
        from paper_trading.agent.mother_strategy import sell_violation

        refs, asof = self._mother_refs()
        return sell_violation(
            sym, price, refs, exit_type=exit_type, asof=asof,
            today=datetime.now().date().isoformat())

    def _mother_avoid_sells(self, *, positions: dict, actions: list) -> list[dict]:
        """母方案：持仓 signal=AVOID 且动作里没有卖出的，补一条全量卖出。

        2026-11-19 用户口径："用母项目的策略"——AVOID 的持仓不能靠模型自愿离场。
        没有母分析时返回空（不凭猜测卖）；T+1 可用为 0 时也跳过（交给解冻后的下一轮）。
        """
        if not self._is_mother():
            return []
        refs, _ = self._mother_refs()
        have_sell = {str(a.get("symbol")) for a in (actions or [])
                     if isinstance(a, dict)
                     and str(a.get("action", "")).lower() == "sell"}
        out: list[dict] = []
        for sym, p in (positions or {}).items():
            if str(sym) in have_sell:
                continue
            r = refs.get(str(sym).zfill(6)) or {}
            if str(r.get("signal") or "").upper() != "AVOID":
                continue
            vol = int(getattr(p, "available_volume", 0) or 0)
            if vol <= 0:
                continue
            out.append({
                "action": "sell", "symbol": str(sym), "volume": vol,
                "reason": "母策略 AVOID：代码层强制离场",
                "basis": ["screening.ai_trade_strategy.signal"],
                "thesis": "母项目最新一轮分析为 AVOID，按母策略纪律离场",
                "risk_stop": None, "confidence": 100, "expected_hold_days": 0,
            })
        return out

    def _ref_text(self, all_bars: dict, symbols: list[str]) -> str:
        """参考信号：母方案用母策略（signal/区间/止损），其他方案用 MA。"""
        if self._is_mother():
            from paper_trading.agent.mother_strategy import ref_text

            refs, _ = self._mother_refs()
            return ref_text(refs, symbols)
        ref = self.bridge.strategy.generate_signals(all_bars)
        return "无" if not ref else "、".join(
            f"{s.symbol}{'买入' if s.direction.value == 1 else '卖出'}"
            f"{s.volume}股@{s.price:.2f}"
            for s in ref.values())

    def _cand_txt(self, candidates: Optional[list]) -> str:
        if not candidates:
            return ""
        from paper_trading.agent.prompts import CAND_TMPL

        lines = []
        for c in (candidates or [])[:20]:
            if not isinstance(c, dict):
                continue
            lines.append(
                f"{c.get('name', '')}({c.get('symbol', '')}) "
                f"score={c.get('score')} PE={c.get('pe')} "
                f"理由：{str(c.get('reason') or '')[:80]}")
        return CAND_TMPL.format(cand_lines="\n".join(lines)) if lines else ""

    def _picks_txt(self, picks: list[dict]) -> str:
        if not picks:
            return ""
        from paper_trading.agent.prompts import PICK_TMPL

        lines = [f"- {p.get('name') or p['symbol']}({p['symbol']})：{p.get('reason') or '（未给理由）'}"
                 for p in picks]
        return PICK_TMPL.format(pick_lines="\n".join(lines))

    def _pick_extra(self, symbols: list[str], candidates: Optional[list],
                    enable: bool = True) -> list[dict]:
        """AI 自主提名（pass1）：让它在全市场里点名想研究的股票。

        流程：LLM 提名 → 程序用母库全市场代码表解析/校验 → 只留合法 A 股。
        任何失败（LLM 坏 JSON / 库不可读 / 全不合法）都返回 []，绝不阻断决策。
        """
        from paper_trading.agent.prompts import PICK_SYSTEM, PICK_USER
        from paper_trading.integration import search_symbols
        from paper_trading.llm import LLMError
        from paper_trading.utils import get_logger

        logger = get_logger(__name__)
        if not (enable and self.cfg.picks_enabled):
            return []
        b = self.bridge
        try:
            cfg = b._llm_config()
            ctx = b.llm_context(max_ops=3, max_nav=2, closes_n=3)
            ctx = self._apply_health_policy(ctx)
            hold = ["无（空仓）"] if not ctx.get("positions") else [
                f"{p['stock']} {p['total']}股@{p['avg_cost']}" for p in ctx["positions"]]
            cand_lines = "\n".join(
                f"- {c.get('name')}({c.get('symbol')}) score={c.get('score')} "
                f"PE={c.get('pe')}" for c in (candidates or [])[:20]) or "（本次无程序候选）"
            prompt = PICK_USER.format(
                n=len(candidates or []), cand_lines=cand_lines,
                scheme=self._scheme_txt(), holdings="\n".join(hold),
                context=_json.dumps(ctx, ensure_ascii=False)[:3000],
                max_picks=self.cfg.picks_max)
            system = PICK_SYSTEM.format(max_picks=self.cfg.picks_max)
            raw = _ask_llm(cfg, prompt, system, self.cfg.llm_timeout,
                           self.cfg.llm_retries,
                           min(self.cfg.picks_max_tokens,
                               self.cfg.llm_max_tokens),
                           self.cfg.llm_thinking)
        except (LLMError, Exception) as e:   # noqa: BLE001 - 提名失败不阻断
            logger.warning(f"AI picks skipped: {type(e).__name__}: {e}")
            return []
        wanted = parse_picks(raw, self.cfg.picks_max)
        if not wanted:
            return []
        found = search_symbols([w["query"] for w in wanted],
                               local_names=b.data_db.get_stock_names())
        reason_by_q = {w["query"]: w.get("reason", "") for w in wanted}
        out: list[dict] = []
        for hit in found:
            if hit["symbol"] in symbols:
                continue
            rec = dict(hit)
            rec["reason"] = reason_by_q.get(hit.get("query", ""), "")
            out.append(rec)
        logger.info(f"AI picks resolved: {[(p['symbol'], p.get('name')) for p in out]}")
        return out

    def _enrich(self, symbols: list[str], candidates: Optional[list],
                enable: bool = True) -> tuple[list[str], list[dict]]:
        """候选池 + AI 提名 = 本轮决策范围；提名股票同步补数据。"""
        picks = self._pick_extra(symbols, candidates, enable)
        if not picks:
            return list(symbols), []
        merged = list(symbols) + [p["symbol"] for p in picks]
        try:
            self.bridge.sync_data([p["symbol"] for p in picks])
        except Exception:
            pass   # 补数据失败：决策阶段若无 K 线会被新鲜守卫拦下，安全
        return merged, picks

    def _decision_symbols(self, symbols: list[str]) -> list[str]:
        """本轮决策范围 = 传入池 ∪ 全部持仓（持仓即使退出筛选池也必须可见）。

        只把持仓写进上下文是不够的：旧实现执行时用 `symbols` 做白名单，
        池外持仓的卖出会被“不在股票池”拒绝。这里从入口统一并入，
        后续 prompt / 价格 / 白名单才与真实账户一致。
        """
        held = [p.symbol for p in self.bridge.broker.get_all_positions()]
        return list(dict.fromkeys([*(symbols or []), *held]))

    def _engine_min_ticket(self) -> float:
        """条件单/引擎共用的手续费地板（读 config，缺省 0 仅测试兜底）。"""
        try:
            from paper_trading.engine.config import load_engine_config

            cfg = load_engine_config(getattr(self.bridge, "config_path", "config.yaml"))
            return float(cfg.get("min_ticket_cny") or 0.0)
        except Exception:                      # noqa: BLE001 - 配置缺失不阻断决策
            return 0.0

    def _conditions_from_raw(self, raw: Optional[str],
                             pool: list[str],
                             holdings: Optional[list] = None,
                             prices: Optional[dict] = None
                             ) -> tuple[list[dict], list[dict]]:
        """从决策 JSON 里取 conditions，返回 (合法条目, 被拒原因)。

        坏输出/池外/金额越界/卖出无持仓 不能静默消失；原因要进
        ai:decide / ai:plan 流水。`holdings`=真实持仓代码（卖出条件只许挂持仓）。
        `prices`=现价表（条件尺度闸，见 parse_conditions_verbose）。
        """
        if not self.cfg.conditions_enabled:
            return [], []
        from paper_trading.engine.ai_conditions import parse_conditions_verbose

        try:
            return parse_conditions_verbose(
                raw, pool,
                max_conds=int(self.cfg.max_conditions),
                max_value=float(self.cfg.max_order_value),
                min_ticket=self._engine_min_ticket(),
                max_days=int(self.cfg.condition_max_days),
                holdings=holdings, prices=prices)
        except Exception as e:                # noqa: BLE001 - 条件单失败不阻断主决策
            return [], [{"why": f"解析异常：{type(e).__name__}: {e}"}]

    @staticmethod
    def _condition_price_hint(cond: dict) -> float:
        """条件单触发时的价格提示：价格型用 cond_value，其他类型返回 0。

        pct_* 的 cond_value 是百分比，绝不能当价格传给母策略区间校验；
        返回 0 表示“只校验 signal/数据完整性，价格留到触发时再校验”。
        """
        try:
            if str(cond.get("cond_type") or "").startswith("price_"):
                return float(cond.get("cond_value") or 0)
        except (TypeError, ValueError):
            pass
        return 0.0

    def _mother_cancel_buy_conditions(self, orders, refs: dict[str, dict],
                                      asof: Optional[str]) -> list[dict]:
        """母方案：撤销已挂但不再合规的买入条件（AVOID/HOLD/区间失效/数据缺失）。

        只在母方案生效。触发时的最后一道校验在 ConditionRunner；这里负责
        把计划阶段已经能判死的条件清掉，避免面板常亮“待触发”和次日误成交。
        """
        if not self._is_mother():
            return []
        from paper_trading.agent.mother_strategy import buy_violation

        today = datetime.now().date().isoformat()
        cancelled: list[dict] = []
        for d in orders.pending():
            if str(d.get("side") or "") != "buy":
                continue
            sym = str(d.get("symbol") or "")
            why = buy_violation(sym, self._condition_price_hint(d), refs,
                                asof=asof, today=today)
            if not why:
                continue
            if orders.cancel(int(d["id"]), why=f"母策略复核：{why}"):
                cancelled.append({"id": d["id"], "symbol": sym, "why": why})
        return cancelled

    def _arm_conditions(self, conditions: list, *, actions: Optional[list] = None,
                        dry_run: bool = False) -> dict:
        """校验并挂条件单；与直接动作/已有条件重复的条目跳过。

        这里不负责成交。真正的盘中触发由 ConditionRunner 每分钟完成，
        与规则引擎共用风控、费用和日内预算。

        母方案：买入条件与直接买入走同一道 `buy_violation` 闸；已挂买入
        条件在母信号转非 BUY/区间失效时先撤销（即使本批没有新条件）。
        """
        empty = {"created": [], "rejected": [], "skipped": [], "cancelled": []}
        if dry_run:
            return empty
        try:
            from paper_trading.engine.conditional import ConditionalOrders

            orders = ConditionalOrders(
                getattr(self.bridge, "account_db_path", "paper_account.db"))
            if self._is_mother():
                try:
                    refs, asof = self._mother_refs()
                except Exception:                       # noqa: BLE001 - 缺失就按空处理
                    refs, asof = {}, None
                cancelled = self._mother_cancel_buy_conditions(orders, refs, asof)
            else:
                refs, asof = {}, None
                cancelled = []
            if not conditions:
                return {**empty, "cancelled": cancelled}
            direct = {
                (str(a.get("symbol") or ""), str(a.get("action") or "").lower())
                for a in (actions or []) if isinstance(a, dict)
            }
            # 同一标的同方向只要已有 pending（不论触发价/人工或 AI），就不再叠一条：
            # 两条都触发会变成双倍下单，宁可少挂也不重复。
            seen = {
                (str(d.get("symbol") or ""), str(d.get("side") or ""))
                for d in orders.pending()
            }
            # 挂单时的持仓兜底：解析层已按计划时点校验过，但计划可能过夜、
            # 持仓可能已变（例：计划里的卖出条件标的根本不是持仓）。
            # 这里是最后一道闸，宁可拒掉也绝不挂一条必然失败的卖单。
            held_now = {str(p.symbol)
                        for p in self.bridge.broker.get_all_positions()}
            filtered: list[dict] = []
            skipped: list[dict] = []
            arm_rejected: list[dict] = []
            _health_block = self._health_block()
            _mother = self._is_mother()
            if _mother:
                from paper_trading.agent.mother_strategy import buy_violation
            # G2-6（2026-12-08）：买入条件也按“单笔买入上限”预裁，别等到
            # 盘中触发才被风控拒（夜间复核 179–182/186：value 15k/20k 超
            # NAV10% ≈9.3k，触发必拒，还会在面板留一串 rejected）。
            # value 型按上限**截断**（保留原值到 value_original）；
            # 显式 volume 型与直接动作同口径，超限直接拒，不改 AI 的股数。
            _sym_all = sorted({str(c.get("symbol") or "") for c in conditions
                               if isinstance(c, dict)}
                              | {str(p.symbol) for p in
                                 self.bridge.broker.get_all_positions()})
            try:
                _buy_cap = self._prompt_order_cap(_sym_all)
            except Exception:               # noqa: BLE001 - 取不到不阻断挂单
                _buy_cap = 0.0
            for c in conditions:
                if not isinstance(c, dict):
                    continue
                sym = str(c.get("symbol") or "")
                side = str(c.get("side") or "")
                if side == "buy" and _buy_cap > 0:
                    try:
                        _vol = int(c.get("volume") or 0)
                        _cval = float(c.get("cond_value") or 0)
                    except (TypeError, ValueError):
                        _vol, _cval = 0, 0.0
                    _val = float(c.get("value") or 0)
                    if _vol > 0 and _cval > 0 and _vol * _cval > _buy_cap:
                        arm_rejected.append(
                            {"id": 0, "symbol": sym,
                             "why": (f"买入金额 {_vol * _cval:.0f} 超单笔上限"
                                     f"{_buy_cap:.0f}（不挂条件）")})
                        continue
                    if _vol == 0 and _val > _buy_cap:
                        c = {**c, "value": _buy_cap,
                             "value_original": _val}
                if side == "buy" and _mother:
                    # 母方案：买入条件与直接买入同一道闸（2026-12-13 母侧审计）。
                    # 价格型用触发价；pct_* 用 0（只校验 signal/数据，价格留到触发）。
                    why = buy_violation(
                        sym, self._condition_price_hint(c), refs, asof=asof,
                        today=datetime.now().date().isoformat())
                    if why:
                        arm_rejected.append(
                            {"id": 0, "symbol": sym,
                             "why": f"母策略：{why}（不挂买入条件）"})
                        continue
                if side == "buy" and not self._is_rebalance_day(
                        datetime.now().date().isoformat()):
                    arm_rejected.append(
                        {"id": 0, "symbol": sym,
                         "why": "非周频调仓日（常规买入条件只在调仓日挂）"})
                    continue
                if side == "buy" and _health_block:
                    arm_rejected.append(
                        {"id": 0, "symbol": sym,
                         "why": "策略健康降级（health_policy=enforce，不挂买入条件）"})
                    continue
                if side == "sell" and sym not in held_now:
                    arm_rejected.append(
                        {"id": 0, "symbol": sym,
                         "why": "卖出条件必须对应真实持仓（挂单时无持仓，未挂）"})
                    continue
                if (sym, side) in direct:
                    skipped.append({"symbol": sym, "side": side,
                                    "why": "与直接动作重复，避免双重下单"})
                    continue
                if side == "buy" and (sym, "sell") in direct:
                    # 计划自相矛盾（2026-11-23 计划 #28）：同一批里计划卖 000426，
                    # 却又挂"跌到 18.5 买 000426"的条件单。当日卖单被上限丢掉后
                    # 买单照常触发，方向和计划完全相反。离场优先必须前置到挂单时。
                    arm_rejected.append(
                        {"id": 0, "symbol": sym,
                         "why": "与同批卖出动作冲突（离场优先，不挂买入条件）"})
                    continue
                if (sym, side) in seen:
                    skipped.append({"symbol": sym, "side": side,
                                    "why": "同方向条件单已存在，避免双重下单"})
                    continue
                seen.add((sym, side))
                filtered.append(c)
            res = orders.create_many(filtered, min_ticket=self._engine_min_ticket())
            res["rejected"] = list(res.get("rejected") or []) + arm_rejected
            res["n_rejected"] = len(res["rejected"])
            res["skipped"] = skipped
            res["cancelled"] = cancelled
            return res
        except Exception as e:                # noqa: BLE001 - 条件单故障不能回滚已成交动作
            return {**empty, "error": f"{type(e).__name__}: {e}"}

    def review_conditions(self, symbols: list[str], *, event_txt: str = "",
                          dry_run: bool = False,
                          max_conds: Optional[int] = None) -> dict:
        """事件驱动复盘：只让 AI 产出/更新条件单，不直接下单。

        与每日决策共用同一套 prompt 校验和条件单仓库；盘中触发仍由引擎完成。
        这样异动时 AI 可以介入，但不会变成逐笔 LLM 调用。
        """
        from paper_trading.data import realtime as rt
        from paper_trading.engine.ai_conditions import (build_prompt,
                                                         parse_conditions_verbose)

        b = self.bridge
        pool = self._decision_symbols(symbols)[:20]
        if not pool:
            return {"ok": False, "error": "无股票池/持仓，无法复盘"}
        try:
            quotes = rt.get_quotes(pool, force=True) or {}
        except Exception:                      # noqa: BLE001 - 无实时价时仍可用收盘上下文
            quotes = {}
        ctx = b.llm_context(max_ops=3, max_nav=2, closes_n=3, symbols=pool)
        ctx = self._apply_health_policy(ctx)
        min_ticket = self._engine_min_ticket()
        max_value = float(self.cfg.max_order_value)
        sys_p, user_p = build_prompt(
            pool, quotes, ctx.get("positions", []), self._scheme_txt(),
            str(ctx.get("account", {}).get("data_asof") or ""),
            max_conds=int(max_conds or self.cfg.event_max_conditions),
            max_days=int(self.cfg.condition_max_days), event_txt=event_txt,
            min_ticket=min_ticket, max_value=max_value)
        from paper_trading.llm import LLMError

        try:
            raw = _ask_llm(b._llm_config(), user_p, sys_p,
                           self.cfg.llm_timeout, self.cfg.llm_retries,
                           self.cfg.llm_max_tokens, self.cfg.llm_thinking)
        except LLMError as e:
            b.broker.log_operation("ai:review", {"pool": pool, "event": event_txt[:300]},
                                   False, {"error": str(e)}, None, None)
            return {"ok": False, "error": str(e), "pool": pool}
        conds, parse_rejected = parse_conditions_verbose(
            raw, pool, max_conds=int(max_conds or self.cfg.event_max_conditions),
            max_value=max_value, min_ticket=min_ticket,
            max_days=int(self.cfg.condition_max_days),
            holdings=[p.symbol for p in b.broker.get_all_positions()],
            prices={s: float(q.get("price") or 0.0)
                    for s, q in quotes.items() if isinstance(q, dict)})
        res = self._arm_conditions(conds, dry_run=dry_run)
        b.broker.log_operation(
            "ai:review", {"pool": pool, "event": event_txt[:300],
                          "dry_run": bool(dry_run)}, True,
            {"parsed": len(conds), "parse_rejected": parse_rejected,
             **res, "raw": str(raw or "")[:800]}, None, None)
        return {"ok": True, "pool": pool, "parsed": len(conds),
                "parse_rejected": parse_rejected, **res,
                "raw": str(raw or "")[:600]}

    def _snapshot_close_nav(self, symbols: list[str],
                            day: Optional[str] = None) -> None:
        """收盘后记一条 NAV（每天一次）：NAV 序列不留空洞。

        只在运行时收盘计划窗口调用（此时最新日线已定稿，是收盘口径）。
        用 op_log 的 ``nav:close`` 标记保证幂等；快照失败只告警、不阻断计划。
        背景：nav_history 此前只在有交易/决策时才写，没有交易的交易日
        整天没有一行，逐日收益与回撤基线会因此失真。
        """
        from paper_trading.utils import get_logger

        logger = get_logger(__name__)
        b = self.bridge
        day = day or today_str()
        try:
            # Q7-D1（2026-11-12）：统一判据——nav_history 当天有行（旧线看不见
            # rq-nav ⇒ 曾同日两行）。与 ledger.record_close_nav 共用同一判据。
            if b.broker.has_nav_for_day(day):
                return
            # D3（2026-11-16）：价格必须与 rq 侧同尺——**当日 raw 收盘**，
            # 当日 raw 未入库就整笔跳过（等 20:50 `rq nav-close` 用定稿价补写）。
            # 旧实现拿 bar_source "最新一根"（不限日期）⇒ 11-16 计划窗口 16:35
            # 给 5/6 持仓用了 11-13 的价（NAV 高估 2,120 元），且当时 raw
            # 定稿(20:40)未到，写了也无法复算——这正是 nav 值断言缺失放过的洞。
            from paper_trading.integration.rq_engine import ledger as _ld

            held = [p.symbol for p in b.broker.get_all_positions() if p.total_volume]
            raw = _ld.close_prices(b.data_db, held, day)
            prices: dict[str, float] = {}
            for s in held:
                key = s if s in raw else str(s).zfill(6)
                if key not in raw:
                    continue
                bars = b.data_db.get_raw_bars(
                    key, start=f"{day}T00:00:00", end=f"{day}T23:59:59", limit=1)
                if bars:
                    prices[key] = raw[key]
            want = {str(s).zfill(6) for s in held}
            if set(prices) != want:
                miss = sorted(want - set(prices))
                logger.info(f"close nav {day} skipped：当日 raw 未入库 {miss[:5]}"
                            f"（等 20:50 nav-close 用定稿价补写）")
                return
            snap = b.portfolio.record_nav(prices)
            b.broker.log_operation("nav:close", {"symbols": len(symbols)}, True,
                                   {"date": day, "nav": round(snap.total_value, 2)},
                                   snap.cash, snap.total_value)
        except Exception as e:      # noqa: BLE001 - 快照失败不能拖垮计划
            logger.warning(f"close nav snapshot failed: {e}")

    def _plan(self, symbols: list[str], candidates: Optional[list] = None,
              pool_source: str = "config",
              slot: Optional[str] = None, *,
              require_today: bool = False, force: bool = False,
              now_dt: Optional[datetime] = None) -> dict:
        """休盘做计划：基于最新已收盘定稿数据问 LLM，存待执行，不碰账本。

        `require_today=True` 是运行时专用：行情未更新到今天就不问模型，
        下个 tick 重试；`force=True` 允许人工覆盖已有计划/定稿检查。
        """
        from paper_trading.utils import get_logger

        logger = get_logger(__name__)
        b = self.bridge
        base_now = now_dt or datetime.now()
        now = base_now.isoformat()

        try:
            _holidays = b.broker._holidays()
        except Exception:                      # noqa: BLE001 - 日历不可用按周末跳过
            _holidays = set()
        plan_date = next_trading_day(base_now, _holidays).isoformat()
        if not calendar_covers(plan_date):
            return {"ok": False,
                    "error": (f"交易日历未覆盖 {plan_date}（缓存 max_date），"
                              "先运行 calendar sync；未覆盖日不做计划"),
                    "timestamp": now, "symbols": symbols}
        if not force:
            existing = b.broker.get_pending_plan(plan_date)
            if existing:
                logger.info(f"AI plan already exists for {plan_date}, skip")
                # 计划已存在也要补记当日收盘 NAV：快照可能在上一次 tick 失败，
                # 或计划由别的入口写入，否则早退会让 NAV 序列整天留空洞。
                # 数据已在计划生成时定稿过，这里直接用最新收盘价即可。
                if require_today:
                    self._snapshot_close_nav(
                        self._decision_symbols(symbols),
                        base_now.date().isoformat())
                return {"ok": True, "skipped": "plan-exists",
                        "plan_id": existing.get("id"), "plan_date": plan_date,
                        "timestamp": now, "symbols": symbols}

        if not force:
            until = _backoff_until(base_now)
            if until:
                logger.info("AI plan skipped: LLM backoff until %s",
                            until.strftime("%H:%M"))
                return {"ok": True, "skipped": "llm-backoff",
                        "until": until.isoformat(timespec="minutes"),
                        "plan_date": plan_date, "timestamp": now,
                        "symbols": symbols}

        # 持仓即使不在本轮筛选池，也必须在 AI 决策范围内（否则无法卖）。
        symbols = self._decision_symbols(symbols)
        b.sync_data(symbols)
        symbols, picks = self._enrich(symbols, candidates)
        all_bars: dict[str, list] = {}
        for sym in symbols:
            bars = b.bar_source.get_bars(sym, limit=30)
            if bars:
                all_bars[sym] = bars
        if not all_bars:
            return {"ok": False, "error": "无历史数据，无法做计划", "timestamp": now}
        holdings = [p.symbol for p in b.broker.get_all_positions()]
        fresh = freshness_of(all_bars, symbols, holdings,
                             base_now.date().isoformat())
        asof = max((bars[-1].timestamp.date().isoformat()
                    for bars in all_bars.values() if bars), default=None)
        if require_today and not force:
            if fresh["holdings_stale"] or fresh["coverage"] < FRESH_COVERAGE_MIN:
                logger.warning(
                    "AI plan skipped: freshness %s/%s (holdings stale %s)",
                    fresh["fresh"], fresh["total"], fresh["holdings_stale"])
                try:
                    b.broker.log_operation(
                        "ai:plan",
                        {"symbols": symbols, "asof": asof,
                         "freshness": fresh, "plan_date": plan_date,
                         "pool_source": pool_source},
                        True,
                        {"skipped": "no-fresh-data", "freshness": fresh},
                        None, None)
                except Exception:               # noqa: BLE001 - 审计不挡返回
                    pass
                return {"ok": True, "skipped": "no-fresh-data", "asof": asof,
                        "freshness": fresh, "plan_date": plan_date,
                        "timestamp": now, "symbols": symbols}
            stale_cand = set(fresh["stale"]) - set(holdings)
            if stale_cand:
                # 覆盖率过线但部分候选陈旧：把它们剔出 prompt，不让 LLM 看旧价
                symbols = [s for s in symbols if s not in stale_cand]
                all_bars = {k: v for k, v in all_bars.items() if k in symbols}
                fresh["dropped"] = sorted(stale_cand)
        # 只有运行时收盘计划窗口（require_today 且数据已定稿到今天）才记收盘
        # NAV：无交易的交易日也要有一行，否则逐日收益/回撤基线出现空洞。
        if require_today:
            self._snapshot_close_nav(symbols, base_now.date().isoformat())

        ref_txt = self._ref_text(all_bars, symbols)
        ctx = b.llm_context(max_ops=10, max_nav=3, closes_n=10, symbols=symbols)
        ctx = self._apply_health_policy(ctx)
        # 2026-12-19 Issue #21：让模型看到明确的日期锚点与当日真实成交/额度事实，
        # 不再把昨日买入说成“今日已买入”，也不臆测“已用买入额度”。
        today_iso = base_now.date().isoformat()
        fills_today: list[dict] = []
        orders_today: list[dict] = []
        try:
            for f in b.broker.get_fill_history(limit=100):
                if str(f.get("timestamp") or "")[:10] == today_iso:
                    fills_today.append(f)
            for o in b.broker.get_order_history(limit=50):
                if str(o.get("created_at") or o.get("filled_at") or "")[:10] == today_iso:
                    orders_today.append(o)
        except Exception:                  # noqa: BLE001 - 历史读失败按空，防阻断
            fills_today, orders_today = [], []
        buys_today = [f for f in fills_today
                      if int(f.get("direction") or 0) == 1]
        sells_today = [f for f in fills_today
                       if int(f.get("direction") or 0) == -1]

        def _sym6(x) -> str:
            t = str(x or "").strip()
            return t[:6].zfill(6) if t[:6].isdigit() else t

        ctx["time_anchor"] = {
            "today": today_iso,
            "generated_at": base_now.isoformat(timespec="seconds"),
            "data_asof": asof,
            "plan_date": plan_date,
            "note": ("理由里的‘今日/今天’只指 today（生成日）；plan_date 是"
                     "计划执行日；不得把历史成交说成今日成交。"),
        }
        ctx["today_activity"] = {
            "date": today_iso,
            "buy_fills": len(buys_today),
            "sell_fills": len(sells_today),
            "buy_fill_symbols": sorted({_sym6(f.get("symbol")) for f in buys_today}),
            "sell_fill_symbols": sorted({_sym6(f.get("symbol")) for f in sells_today}),
            "orders_today": [
                {"symbol": _sym6(o.get("symbol")), "direction": o.get("direction"),
                 "status": o.get("status"),
                 "time": o.get("created_at") or o.get("filled_at")}
                for o in orders_today[-20:]],
            "note": ("真实成交/委托事实；无记录就是 0，禁止臆测‘已用买入额度/"
                     "单日上限已满’。"),
        }
        ctx["execution_limits"] = {
            "max_orders_per_run": int(self.cfg.max_orders_per_run),
            "max_order_value": int(self._prompt_order_cap(symbols)),
            "note": ("单轮买入额度以本字段为准；卖出/清仓不占买入额度。"),
        }
        prompt = USER_TMPL.format(
            pool="、".join(symbols),
            max_orders=self.cfg.max_orders_per_run,
            max_order_value=int(self._prompt_order_cap(symbols)),
            candidates=self._cand_txt(candidates)
            + ("\n" + self._picks_txt(picks) if picks else ""),
            signals=ref_txt,
            scheme=self._scheme_txt(),
            context=_json.dumps(ctx, ensure_ascii=False))
        system = (TRADER_SYSTEM.format(
            max_order_value=int(self._prompt_order_cap(symbols)),
            max_orders=self.cfg.max_orders_per_run,
            max_conditions=int(self.cfg.max_conditions),
            condition_max_days=int(self.cfg.condition_max_days),
            min_ticket=int(self._engine_min_ticket()))
            + f"\n注意：当前为休盘，最新定稿数据截至 {asof}；"
              f"候选池当日覆盖 {fresh['fresh']}/{fresh['total']}。"
              "你的决策将在下一个开盘执行。"
              f"\n时间与额度口径：生成日 today={today_iso}，数据定稿日 asof={asof}，"
              f"计划执行日 plan_date={plan_date}。理由/摘要里的“今日/今天”只能指"
              f"生成日 {today_iso}；历史成交不得说成今日成交。"
              f"当日实际成交：买入 {len(buys_today)} 笔 / 卖出 {len(sells_today)} 笔；"
              f"单轮买入上限 max_orders_per_run={self.cfg.max_orders_per_run}"
              "（卖出/清仓不占买入额度）。不得编造已用额度/笔数上限；"
              "母信号 BUY 且现价在区间内不得用额度/主观理由卖出或跳过。")
        if getattr(self.cfg, "rebalance_enabled", False):
            if self._is_rebalance_day(plan_date):
                system += (f"\n调仓节奏：计划执行日 {plan_date} 是本周调仓日"
                           "（每周仅此一次常规买入/换股）。可以输出常规买卖；"
                           "买入持有目标 10–30 个交易日。")
            else:
                system += (f"\n调仓节奏：计划执行日 {plan_date} 不是本周调仓日。"
                           "只允许 hold 和止损/止盈/论点破坏卖出；"
                           "不得新开仓、换股或挂买入条件。")
        else:
            system += ("\n节奏建议（非强制）：立项口径偏好低频/周频、持有 "
                       "10–30 个交易日；你可以根据机会自主决定节奏，框架不做强制。")
        if self._is_mother():
            system += MOTHER_RULES
        from paper_trading.llm import LLMError

        try:
            cfg = b._llm_config()
            raw = _ask_llm(cfg, prompt, system,
                           self.cfg.llm_timeout, self.cfg.llm_retries,
                           self.cfg.llm_max_tokens, self.cfg.llm_thinking)
        except LLMError as e:
            until = _set_backoff(base_now, str(e))
            logger.warning("AI plan failed: %s（退避至 %s）", e,
                           until.strftime("%H:%M"))
            b.broker.log_operation("ai:plan", {"symbols": symbols, "pool_source": pool_source}, False,
                                   {"error": str(e)}, None, None)
            return {"ok": False, "error": str(e),
                    "backoff_until": until.isoformat(timespec="minutes"),
                    "timestamp": now}
        plan = _extract_json(raw or "")
        actions = (plan or {}).get("actions", []) if isinstance(plan, dict) else []
        if not isinstance(actions, list):
            return {"ok": False, "error": "LLM 输出非 JSON 计划，已作废",
                    "timestamp": now, "symbols": symbols}
        # AI 常把 symbol 写成“融捷股份(002192)”；统一抽成 6 位代码，否则
        # 持仓匹配/行情闸/执行都会把它当未知标的（12-07 计划 #37 实测）。
        from paper_trading.utils.markets import ai_symbol
        for a in actions:
            if isinstance(a, dict):
                a["symbol"] = ai_symbol(a.get("symbol"))
        summary = str((plan or {}).get("summary", ""))[:200]
        held_syms = [p.symbol for p in b.broker.get_all_positions()]
        # 条件尺度闸用定稿收盘价（与 AI 看到的 recent_closes 同源同口径）
        plan_prices = {s: float(v[-1].close)
                       for s, v in all_bars.items() if v}
        conditions, conditions_rejected = self._conditions_from_raw(
            raw, symbols, holdings=held_syms, prices=plan_prices)
        for c in conditions:
            if isinstance(c, dict):
                c["symbol"] = ai_symbol(c.get("symbol"))
        # 计划基准价：买/卖动作一律回填定稿收盘价（prompt 约定 null=最新收盘）。
        # 不采信 LLM 自报价格；带 price_source 的基准价才允许在执行缺价时兜底。
        for a in actions:
            if not isinstance(a, dict):
                continue
            if str(a.get("action", "")).lower() not in ("buy", "sell"):
                continue
            bars = all_bars.get(str(a.get("symbol", ""))) or []
            if not bars:
                continue
            try:
                a["price"] = round(float(bars[-1].close), 2)
                a["price_source"] = "last_close"
            except (TypeError, ValueError):
                continue
        # 母策略整备（2026-11-19）：违规买入进 actions_rejected；AVOID 持仓的 hold
        # 换成全量卖出。执行层还有闸门兜底，这里保证"计划本身自洽"。
        actions_rejected: list = []
        if self._is_mother():
            from paper_trading.agent.mother_strategy import clean_mother_actions

            refs, ref_asof = self._mother_refs()
            available = {p.symbol: int(getattr(p, "available_volume", 0) or 0)
                         for p in b.broker.get_all_positions()}
            actions, actions_rejected, forced = clean_mother_actions(
                actions, refs, asof=ref_asof,
                today=base_now.date().isoformat(), available=available,
                max_orders=int(self.cfg.max_orders_per_run),
                prices=plan_prices)
            if forced:
                summary = (summary + "；母策略 AVOID 强制卖出：" + "、".join(forced))[:200]
            if actions_rejected:
                _rej = "、".join(
                    f"{a.get('symbol')}（{str(a.get('reject_reason'))[:20]}）"
                    for a in actions_rejected[:3])
                summary = (summary + "；未执行：" + _rej)[:200]
        # 用户显式 health_policy=enforce：计划阶段就不把新买入写进去（卖出/持有保留）
        if self._health_block():
            _keep, _rej = [], []
            for a in actions:
                if isinstance(a, dict) and str(a.get("action", "")).lower() == "buy":
                    _rej.append({**a, "reject_reason":
                                 "策略健康降级（health_policy=enforce）"})
                else:
                    _keep.append(a)
            actions = _keep
            if _rej:
                actions_rejected.extend(_rej)
                summary = (summary + "；健康降级未执行买入："
                           + "、".join(str(a.get("symbol")) for a in _rej[:3]))[:200]
        # 多策略资金分配：计划阶段按额度裁新买入（空配置=零行为变化）
        actions, _alloc_rej = self._filter_alloc_actions(
            actions, float(b.get_status().get("total_value") or 0.0))
        if _alloc_rej:
            actions_rejected.extend(_alloc_rej)
            summary = (summary + "；额度不足未执行买入："
                       + "、".join(str(a.get("symbol")) for a in _alloc_rej[:3]))[:200]
        # 计划阶段摘要一致性（issue #11 同类）：摘要说买/卖的代码必须真有
        # 同方向 action；否则用确定性摘要，避免“摘要说买、执行却 hold”。
        _pissues = plan_summary_issues(summary, actions)
        _cissues = plan_claim_issues(summary, actions, buys_today=len(buys_today))
        _summary_meta = {"source": "llm", "issues": [],
                         "claim_issues": _cissues, "original": summary[:200],
                         "today_activity": ctx.get("today_activity")}
        if _pissues:
            logger.warning("AI plan summary mismatch，降级确定性摘要：%s", _pissues)
            summary = deterministic_plan_summary(actions)
            _summary_meta = {"source": "deterministic", "issues": _pissues,
                             "claim_issues": _cissues,
                             "original": _summary_meta["original"],
                             "today_activity": ctx.get("today_activity")}
        if _cissues:
            logger.warning("AI plan 事实断言不符：%s", _cissues)
            summary = (summary + "；事实校验：" + _cissues[0][:70])[:200]
        # 计划是给"下一个交易日开盘"用的；plan_date 已在问模型前算好。
        pid = b.broker.save_plan(plan_date, symbols,
                                 {"actions": actions, "summary": summary,
                                  "summary_meta": _summary_meta,
                                  "actions_rejected": actions_rejected, "asof": asof,
                                  "freshness": fresh,
                                  "strategy_health": ctx.get("strategy_health"),
                                  "strategy_allocations": ctx.get("strategy_allocations"),
                                  "conditions": conditions,
                                  "conditions_rejected": conditions_rejected,
                                  "pool_source": pool_source,
                                  "picks": [{k: p.get(k) for k in ("symbol", "name", "reason")}
                                            for p in picks]})
        b.broker.log_operation("ai:plan", {"symbols": symbols, "asof": asof,
                                           "freshness": fresh,
                                           "plan_date": plan_date,
                                           "pool_source": pool_source,
                                           "n_picks": len(picks),
                                           "n_conditions": len(conditions),
                                           "n_conditions_rejected": len(conditions_rejected),
                                           **({"slot": slot} if slot else {})}, True,
                               {"plan_id": pid, "summary": summary,
                                "summary_meta": _summary_meta,
                                "freshness": fresh,
                                "n_actions": len(actions),
                                "n_conditions": len(conditions),
                                "n_conditions_rejected": len(conditions_rejected),
                                "conditions_rejected": conditions_rejected,
                                "picks": [{"symbol": p["symbol"],
                                           "name": p.get("name", "")} for p in picks],
                                "raw": str(raw or "")[:1500]}, None, None)
        logger.info(f"AI plan saved id={pid} for={plan_date} asof={asof}")
        _clear_backoff()
        return {"ok": True, "mode": "plan", "plan_id": pid, "plan_date": plan_date,
                "asof": asof, "freshness": fresh, "timestamp": now, "symbols": symbols,
                "pool_source": pool_source, "actions": actions,
                "conditions": conditions,
                "conditions_rejected": conditions_rejected,
                "summary": summary}

    def tick(self, symbols: list[str], candidates: Optional[list] = None,
             pool_source: str = "config", force: bool = False,
             sched_root=None, now: Optional[datetime] = None) -> dict:
        """权威运行时 tick（cron 调这个，不再读 strategy.local.yaml 队列）。

        - 09:30–10:00：有当天计划就执行；没有就空跑，不临时问模型。
        - 16:30–20:30：行情已定稿到今天才做下一交易日计划；未定稿下个 tick 重试。
        - 其他时间/休市：静默跳过，不写 `ai:decide` 噪音流水。
        - `force` 仅供人工排障：可越过窗口，但仍拒绝休市日。
        """
        from paper_trading.utils import get_logger

        logger = get_logger(__name__)
        b = self.bridge
        t = now or datetime.now()
        today = t.date().isoformat()
        if not is_trading_day(t):
            return {"ok": True, "skipped": "not-trading-day",
                    "timestamp": t.isoformat(), "symbols": symbols}
        if not calendar_covers(t.date()):
            # 日历缓存覆盖不到（如 2027 源未发布）：宁可停一天，也不能
            # 把未知节假日当交易日执行计划/触发引擎。
            return {"ok": True, "skipped": "calendar-horizon",
                    "timestamp": t.isoformat(), "symbols": symbols}
        pending = b.broker.get_pending_plan(today)
        action = due_action(t, pending_plan=bool(pending), force=force)
        # 心跳在 tick 入口统一 touch（2026-11-13）：此前只有完整 decide 才 touch，
        # 早退分支（outside-runtime-window/no-fresh-data/min-interval/…）全都不写
        # ⇒ cron 每 5 分钟都在跑、心跳却停在数小时前，看门狗报"应跳未跳"（Q11
        # 的姊妹缺陷：daily-check 2026-11-13 红的正是它）。
        try:
            from paper_trading.utils import heartbeat as _hb

            _hb.touch("agent", ok=True, detail=f"tick action={action}")
        except Exception:                       # noqa: BLE001 - 心跳不拖垮决策链
            pass
        if action == "execute_plan":
            logger.info(f"Runtime open execution: plan {pending['id']}")
            res = self.run(symbols, candidates=candidates,
                           pool_source=pool_source, execute_only=True,
                           now=t)
            res["runtime_action"] = "open_exec"
            return res
        if action == "plan":
            logger.info("Runtime after-close planning window")
            res = self._plan(symbols, candidates=candidates,
                             pool_source=pool_source, require_today=True,
                             force=force, now_dt=t)
            res["runtime_action"] = "plan"
            return res
        if (force or in_open_exec_window(t)) and not pending:
            return {"ok": True, "skipped": "no-pending-plan",
                    "timestamp": t.isoformat(), "symbols": symbols}
        return {"ok": True, "skipped": "outside-runtime-window",
                "timestamp": t.isoformat(), "symbols": symbols}

    def run(self, symbols: list[str], dry_run: bool = False,
            force: bool = False, plan_only: bool = False,
            candidates: Optional[list] = None,
            pool_source: str = "config",
            ignore_schedule: bool = False,
            sched_root=None,
            slot: Optional[str] = None,
            execute_only: bool = False,
            now: Optional[datetime] = None) -> dict:
        """三态：plan_only 只做计划；execute_only 只执行待执行计划；默认现决现执。

        旧 `ignore_schedule/sched_root` 参数保留只为 CLI 兼容，已不参与任何闸门。
        手动 run 不再被 strategy.local.yaml 的旧队列拦住；`execute_only` 给开盘
        tick 使用，没有当天计划时静默返回，不会临时问模型。

        `now` 只给测试/补跑注入时钟：tick 判定用注入时刻后，内部执行也必须用
        同一时刻，否则“窗口判定”和“计划日/日亏基线”会落在不同日期。
        """
        from paper_trading.utils import get_logger

        logger = get_logger(__name__)
        b = self.bridge
        base_now = now or datetime.now()
        now_iso = base_now.isoformat()
        today_iso = base_now.date().isoformat()
        mode = "dry" if dry_run else "live"

        if plan_only:
            return self._plan(symbols, candidates=candidates,
                              pool_source=pool_source, force=force,
                              now_dt=base_now)

        # 0. 待执行计划优先；手动 run 也可执行（不再看旧队列）。
        pending = None
        if not dry_run:
            pending = b.broker.get_executable_plan(today_iso)
        if execute_only and not pending:
            return {"ok": True, "skipped": "no-pending-plan",
                    "timestamp": now_iso, "symbols": symbols}
        # 现决现执的每日幂等：有计划可执行时不拦（计划本身是当天的决定）。
        if (not execute_only and not dry_run and not force and not pending
                and self._live_runs_today(today_iso)):
            logger.warning("AI already decided today, skip (idempotency)")
            b.broker.log_operation("ai:decide", {"symbols": symbols, "mode": mode},
                                   True, {"skipped": "already-decided"}, None, None)
            return {"ok": True, "skipped": "already-decided", "timestamp": now_iso,
                    "symbols": symbols}
        _slot_s: Optional[str] = slot

        # 1. 同步行情（与 run 同一口径）；持仓并入决策范围，池外持仓才卖得掉。
        symbols = self._decision_symbols(symbols)
        b.sync_data(symbols)

        # 2. 取数（执行计划不需要新鲜 K 线：计划本就是基于定稿数据做的）
        all_bars: dict[str, list] = {}
        for sym in symbols:
            bars = b.bar_source.get_bars(sym, limit=30)
            if bars:
                all_bars[sym] = bars
        # 计价用全口径（run 标的 ∪ 持仓），持仓按 0 算会误触发熔断
        latest = b.price_map(symbols)

        # 3. T+1 解冻（dry-run 不碰账本）
        if not dry_run:
            b.broker.unfreeze_t1()

        # 4. 风控基线：峰值/回撤熔断 + 日亏熔断
        cash = b.broker.get_cash()
        positions = {p.symbol: p for p in b.broker.get_all_positions()}
        nav = b.broker.get_nav(latest)
        b.risk.update_peak(nav.total_value)
        halted, dd = b.risk.check_drawdown(nav.total_value)
        dl_halt, dl = b.risk.check_daily_loss(
            nav.total_value, today_iso, halt_pct=self.cfg.daily_loss_halt_pct)
        # 亏损型熔断只停买入，不能把止损/清仓仓锁死（2026-12-06 审计）。
        # 有 pending 计划时走 sell-only；没有计划时才真正跳过本轮。
        buy_block_reason = ""
        if halted:
            buy_block_reason = f"回撤熔断 {dd:.2%}"
        elif dl_halt:
            buy_block_reason = f"日亏熔断 {dl:.2%}"
        if buy_block_reason:
            logger.error("%s，仅允许卖出", buy_block_reason)
            b.broker.log_operation(
                "ai:decide", {"symbols": symbols, "mode": mode}, True,
                {"skipped": "buy-halt-sell-only", "reason": buy_block_reason,
                 "drawdown": round(dd, 4), "daily_loss": round(dl, 4)},
                None, None)

        # 4.5 待执行计划优先（计划基于定稿数据，不受新鲜守卫限制）。
        #     pending 在第 0 步已经取好；dry-run 不消费计划。
        if not dry_run and pending:
            logger.info(f"Executing pending AI plan {pending['id']}"
                        + (f"（sell-only：{buy_block_reason}）"
                           if buy_block_reason else ""))
            return self._execute_plan(
                pending, all_bars, latest, slot=_slot_s,
                exec_day=today_iso, now_iso=now_iso,
                buy_block_reason=buy_block_reason)
        if buy_block_reason:
            return {"ok": False, "error": buy_block_reason, "timestamp": now_iso,
                    "skipped": "buy-halt-sell-only"}
        if execute_only:
            return {"ok": True, "skipped": "no-pending-plan",
                    "timestamp": now_iso, "symbols": symbols}

        # 4.6 无新鲜数据守卫（只拦现决现执：节假日/源未更新时不问 LLM）
        #     T96：不再用 any/max 只看一只；按覆盖率 + 持仓逐只判。
        today = base_now.date()
        fresh = freshness_of(all_bars, symbols, list(positions), today.isoformat())
        if fresh["holdings_stale"] or fresh["coverage"] < FRESH_COVERAGE_MIN:
            logger.warning(
                "No fresh bars (fresh %s/%s, holdings stale %s), AI skips",
                fresh["fresh"], fresh["total"], fresh["holdings_stale"])
            b.broker.log_operation("ai:decide", {"symbols": symbols, "mode": mode,
                                                 "freshness": fresh},
                                   True, {"skipped": "no-fresh-bars",
                                          "latest": fresh["oldest"],
                                          "freshness": fresh}, None, None)
            return {"ok": True, "skipped": "no-fresh-bars",
                    "latest": fresh["oldest"], "freshness": fresh,
                    "timestamp": now_iso, "symbols": symbols}
        stale_cand = set(fresh["stale"]) - set(positions)
        if stale_cand:
            symbols = [s for s in symbols if s not in stale_cand]
            all_bars = {k: v for k, v in all_bars.items() if k in symbols}
            fresh["dropped"] = sorted(stale_cand)

        # 4.7 AI 自主提名（pass1）：候选之外允许它点名全市场任意 A 股。
        #     放在新鲜守卫之后——没新行情就不必白花一次 LLM 与补数。
        #     有待执行计划时不提名（按计划原样执行，不临时扩池）。
        picks: list[dict] = []
        if not plan_only:
            symbols, picks = self._enrich(symbols, candidates)
            if picks:
                for sym in (p["symbol"] for p in picks):
                    bars = b.bar_source.get_bars(sym, limit=30)
                    if bars:
                        all_bars[sym] = bars
                latest = b.price_map(symbols)

        # 5. 参考信号 + 上下文，问 LLM
        ref_txt = self._ref_text(all_bars, symbols)
        ctx = b.llm_context(max_ops=10, max_nav=3, closes_n=10, symbols=symbols)
        ctx = self._apply_health_policy(ctx)
        prompt = USER_TMPL.format(
            pool="、".join(symbols),
            max_orders=self.cfg.max_orders_per_run,
            max_order_value=int(self._prompt_order_cap(symbols)),
            candidates=self._cand_txt(candidates)
            + ("\n" + self._picks_txt(picks) if picks else ""),
            signals=ref_txt,
            scheme=self._scheme_txt(),
            context=_json.dumps(ctx, ensure_ascii=False))
        system = TRADER_SYSTEM.format(
            max_order_value=int(self._prompt_order_cap(symbols)),
            max_orders=self.cfg.max_orders_per_run,
            max_conditions=int(self.cfg.max_conditions),
            condition_max_days=int(self.cfg.condition_max_days),
            min_ticket=int(self._engine_min_ticket()))
        if getattr(self.cfg, "rebalance_enabled", False):
            if self._is_rebalance_day(today.isoformat()):
                system += ("\n调仓节奏：今天是本周调仓日（每周仅此一次常规"
                           "买入/换股）；买入持有目标 10–30 个交易日。")
            else:
                system += ("\n调仓节奏：今天不是本周调仓日；只允许 hold 和"
                           "止损/止盈/论点破坏卖出，不得新开仓/换股/挂买入条件。")
        else:
            system += ("\n节奏建议（非强制）：立项口径偏好低频/周频、持有 "
                       "10–30 个交易日；你可以根据机会自主决定节奏，框架不做强制。")
        if picks:
            # AI 提名的股票已由程序校验并补齐数据，可直接决策（仍在风控钳制内）
            system += ("\n本轮额外纳入以下 AI 自主提名标的（程序已校验为合法 A 股并补齐数据）："
                       + "、".join(f"{p.get('name') or p['symbol']}({p['symbol']})"
                                   for p in picks))
        if self._is_mother():
            system += MOTHER_RULES
        from paper_trading.llm import LLMError

        try:
            cfg = b._llm_config()
            raw = _ask_llm(cfg, prompt, system,
                           self.cfg.llm_timeout, self.cfg.llm_retries,
                           self.cfg.llm_max_tokens, self.cfg.llm_thinking)
        except LLMError as e:
            b.broker.log_operation("ai:decide", {"symbols": symbols, "pool_source": pool_source,
                                                 "mode": mode, "n_picks": len(picks)},
                                   False, {"error": str(e)}, None, None)
            return {"ok": False, "error": str(e), "timestamp": now_iso}

        # 6. 解析（坏 JSON 直接作废）
        plan = _extract_json(raw or "")
        actions = (plan or {}).get("actions", []) if isinstance(plan, dict) else []
        if not isinstance(actions, list):
            actions = []
        summary = str((plan or {}).get("summary", ""))[:200] if plan else ""
        conditions, conditions_rejected = self._conditions_from_raw(
            raw, symbols, holdings=set(positions), prices=latest)

        # 7. 逐条钳制执行（现决与计划执行共用实现）
        return self._execute_actions(
            actions=actions, summary=summary, symbols=symbols,
            all_bars=all_bars, latest_prices=latest, cash=cash,
            positions=positions, nav_total=nav.total_value,
            dry_run=dry_run, mode=mode, now=now_iso, from_plan=False,
            plan_id=(pending['id'] if pending else None),
            pool_source=pool_source, slot=_slot_s,
            picks=[{"symbol": p["symbol"], "name": p.get("name", "")}
                   for p in picks], conditions=conditions,
            conditions_rejected=conditions_rejected, freshness=fresh)

    def _execute_plan(self, pending: dict, all_bars: dict,
                      latest: dict, slot: Optional[str] = None,
                      exec_day: Optional[str] = None,
                      now_iso: Optional[str] = None,
                      buy_block_reason: str = "") -> dict:
        """执行今日待执行计划（休盘计划开盘执行；计划标的自动补数，缺价 fail-closed）。"""
        from paper_trading.utils import get_logger

        logger = get_logger(__name__)
        b = self.bridge
        # T24 P0（Hermes 对抗审查，主 AI 修）：**消费前移到本函数第一句**。
        # SIGKILL/SIGTERM 不执行 finally——消费留在 finally 时，进程被杀后
        # 计划残留 pending，下 tick 会重跑已成交动作（重复下单）；且本函数
        # 解析/补数据段在 try 之外，抛异常同样残留。前移后崩溃窗口=零
        # （本句执行完即消费），与 H-5 consume-once 裁决语义一致：
        # 消费即承诺"做过/尝试做过，永不自动重跑"，恢复=人工核查账本。
        b.broker.mark_plan_done(int(pending["id"]))
        plan = pending.get("plan") or {}
        actions = plan.get("actions", [])
        if not isinstance(actions, list):
            actions = []
        conditions = plan.get("conditions", [])
        if not isinstance(conditions, list):
            conditions = []
        conditions_rejected = plan.get("conditions_rejected", [])
        if not isinstance(conditions_rejected, list):
            conditions_rejected = []
        # 兼容历史/AI 输出里的“名称(代码)”symbol；执行前统一成 6 位代码。
        from paper_trading.utils.markets import ai_symbol
        for a in actions:
            if isinstance(a, dict):
                a["symbol"] = ai_symbol(a.get("symbol"))
        for c in conditions:
            if isinstance(c, dict):
                c["symbol"] = ai_symbol(c.get("symbol"))
        # 计划条件的有效期必须覆盖执行日：跨周末计划里 expiry 可能落在
        # 周六/周日（执行日前就过期，等于条件白挂）。以执行日为基准复核，
        # 不足则顺延到执行日当天 23:59——意图明确，顺延比作废更合理，
        # 调整写进 note 可审计（原计划 JSON 保留原始值）。
        exec_day = exec_day or today_str()
        for c in conditions:
            if not isinstance(c, dict):
                continue
            exp = str(c.get("expiry") or "")[:10]
            if exp and exp < exec_day:
                c["expiry"] = f"{exec_day}T23:59"
                c["note"] = (f"[有效期顺延至执行日{exec_day}] "
                             f"{str(c.get('note') or '')}")[:200]
        summary = str(plan.get("summary", ""))[:200]
        syms = [s for s in str(pending.get("symbols", "")).split(",") if s]
        # 计划可能包含本轮运行股票池之外的新增标的（AI 提名等）。
        # 执行上下文必须覆盖计划自身标的，否则 latest 缺价会按 0 参与风控，
        # 单笔金额上限被绕过，最终只得到一句误导性的“无价格”拒单。
        all_bars = dict(all_bars)
        latest = dict(latest)
        positions = {p.symbol: p for p in b.broker.get_all_positions()}
        for sym in set(syms) | set(positions):
            bars = all_bars.get(sym)
            if not bars:
                bars = b.bar_source.get_bars(sym, limit=30)
                if bars:
                    all_bars[sym] = bars
            if not latest.get(sym) and bars:
                latest[sym] = float(bars[-1].close)
        cash = b.broker.get_cash()
        nav = b.broker.get_nav(latest)
        try:
            res = self._execute_actions(
                actions=actions, summary=summary, symbols=syms,
                all_bars=all_bars, latest_prices=latest, cash=cash,
                positions=positions, nav_total=nav.total_value,
                dry_run=False, mode="live",
                now=now_iso or datetime.now().isoformat(),
                from_plan=True, plan_id=int(pending["id"]),
                pool_source=str(plan.get("pool_source", "config")),
                slot=slot, conditions=conditions,
                conditions_rejected=conditions_rejected,
                freshness=plan.get("freshness"),
                buy_block_reason=buy_block_reason)
        except Exception as e:                # noqa: BLE001
            # H-5 定案（T8 复核后主 AI 裁决）：**执行中断也消费计划**。
            # 反向风险更严重：崩溃不消费 → 下个 tick 自动重跑 → 已成交的
            # 动作被再执行一遍（重复下单）。错误入审计后返回、不重试；
            # 恢复路径 = 人工重做计划（agent tick 的下一轮会正常做新计划）。
            logger.error(f"AI plan {pending['id']} crashed: {e}")
            try:
                b.broker.log_operation(
                    "ai:decide",
                    {"plan_id": int(pending["id"]), "symbols": syms},
                    False,
                    {"error": f"{type(e).__name__}: {e}",
                     "note": "计划执行中断，已消费不重试（防重复下单）"},
                    None, None)
            except Exception:                  # noqa: BLE001 - 审计失败不挡消费
                pass
            res = {"ok": False,
                   "error": f"计划执行中断：{type(e).__name__}: {e}",
                   "plan_id": int(pending["id"]), "from_plan": True}
        # 消费已在函数开头（T24 P0：finally 在 SIGKILL 下不执行，故不在此处）
        logger.info(f"AI plan {pending['id']} executed")
        return res

    def _executor_of(self) -> str:
        """执行底座（与 `engine --once` / `rq tick` 同一读法、同一校验）。

        读不出来一律返回 `unknown(...)` 而不是"当 legacy"——底座不明时旧线照常下单
        就等于允许双活（纪律 3：拿不准就不动钱）。
        """
        from paper_trading.engine.config import load_engine_config
        from paper_trading.integration.rq_engine.ledger import executor_from_config

        try:
            return executor_from_config(load_engine_config(
                getattr(self.bridge, "config_path", None)))
        except Exception as exc:      # noqa: BLE001 - 判定交调用方，这里只如实带出原因
            return f"unknown({type(exc).__name__})"

    def _execute_actions(self, *, actions: list, summary: str, symbols: list,
                         all_bars: dict, latest_prices: dict, cash: float,
                         positions: dict, nav_total: float, dry_run: bool,
                         mode: str, now: str, from_plan: bool,
                         pool_source: str = "config",
                         slot: Optional[str] = None,
                         picks: Optional[list] = None,
                         conditions: Optional[list] = None,
                         conditions_rejected: Optional[list] = None,
                         plan_id: Optional[int] = None,
                         freshness: Optional[dict] = None,
                         buy_block_reason: str = "") -> dict:
        """逐条钳制执行（dry_run 不碰账本；from_plan 仅标记来源）。

        `buy_block_reason` 非空时（如账户回撤/日亏熔断）只拒绝买入，
        卖出/清仓照常执行——亏损熔断不能把仓位锁死。
        """
        from paper_trading.models import Order, OrderType, Signal, SignalType
        from paper_trading.utils import get_logger

        logger = get_logger(__name__)
        b = self.bridge
        latest = latest_prices
        today = str(now)[:10]
        cadence_on = bool(getattr(self.cfg, "rebalance_enabled", False))
        rebalance = self._is_rebalance_day(today)
        min_hold = int(getattr(self.cfg, "min_holding_days", 0) or 0)
        allow_buy = set(symbols)
        allow_sell = set(positions)
        decided: list[dict] = []
        n_orders = 0
        all_actions = list(actions) if isinstance(actions, list) else []
        # 执行层补救（2026-11-19）：旧计划或模型漏掉的 AVOID 持仓，在这里补卖，
        # 并去掉同标的的 hold（避免"持有 + 卖出"并列的审计噪音）。
        forced_sells = self._mother_avoid_sells(positions=positions,
                                                actions=all_actions)
        if forced_sells:
            _forced = {a["symbol"] for a in forced_sells}
            all_actions = forced_sells + [
                a for a in all_actions
                if not (isinstance(a, dict)
                        and str(a.get("action", "")).lower() == "hold"
                        and str(a.get("symbol")) in _forced)
            ]
        if all_actions:
            # 交易优先 + 卖出优先（2026-11-23 事故）：原序执行时计划里大量 hold
            # 会先占处理位，后面的买卖单被截断（计划 #28 的 `sell 000426 400`
            # 只剩"仅审计"，条件单反而成交）。排序固定为卖 → 买 → hold；
            # 同类保持模型原序。
            _rank = {"sell": 0, "buy": 1}
            all_actions = sorted(
                all_actions,
                key=lambda a: _rank.get(str(a.get("action", "")).lower(), 2)
                if isinstance(a, dict) else 3)
        # 不再设单轮总处理条数上限：hold 不是订单，不能计入“拒绝”。
        # 买入由 `max_orders_per_run` 限制（只计 buy），卖出/清仓由持仓决定，
        # 都不受 hold 数量影响（2026-12-16 修复：旧 n_cap 把大量 hold 标成
        # “拒绝：超出单轮处理上限 8 条”，且前序 8 笔卖单后还能丢买单）。
        _health_block = self._health_block()
        _alloc_weights = self._alloc_weights()
        _run_spent: dict[str, float] = {}
        _health_snap = self._health_snapshot()
        _alloc_snap = self._alloc_snapshot(nav_total)
        for a in all_actions:
            if not isinstance(a, dict):
                continue
            act = str(a.get("action", "hold")).lower()
            sym = str(a.get("symbol", ""))
            reason = str(a.get("reason", ""))[:120]
            rec: dict[str, Any] = {"action": act, "symbol": sym,
                                   "volume": a.get("volume"), "reason": reason}
            # 决策可审计字段：数据依据(basis) + 论点/催化/止损/置信度/持有期
            basis, basis_err = _normalize_basis(a.get("basis"))
            rec.update({
                "basis": basis,
                "thesis": str(a.get("thesis") or "")[:200],
                "catalyst": str(a.get("catalyst") or "")[:120],
                "risk_stop": _as_float(a.get("risk_stop")),
                "confidence": _as_float(a.get("confidence")),
                "expected_hold_days": _as_int(a.get("expected_hold_days")),
                "position_size_reason": str(a.get("position_size_reason") or "")[:120],
                "strategy": str(a.get("strategy") or "").strip()[:40],
                "style": str(a.get("style") or "").strip()[:24],
            })
            if act == "buy" and not rebalance:
                rec["status"] = ("拒绝：非周频调仓日（常规买入只在每周调仓日执行；"
                                 "止损/止盈卖出不受限）")
                decided.append(rec)
                continue
            if act == "hold" or not sym:
                rec["status"] = "持有不动" if act == "hold" else "拒绝：无代码"
                decided.append(rec)
                continue
            if act == "buy" and buy_block_reason:
                rec["status"] = f"拒绝：{buy_block_reason}（熔断只停买入，卖出继续）"
                decided.append(rec)
                continue
            if act == "buy" and _health_block:
                rec["status"] = ("拒绝：策略健康降级（health_policy=enforce，"
                                 "仅观察，不新增买入）")
                decided.append(rec)
                continue
            try:
                # 跨模型字段名容忍：volume / shares / quantity 都认
                vraw = a.get("volume", a.get("shares", a.get("quantity")))
                vol = int(vraw or 0)
            except (TypeError, ValueError):
                vol = 0
            px = 0.0
            try:
                px = float(latest.get(sym) or 0.0)
            except (TypeError, ValueError):
                px = 0.0
            # 计划价只允许作为“定稿收盘价”来源的缺价兜底；
            # 来源不明的价格不采信，防止低价绕过金额上限。
            if (not math.isfinite(px) or px <= 0) and from_plan \
                    and a.get("price_source") == "last_close":
                try:
                    px = float(a.get("price") or 0.0)
                except (TypeError, ValueError):
                    px = 0.0
            exit_type = ""
            held_days = None
            if act == "sell":
                exit_type = self._sell_exit_type(a, px, rec.get("risk_stop"))
                rec["exit_type"] = exit_type
                held_days = self._held_trading_days(
                    sym, today, all_bars.get(sym) or [])
                if held_days is not None:
                    rec["held_days"] = held_days
            # 尺度门禁：执行价偏离基准价超过 A 股最大日波幅 = 数据口径错误，
            # 必须拒单（2026-10-27 事故：母库后复权价 175.96 vs 计划价 22.25）。
            # 基准价有两个：计划价（跨时点独立支点，事故场景的救命锚）；
            # 同源的 bars[-1].close 只防取错列/单位错（事故场景两边同污染挡不住）。
            _ref = 0.0
            if from_plan and a.get("price_source") == "last_close":
                try:
                    _ref = float(a.get("price") or 0.0)
                except (TypeError, ValueError):
                    _ref = 0.0
            if not _ref:
                _b = all_bars.get(sym) or []
                try:
                    _ref = float(_b[-1].close) if _b else 0.0
                except (TypeError, ValueError, AttributeError):
                    _ref = 0.0
            _dev = (abs(px / _ref - 1.0)
                    if _ref > 0 and px > 0 and math.isfinite(px) else 0.0)
            _alloc_ok, _alloc_why = True, ""
            if act == "buy" and _alloc_weights:
                _alloc_ok, _alloc_why = self._alloc_guard(
                    rec["strategy"], float(vol) * float(px),
                    nav_total, _run_spent)
            if act == "sell" and (basis_err or not basis
                                  or any(not _basis_known(x) for x in basis)):
                # 审计型闸门只约束新增风险；卖出缺/坏 basis 只告警，不拦清仓。
                rec["basis_warning"] = (basis_err or "缺 basis 或含未知字段，"
                                        "卖出优先，已忽略")
            if act not in ("buy", "sell"):
                rec["status"] = "拒绝：未知动作"
            elif act == "buy" and basis_err:
                rec["status"] = f"拒绝：{basis_err}"
            elif act == "buy" and self.cfg.require_basis and not basis:
                rec["status"] = "拒绝：缺 basis（未说明依据的数据字段）"
            elif act == "buy" and any(not _basis_known(x) for x in basis):
                rec["status"] = "拒绝：basis 含未知数据字段"
            elif (self.cfg.require_stop and act == "buy"
                  and rec.get("risk_stop") is None
                  and not _has_sell_condition(conditions, sym)):
                rec["status"] = "拒绝：买入缺止损安排（risk_stop 或卖出条件）"
            elif _dev > max(0.0, float(self.cfg.max_price_deviation)):
                rec["status"] = (f"拒绝：执行价 {px:.2f} 偏离基准价 {_ref:.2f} "
                                 f"达 {_dev:.0%}（超阈值 "
                                 f"{self.cfg.max_price_deviation:.0%}，疑数据口径错误）")
            elif act == "buy" and sym not in allow_buy:
                rec["status"] = "拒绝：不在股票池"
            elif act == "sell" and sym not in allow_sell:
                rec["status"] = "拒绝：无可卖持仓"
            elif act == "sell" and (
                    why_sell := self._mother_sell_block(sym, px, exit_type)):
                # 母策略卖出纪律（Issue #21）：非 AVOID 且无止损/止盈/论点破坏
                # 证据时，拒绝常规清仓/减仓（如 plan #36 以“已用买入额度”清仓）。
                rec["status"] = f"拒绝：{why_sell}"
            elif (act == "sell" and cadence_on and not rebalance
                  and exit_type not in _EARLY_EXIT_TYPES):
                rec["status"] = ("拒绝：非周频调仓日只允许止损/止盈/论点破坏"
                                 f"卖出（当前 exit_type={exit_type or '未填'}）")
            elif (act == "sell" and cadence_on and min_hold > 0
                  and held_days is not None and held_days < min_hold
                  and exit_type not in _EARLY_EXIT_TYPES):
                rec["status"] = (f"拒绝：持有 {held_days} 个交易日 < "
                                 f"{min_hold}（周频策略要求 10–30 日；"
                                 "硬止损/止盈/论点破坏除外）")
            elif vol <= 0 or vol % 100 != 0:
                rec["status"] = "拒绝：数量须为100倍数"
            elif not math.isfinite(px) or px <= 0:
                rec["status"] = "拒绝：无有效价格"
            elif act == "buy" and not _alloc_ok:
                rec["status"] = f"拒绝：资金分配：{_alloc_why}"
            elif not (_ref > 0 and math.isfinite(_ref)):
                # H-1（2026-10-27 同事审查）fail-closed：px>0 但独立基准价缺失
                # （bars/计划价都没有）时尺度门禁会静默失效——事故教训正是
                # "门禁静默关闭 = 同源自洽盲区"。无基准 = 拒单，不放行。
                rec["status"] = ("拒绝：无独立基准价（bars/计划价均缺失），"
                                 "尺度门禁无法执行（fail-closed）")
            elif act == "buy" and (why_mother := self._mother_block(sym, px)):
                # 母策略闸门（2026-11-19）：signal 非 BUY / 现价不在买入区间 / 分析过期
                # 一律拒绝。实测事故：计划买入 601899（母分析 HOLD、区间 8-12、现价 23.88）。
                rec["status"] = f"拒绝：{why_mother}"
            elif act == "buy" and vol * px > min(
                    self.cfg.max_order_value,
                    b.risk.buy_order_cap(float(nav_total))):
                # 单笔金额上限只限买入；有效上限 = min(agent 护栏,
                # risk 的 NAV% 上限)。卖出/清仓不在此列（2026-12-07 计划 #37:
                # 002192 600 股 ≈2.5 万，曾被 2 万上限拒掉）。
                _cap = min(self.cfg.max_order_value,
                           b.risk.buy_order_cap(float(nav_total)))
                rec["status"] = f"拒绝：超单笔上限{int(_cap)}元"
            elif act == "buy" and n_orders >= self.cfg.max_orders_per_run:
                # 单轮上限只约束买入；卖出/清仓不占该预算。
                rec["status"] = "拒绝：超单轮买入笔数上限"
            else:
                sig = Signal(symbol=sym,
                             direction=(SignalType.BUY if act == "buy" else SignalType.SELL),
                             volume=vol, price=px, reason="ai:" + reason)
                ok, why = b.risk.check_signal(sig, px, cash, positions,
                                             nav_total, prices=latest)
                if not ok:
                    rec["status"] = f"风控拒绝：{why}"
                elif dry_run:
                    rec["status"] = "试运行通过（未下单）"
                    if act == "buy":
                        n_orders += 1
                    if act == "buy" and _alloc_weights:
                        _run_spent[rec["strategy"]] = (
                            _run_spent.get(rec["strategy"], 0.0) + vol * px)
                else:
                    bars = all_bars.get(sym, [])
                    prev = bars[-2].close if len(bars) >= 2 else None
                    # G2/G2-3 参考量价：只取**执行日之前**的最后一根完整日线
                    # （盘中通常是 T-1）。不用当日未完成 bar 做前视，也不拿
                    # “未知”当无限量。
                    today = str(now)[:10]
                    ref_bar = next(
                        (bb for bb in reversed(bars)
                         if bb.timestamp.date().isoformat() < today), None)
                    if ref_bar is None and bars:
                        ref_bar = bars[-1]
                    order = Order(symbol=sym,
                                  direction=sig.direction.value, volume=vol,
                                  order_type=OrderType.LIMIT, limit_price=px,
                                  prev_close=prev,
                                  ref_high=bars[-1].high if bars else None,
                                  ref_low=bars[-1].low if bars else None,
                                  ref_volume=(int(ref_bar.volume or 0)
                                              if ref_bar else None),
                                  ref_close=(float(ref_bar.close)
                                             if ref_bar else None),
                                  strategy=str(rec.get("strategy") or "ai"))
                    ex = self._executor_of()
                    if ex == "rqalpha":
                        # 防双活（M3 接管③）：底座切到新线后，AI 直接动作不能再自己
                        # 撮合——同一个账本上两个撮合器 = 不可归因。改投意图队列，
                        # 由 `rq tick` 的分钟会话统一执行（T+1/涨跌停/费用=框架口径）。
                        # G2-3：入队前按影子率留痕（rqalpha 不调用撮合闸门）。
                        if act == "buy":
                            b.broker.log_matching_shadow(
                                symbol=sym, volume=vol,
                                ref_volume=order.ref_volume,
                                source="rqalpha-agent")
                        from paper_trading.integration.rq_engine.queue import enqueue

                        if act == "sell" and self.cfg.sell_participation > 0:
                            from paper_trading.engine.sell_slicing import (
                                average_volume, sell_slice_plan)
                            adv = average_volume(bars, 20)
                            plan = sell_slice_plan(
                                vol, adv, self.cfg.sell_participation,
                                interval_min=self.cfg.sell_slice_interval_min)
                        else:
                            plan = [(vol, 0)]
                        if len(plan) > 1:
                            base = datetime.fromisoformat(str(now))
                            bizs = []
                            for i, (child, offset) in enumerate(plan, 1):
                                nb = (base + timedelta(minutes=offset)).isoformat(
                                    timespec="seconds")
                                biz = enqueue(
                                    str(b.broker.db_path), sym, act, child,
                                    rule_ref=f"agent:{str(reason)[:24]}",
                                    detail={"price": px, "via": "agent_tick",
                                            "strategy": str(rec.get("strategy") or "ai"),
                                            "slice": f"{i}/{len(plan)}",
                                            "parent_volume": vol},
                                    not_before=nb, dedupe=False)
                                bizs.append((child, offset, biz))
                            rec["status"] = (f"已入意图队列（卖出切片 "
                                             f"{len(plan)} 笔，按 ADV "
                                             f"{self.cfg.sell_participation:.0%} 跨 tick）："
                                             + "、".join(f"{c}@{o}m" for c, o, _ in bizs))
                            rec["queued_rq"] = True
                            rec["sell_slices"] = [{"volume": c, "offset_min": o,
                                                   "biz_id": z}
                                                  for c, o, z in bizs]
                        else:
                            biz = enqueue(str(b.broker.db_path), sym, act, vol,
                                          rule_ref=f"agent:{str(reason)[:24]}",
                                          detail={"price": px, "via": "agent_tick",
                                                  "strategy": str(
                                                      rec.get("strategy") or "ai")})
                            rec["status"] = f"已入意图队列（新线执行）：{biz}"
                            rec["queued_rq"] = True
                        if act == "buy":
                            n_orders += 1
                        if act == "buy" and _alloc_weights:
                            # 入队即占额度（以入队为口径；队列拒单不自动回冲，
                            # 宁可少买不可超配，CLI 会显示 used）
                            b.alloc_book.record_buy(rec["strategy"], sym, vol * px)
                    elif ex != "legacy":
                        # 底座读不出来/值非法 ⇒ 两侧都可能是活的，一条都不许下（纪律 3）
                        rec["status"] = f"拒绝：执行底座无法判定（{ex}），不许蒙眼下单"
                    else:
                        res = b.broker.submit_order(order)
                        rec["status"] = ("已成交 @%.2f" % res.filled_price
                                         if res.status.value == "filled"
                                         else f"撮合拒绝：{res.status.value}")
                        rec["filled_price"] = res.filled_price
                        if act == "buy":
                            n_orders += 1
                        if res.status.value == "filled" and _alloc_weights:
                            try:
                                _fill_val = float(res.filled_price) * vol
                            except (TypeError, ValueError):
                                _fill_val = vol * px
                            if act == "buy":
                                b.alloc_book.record_buy(rec["strategy"], sym,
                                                        _fill_val)
                            else:
                                b.alloc_book.record_sell(sym, _fill_val)
                    # 刷新资金/持仓快照，供下一单校验
                    cash = b.broker.get_cash()
                    positions = {p.symbol: p for p in b.broker.get_all_positions()}
            decided.append(rec)

        # AI 条件单：现在不成交，交给引擎盘中每分钟盯价；与直接动作重复的跳过。
        cond_res = self._arm_conditions(conditions or [], actions=actions,
                                        dry_run=dry_run)
        cond_res["parse_rejected"] = conditions_rejected or []
        # D4（2026-11-16）：决策路径不再写 nav_history。旧实现在每次 run() 末尾
        # `record_nav(latest)` 写一行**盘中快照**——它与收盘口径争抢同一个幂等闸
        # （has_nav_for_day）：一旦盘中写过，当晚 _snapshot_close_nav 会被让位
        # 跳过，NAV 序列永久停在早盘估值（计划开始执行后会立即触发这条路径）。
        # 每日 NAV 由收盘计划窗口（_snapshot_close_nav）或 20:50 `rq nav-close`
        # 专门负责；这里只算不写。
        nav2 = b.broker.get_nav(latest)
        # 摘要一致性（issue #11）：只改文案；不一致时让 AI 返工一次，
        # 仍不一致则降级为确定性摘要。绝不回写 actions/orders/fills。
        _sissues = summary_issues(summary, decided)
        if _sissues and not dry_run:
            _llm_cfg = None
            try:
                _llm_cfg = b._llm_config()
            except Exception as exc:            # noqa: BLE001 - 返工失败可降级
                logger.warning("summary rework config unavailable: %s", exc)
            summary, summary_meta = finalize_summary(
                summary, decided, llm_cfg=_llm_cfg, agent_cfg=self.cfg,
                issues=_sissues, logger=logger)
        elif _sissues:
            summary_meta = {"source": "llm", "attempts": 0,
                            "issues": _sissues,
                            "original": str(summary or "")[:200]}
        else:
            summary_meta = {"source": "llm", "attempts": 0, "issues": []}
        b.broker.log_operation(
            "ai:decide", {"symbols": symbols, "mode": mode, "from_plan": from_plan,
                          "pool_source": pool_source, "summary": summary,
                          "n_picks": len(picks or []),
                          "n_conditions": len(conditions or []),
                          "n_conditions_rejected": len(conditions_rejected or []),
                          **({"freshness": freshness} if freshness else {}),
                          **({"slot": slot} if slot else {})}, True,
            {"decisions": decided, "picks": picks or [], "conditions": cond_res,
             "strategy_health": _health_snap,
             "strategy_allocations": _alloc_snap,
             "summary_meta": summary_meta,
             **({"freshness": freshness} if freshness else {})},
            nav2.cash, nav2.total_value)
        # 决策落库（供回放/审计）；失败不阻断决策链
        try:
            b.broker.save_agent_decision(
                decision_date=now[:10], plan_id=plan_id, mode=mode,
                from_plan=from_plan, pool_source=pool_source, summary=summary,
                actions=decided, conditions=cond_res,
                result={"decisions": decided, "conditions": cond_res,
                        "strategy_health": _health_snap,
                        "strategy_allocations": _alloc_snap,
                        "summary_meta": summary_meta})
        except Exception:                       # noqa: BLE001
            logger.warning("save agent_decision failed")
        logger.info(f"AI decide done: {len(decided)} actions, mode={mode}, from_plan={from_plan}")
        try:
            from paper_trading.utils import heartbeat as _hb

            _hb.touch("agent", ok=True,
                      detail=f"mode={mode} decisions={len(decided)}"
                             + (" dry-run" if dry_run else ""))
        except Exception:                       # noqa: BLE001 - 心跳不拖垮决策链
            pass
        return {"ok": True, "timestamp": now, "symbols": symbols, "mode": mode,
                "from_plan": from_plan, "pool_source": pool_source,
                "summary": summary, "decisions": decided,
                "picks": picks or [], "conditions": cond_res,
                "summary_meta": summary_meta,
                "freshness": freshness, "nav": nav2.__dict__}
