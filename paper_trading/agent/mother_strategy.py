"""母项目价值策略的引用与买入闸门（2026-11-19）。

背景：母侧实例此前只有"股票池来自母筛选"，买卖参考仍是 MA5/20——母项目自己的
分析（`screening_result.ai_trade_strategy` 的 signal/buy_zone/stop_loss）**根本
没进上下文**（`screening_detail()` 的 SELECT 里没有这一列）。实测 2026-11-19 的
计划买入 601899：母分析 **HOLD**、买入区间 **8-12**、现价 **23.88**——策略被绕开。

本模块做三件事：

1. 把母筛选行里的 `ai_trade_strategy` 变成可读的参考文本（进 prompt）；
2. 给出**买入**的 fail-closed 判据（代码闸门，不靠模型自觉）；
3. 给出**卖出**的母策略纪律：非 AVOID 时常规清仓/减仓必须带止损/止盈/
   论点破坏证据，禁止用“已用买入额度/笔数上限”等主观理由清仓
   （2026-12-19 母侧 Issue #21：plan #36 在母信号 BUY/区间内清仓 002215，
   次日又买回；保护性止损/止盈/论点破坏/AVOID 强制离场不拦）。
"""
from __future__ import annotations

import json
import re
from datetime import date
from typing import Any, Optional

from paper_trading.utils.markets import ai_symbol

# 价格区间：只认带“元”的表达式，或没有估值/亿口径的裸区间。
# 2026-12-13 母侧审计（v0.12.45）实测：386 种 buy_zone 文本里混有 N/A、
# 暂无、PE/PB 倍数、市值、价格+市值混合等形状；旧解析把 PE 8-12 当价格、
# 把“暂无”当放行。这里按“能确认是价格就校验，确认不了就 fail-closed”分类。
_PRICE_RANGE_YUAN = re.compile(
    r"(\d+(?:\.\d+)?)\s*[-~—－至]\s*(\d+(?:\.\d+)?)\s*元")
_PRICE_BELOW_YUAN = re.compile(
    r"(?:低于|小于|不超过|不高于|≤|<)\s*[^0-9，。；;]{0,16}?"
    r"(\d+(?:\.\d+)?)\s*元")
_PRICE_ABOVE_YUAN = re.compile(
    r"(?:高于|大于|不低于|≥|>)\s*[^0-9，。；;]{0,16}?"
    r"(\d+(?:\.\d+)?)\s*元")
_PRICE_BELOW_CN = re.compile(
    r"(\d+(?:\.\d+)?)\s*元\s*(?:以下|以内)")
_PRICE_RANGE_BARE = re.compile(
    r"(\d+(?:\.\d+)?)\s*[-~—－至]\s*(\d+(?:\.\d+)?)")
_MARKET_CAP = re.compile(r"亿|市值")
# 不加 \b：PE8-12 / PB2.5-2.8 这种无空格写法也必须识别为估值倍数，
# 不能落到后面的裸区间分支被当价格（2026-12-13 审计 Issue #19）。
_VALUATION = re.compile(r"(?i)PE|PB|市盈率|市净率|倍")
# 明确“没有可执行区间”的文本：不得因为里面碰巧出现一个数字就放行。
_INVALID_MARKERS = (
    "暂无", "无买入区间", "无合适", "无推荐", "无可靠", "无合理", "无入区间",
    "不设", "不适用", "不适宜", "不建议", "暂不建议", "暂不考虑",
    "观望", "无法确定", "无法给出", "无法判断", "缺乏", "不可信",
    "数据不足", "数据问题", "缺现价", "缺数据", "未提供", "未给出", "未明确",
    "不明", "未知", "重新评估", "待数据", "待估值", "待现价", "待行业",
    "待ROE", "待FCF", "等待", "合理区间", "看情况",
)


def _normalize_zone_text(text: Any) -> str:
    s = str(text or "").strip()
    if not s:
        return ""
    s = (s.replace("人民币", "").replace("¥", "").replace("￥", "")
          .replace("块", "元"))
    # “元/股”“/股”“每股”都是单位噪声；不先归一，2.37元/股以下会漏判。
    s = re.sub(r"元\s*/\s*股", "元", s)
    s = re.sub(r"/(?:股|每股)", "元", s)
    s = s.replace("每股", "")
    return s


def _plausible_price(lo: float, hi: float) -> bool:
    return 0 < lo <= hi <= 10000


def _valuation_adjacent(s: str, start: int, end: int) -> bool:
    """价格表达式的紧邻前缀/后缀是否是 PE/PB/倍数标签。

    只查紧邻位置，避免误伤“PE低于6倍，对应股价约15元以下”这类**带明确
    价格**的句子：15 元前面的紧邻词是“股价约”，不是 PE。
    """
    prefix = s[max(0, start - 6):start]
    suffix = s[end:end + 2]
    return bool(re.search(r"(?i)(?:PE|PB|市盈率|市净率)\s*$", prefix)) \
        or suffix.startswith("倍")


def classify_buy_zone(text: Any) -> tuple[str, Optional[tuple], str]:
    """买入区间文本分类：`("price"|"market_cap"|"invalid", zone, why)`。

    - price：能用价格校验，zone=(low|None, high|None)；
    - market_cap：明确以“亿/市值”表述，无法对价（现有契约：只校验 signal）；
    - invalid：空串、占位、否定、PE/PB 倍数、无法解析的文本（fail-closed）。
    """
    s = _normalize_zone_text(text)
    if not s:
        return "invalid", None, "区间缺失"
    low = s.lower()
    if s in ("不买", "无", "na", "n/a", "unknown") or s.startswith("无"):
        return "invalid", None, "明确表示不买/无区间"
    for marker in _INVALID_MARKERS:
        if marker.lower() in low:
            return "invalid", None, f"占位/否定文本（{marker}）"

    m = _PRICE_RANGE_YUAN.search(s)
    if m:
        if _valuation_adjacent(s, m.start(), m.end()):
            return "invalid", None, "PE/PB/估值倍数不是价格区间"
        lo, hi = sorted((float(m.group(1)), float(m.group(2))))
        if _plausible_price(lo, hi):
            return "price", (lo, hi), ""
        return "invalid", None, "价格区间数值异常"
    for regex, kind in ((_PRICE_BELOW_YUAN, "below"),
                        (_PRICE_ABOVE_YUAN, "above"),
                        (_PRICE_BELOW_CN, "below")):
        m = regex.search(s)
        if not m:
            continue
        if _valuation_adjacent(s, m.start(), m.end()):
            return "invalid", None, "PE/PB/估值倍数不是价格区间"
        v = float(m.group(1))
        if not (0 < v <= 10000):
            return "invalid", None, "价格数值异常"
        return "price", ((None, v) if kind == "below" else (v, None)), ""

    # 价格表达式优先于市值：混合文本“5.5-6.5元（市值50亿）”应按 5.5-6.5 校验，
    # 不能因为括号里提了市值就整段放行。
    if _MARKET_CAP.search(s):
        return "market_cap", None, "市值口径（无法对价，只校验 signal）"
    if _VALUATION.search(s):
        return "invalid", None, "PE/PB/估值倍数不是价格区间"
    m = _PRICE_RANGE_BARE.search(s)
    if m:
        lo, hi = sorted((float(m.group(1)), float(m.group(2))))
        if 1900 <= lo <= 2100 and 1900 <= hi <= 2100:
            return "invalid", None, "年份区间不是价格"
        if _plausible_price(lo, hi):
            return "price", (lo, hi), ""
        return "invalid", None, "价格区间数值异常"
    return "invalid", None, "无法解析为价格/市值区间"


def parse_price_zone(text: Any) -> Optional[tuple[Optional[float], Optional[float]]]:
    """买入区间文本 -> `(low|None, high|None)`；不是**价格**区间则 None。

    认：`8-12`、`18-22元`、`低于15元`、`8元以下`、`≥20元`、
    `2.37元/股以下`、`5.5-6.5元（市值50亿）`（混合文本取价格部分）。
    不认（返回 None）：空串、`N/A`、`暂无`、`PE 8-12`、`PB 2.5-2.8`、
    `300-320亿市值`（市值口径）。
    """
    kind, zone, _ = classify_buy_zone(text)
    return zone if kind == "price" else None


def _as_trade_dict(raw: Any) -> dict:
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str) and raw.strip():
        try:
            obj = json.loads(raw)
            return obj if isinstance(obj, dict) else {}
        except ValueError:
            return {}
    return {}


def refs_from_screening(block: Optional[dict]) -> dict[str, dict]:
    """`screening_detail()` 的 block -> `{code: {signal, buy_zone, ...}}`。

    兼容两种形状：block 包装（`{"source","asof","data":{"rows"}}`）与裸行（`{"rows"}`）。
    """
    block = block or {}
    rows = block.get("rows") or (block.get("data") or {}).get("rows") or []
    out: dict[str, dict] = {}
    for row in rows:
        code = str(row.get("code") or "").zfill(6)
        trade = _as_trade_dict(row.get("ai_trade_strategy"))
        out[code] = {
            "signal": str(trade.get("signal") or "").upper(),
            "buy_zone": str(trade.get("buy_zone") or ""),
            "stop_loss": str(trade.get("stop_loss") or ""),
            "target_price": str(trade.get("target_price") or ""),
            "take_profit": str(trade.get("take_profit") or ""),
            "confidence": str(trade.get("confidence") or ""),
            "score": row.get("score"),
            "ai_failed": bool(row.get("ai_failed")),
        }
    return out


def current_refs() -> tuple[dict[str, dict], Optional[str]]:
    """母筛选最新一轮策略引用 -> `({code: refs}, asof)`；不可用时空字典。

    执行链路（AgentTrader / ConditionRunner）共用；异常不抛出，由调用方
    按“无可用分析”fail-closed，绝不阻断进程。
    """
    try:
        from paper_trading.integration.mother import screening_detail

        block = screening_detail() or {}
        return refs_from_screening(block), block.get("asof")
    except Exception:                       # noqa: BLE001 - 母库失败按缺失处理
        return {}, None


def ref_text(refs: dict[str, dict], symbols: list[str]) -> str:
    """给 prompt 的母策略参考段（只列池内标的）。"""
    lines = ["母项目价值策略（权威）：signal 只有 BUY 才允许新开仓；"
             "HOLD/AVOID 不买；价格区间按现价校验；明确“亿/市值”口径"
             "无法对价时只按 signal 执行。"]
    for code in symbols:
        r = refs.get(str(code).zfill(6))
        if not r:
            lines.append(f"{code}：母库无该标的最新分析")
            continue
        if r.get("ai_failed") or not r.get("signal"):
            lines.append(f"{code}：母库分析缺失/失败")
            continue
        lines.append(
            f"{code}：{r['signal']}｜置信 {r.get('confidence') or '-'}｜"
            f"买入区间 {r['buy_zone'] or '-'}｜"
            f"止损 {r['stop_loss'] or '-'}｜目标 {r['target_price'] or '-'}｜"
            f"止盈 {r.get('take_profit') or '-'}｜评分 {r.get('score')}")
    return "\n".join(lines)


_EXIT_ALIASES = {
    "止损": "stop_loss", "止盈": "take_profit", "放飞": "take_profit",
    "论点破坏": "thesis_break", "基本面破坏": "thesis_break",
    "时间止损": "time_stop", "换股": "rebalance", "调仓": "rebalance",
    "清仓": "rebalance", "母策略": "mother_avoid",
}


def classify_exit_type(a: dict, px: float = 0.0,
                       risk_stop: Optional[float] = None) -> str:
    """卖出类型归一：优先显式 exit_type；缺省按止损价/理由保守推断。

    计划整备（clean_mother_actions）与执行层（AgentTrader._execute_actions）
    共用同一实现，避免两处推断漂移。
    """
    kind = str((a or {}).get("exit_type") or "").strip().lower()
    kind = _EXIT_ALIASES.get(kind, kind)
    if kind:
        return kind
    r = str((a or {}).get("reason") or "")
    if "AVOID" in r or ("母策略" in r and "离场" in r):
        return "mother_avoid"
    if risk_stop is not None and px > 0 and px <= float(risk_stop):
        return "stop_loss"
    if "止损" in r:
        return "stop_loss"
    if "止盈" in r or "放飞" in r:
        return "take_profit"
    if "论点" in r or "基本面" in r or "逻辑" in r:
        return "thesis_break"
    return "rebalance"


def _price_levels(text: Any) -> list[float]:
    """从止损/目标文本里抽取正数价格（如“跌破15元”→[15]，“18-20”→[18,20]）。"""
    out = []
    for m in re.findall(r"\d+(?:\.\d+)?", str(text or "")):
        try:
            v = float(m)
        except ValueError:
            continue
        if v > 0:
            out.append(v)
    return out


def sell_violation(code: str, price: float, refs: dict[str, dict], *,
                   exit_type: Optional[str] = None,
                   asof: Optional[str] = None,
                   today: Optional[str] = None,
                   max_age_days: int = 3) -> Optional[str]:
    """母策略视角下这笔卖出是否合规；违规返回原因，放行返回 None。

    规则（Issue #21）：
    - 保护性离场放行：`stop_loss` / `take_profit` / `thesis_break`（只在
      母策略给出明确价位且现价明显不满足时拒绝，防“假止损/假止盈”）；
    - 母信号=AVOID：放行（含代码层强制离场）；
    - 其余（BUY/HOLD/分析缺失/过期/未知）的常规卖出/清仓/调仓一律拒绝；
      消息写清信号与 exit_type，便于审计归因。
    """
    r = (refs or {}).get(str(code).zfill(6))
    et = str(exit_type or "").strip().lower()
    et = _EXIT_ALIASES.get(et, et)
    if et == "thesis_break":
        return None
    if et in ("stop_loss", "take_profit"):
        if not r or r.get("ai_failed"):
            return None                    # 无母分析不拦保护性离场
        if et == "stop_loss":
            lv = _price_levels(r.get("stop_loss"))
            if lv and price and price > 0 and price > max(lv) * 1.01:
                return (f"止损未触发（现价 {price:.2f} > 母策略止损 "
                        f"{max(lv):.2f}）")
            return None
        lv = (_price_levels(r.get("take_profit"))
              or _price_levels(r.get("target_price")))
        if lv and price and price > 0 and price < min(lv) * 0.99:
            return (f"止盈未触发（现价 {price:.2f} < 母策略目标 "
                    f"{min(lv):.2f}）")
        return None
    if not r or r.get("ai_failed") or not str(r.get("signal") or "").strip():
        return "母策略无可用分析：非止损/止盈/论点破坏卖出无依据"
    sig = str(r.get("signal") or "").upper()
    if sig == "AVOID":
        return None
    if asof and today:
        try:
            age = (date.fromisoformat(str(today)[:10])
                   - date.fromisoformat(str(asof)[:10])).days
            if age > int(max_age_days):
                return (f"母策略分析过期（asof={str(asof)[:10]}，{age} 天前）："
                        "非止损/止盈/论点破坏卖出无依据")
        except ValueError:
            pass
    return (f"母策略信号={sig}：非 AVOID 且无止损/止盈/论点破坏证据，"
            f"禁止常规卖出/清仓（exit_type={et or '未填'}）")


def clean_mother_actions(actions: list, refs: dict[str, dict], *,
                         asof: Optional[str] = None,
                         today: Optional[str] = None,
                         available: Optional[dict[str, int]] = None,
                         max_orders: Optional[int] = None,
                         prices: Optional[dict[str, float]] = None,
                         ) -> tuple[list, list, list]:
    """母方案的计划整备：过滤违规买入/卖出、把 AVOID 持仓的 hold 换成卖出。

    返回 `(可以直接落计划的动作, 被拒动作(带 reject_reason), 被强制离场的代码)`。

    为什么在计划阶段就做：执行层闸门只是兜底；计划里留着"必被拒的买单"或
    "hold 与 sell 并列"会让面板与审计自相矛盾（2026-11-19 实测踩过）；
    2026-12-19 起卖出同样整备（Issue #21：BUY/区间内臆测额度清仓）。

    `prices`（可选）：`{code: canonical_price}`。给了就只用 canonical 价格做
    买入区间/卖出触发校验（不采信 AI 自报 price）；缺价 fail-closed。
    """
    available = available or {}
    clean: list = []
    rejected: list = []
    forced: list[str] = []
    seen: set[str] = set()
    for a in actions or []:
        if not isinstance(a, dict):
            continue
        act = str(a.get("action", "")).lower()
        sym = ai_symbol(a.get("symbol"))
        if act == "buy" and sym:
            try:
                if prices is not None:
                    price = float((prices or {}).get(sym) or 0)
                else:
                    price = float(a.get("price") or 0)
            except (TypeError, ValueError):
                price = 0.0
            if price <= 0:
                rejected.append({**a, "reject_reason": "无有效价格（无法校验买入区间）"})
                continue
            why = buy_violation(sym, price, refs, asof=asof, today=today)
            if why:
                rejected.append({**a, "reject_reason": why})
                continue
        if act == "sell" and sym:
            try:
                if prices is not None:
                    price = float((prices or {}).get(sym) or 0)
                else:
                    price = float(a.get("price") or 0)
            except (TypeError, ValueError):
                price = 0.0
            try:
                rstop = float(a.get("risk_stop"))
            except (TypeError, ValueError):
                rstop = None
            et = classify_exit_type(a, price, rstop)
            why_sell = sell_violation(sym, price, refs, exit_type=et,
                                      asof=asof, today=today)
            if why_sell:
                rejected.append({**a, "reject_reason": why_sell})
                continue
        if (act == "hold" and sym
                and str((refs.get(sym) or {}).get("signal") or "").upper() == "AVOID"
                and int(available.get(sym, 0)) > 0):
            clean.append(_sell_action(sym, int(available[sym])))
            forced.append(sym)
            seen.add(sym)
            continue
        if act == "sell":
            seen.add(sym)
        clean.append(a)
    for sym, vol in available.items():
        sym = ai_symbol(sym)
        if sym in seen or int(vol or 0) <= 0:
            continue
        if str((refs.get(sym) or {}).get("signal") or "").upper() != "AVOID":
            continue
        clean.append(_sell_action(sym, int(vol)))
        forced.append(sym)
    if max_orders is not None:
        # 笔数上限在**计划阶段**就对齐执行层：执行层 `max_orders_per_run`
        # 只计买单，卖出/清仓不占额度（2026-12-16 修正：旧实现用
        # max_orders - n_sell，卖单会挤掉合法买单，与执行层不一致）。
        room = max(0, int(max_orders))
        out: list = []
        kept = 0
        for a in clean:
            if str(a.get("action")).lower() == "buy":
                if kept >= room:
                    rejected.append({**a, "reject_reason": (
                        f"超单轮笔数上限（母方案 max_orders_per_run={max_orders}，卖出优先）")})
                    continue
                kept += 1
            out.append(a)
        clean = out
    # 执行层是按顺序扣单轮笔数上限的：卖单必须排在买单前面，否则
    # "AVOID 强制离场" 会在买单用满额度后被上限挡掉（计划里写了、执行没做）。
    clean = ([a for a in clean if str(a.get("action")).lower() == "sell"]
             + [a for a in clean if str(a.get("action")).lower() != "sell"])
    return clean, rejected, forced


def _sell_action(sym: str, volume: int) -> dict:
    return {
        "action": "sell", "symbol": sym, "volume": volume,
        "reason": "母策略 AVOID：代码层强制离场",
        "basis": ["screening.ai_trade_strategy.signal"],
        "thesis": "母项目最新一轮分析为 AVOID，按母策略纪律离场",
        "risk_stop": None, "confidence": 100, "expected_hold_days": 0,
        "exit_type": "mother_avoid",
    }


def buy_violation(code: str, price: float, refs: dict[str, dict], *,
                  asof: Optional[str] = None,
                  today: Optional[str] = None,
                  max_age_days: int = 3) -> Optional[str]:
    """母策略视角下这笔买入是否违规；违规返回原因，放行返回 None。

    fail-closed：没有分析、分析过期、信号非 BUY、买入区间缺失/占位/否定/
    PE/PB 倍数、价格不在区间内，都拒绝。**明确以“亿/市值”表述的区间**
    无法对价，只校验 signal（2026-12-13 母侧审计确认的例外）；混合文本
    “5.5-6.5元（市值50亿）”仍按价格区间校验。
    """
    r = refs.get(str(code).zfill(6))
    if not r or r.get("ai_failed") or not r.get("signal"):
        return "母策略无可用分析（fail-closed）"
    if asof and today:
        try:
            age = (date.fromisoformat(str(today)[:10])
                   - date.fromisoformat(str(asof)[:10])).days
            if age > int(max_age_days):
                return f"母策略分析过期（asof={str(asof)[:10]}，{age} 天前）"
        except ValueError:
            pass
    sig = str(r.get("signal") or "").upper()
    if sig != "BUY":
        return f"母策略信号={sig}（仅 BUY 允许买入）"
    zone_text = str(r.get("buy_zone") or "").strip()
    # 数据完整性：BUY 但区间缺失/占位/否定/PE 倍数，子项目不能用“猜”的价格
    # 下单。明确市值口径是已声明例外：无法对价，只校验 signal。
    kind, zone, why = classify_buy_zone(zone_text)
    if kind == "invalid":
        if why == "区间缺失":
            return "母策略买入区间缺失（数据不完整，fail-closed）"
        return f"母策略买入区间无效（{why}，fail-closed）"
    if kind == "market_cap":
        return None
    if zone and price and price > 0:
        lo, hi = zone
        if (lo is not None and price < lo) or (hi is not None and price > hi):
            rng = (f"{lo}-{hi}" if lo is not None and hi is not None
                   else (f"≤{hi}" if hi is not None else f"≥{lo}"))
            # 与区间偏离过大时，先怀疑数据口径/单位/复权问题，而不是
            # 让子项目去“猜”母项目的真实意思。
            gap = None
            if hi is not None and price > hi and hi > 0:
                gap = price / hi - 1
            elif lo is not None and price < lo and price > 0:
                gap = lo / price - 1
            if gap is not None and gap > 0.5:
                return (f"现价 {price:.2f} 与母策略买入区间 {rng} 偏离过大"
                        f"（{gap:.0%}，疑数据口径/单位异常，fail-closed）")
            return f"现价 {price:.2f} 不在母策略买入区间 {rng}"
    return None
