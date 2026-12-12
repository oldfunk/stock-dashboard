"""AI 观察池复盘引擎

混合机制：硬规则预过滤 + LLM 自主决策。

对外暴露：
- WatchlistReviewer 类：单次复盘入口 review()
- 5 个硬规则检查函数：check_signal_avoid / check_roe_below /
  check_price_above_buyzone / check_roe_collapse / check_veto_triggered
- check_journal_coverage：B7 周报全覆盖校验（纯函数，warn-only）
"""

import json
import logging
import os
import threading
from typing import Optional

from src.utils import now_cn

logger = logging.getLogger(__name__)


# ── 4 条硬规则 ──

def check_signal_avoid(stock: dict, analysis: Optional[dict]) -> bool:
    """规则 1: Signal=AVOID → 强制调出"""
    if not analysis:
        return False
    trade = analysis.get('trade_strategy', {})
    if isinstance(trade, str):
        try:
            trade = json.loads(trade)
        except (json.JSONDecodeError, TypeError):
            return False
    return trade.get('signal', '').upper() == 'AVOID'


def check_roe_below(stock: dict, analysis: Optional[dict],
                    threshold: float = 5) -> bool:
    """规则 2: ROE 跌破阈值 → 强制调出"""
    roe = stock.get('roe')
    if roe is None:
        return False
    return roe < threshold


def check_price_above_buyzone(stock: dict, analysis: Optional[dict],
                               pct: float = 20) -> bool:
    """规则 3: 当前价 > 买入区上限 +pct% → 强制调出（已涨过头）

    买入区格式形如 "1500-1700"，取上限 1700 计算。
    """
    if not analysis:
        return False
    trade = analysis.get('trade_strategy', {})
    if isinstance(trade, str):
        try:
            trade = json.loads(trade)
        except (json.JSONDecodeError, TypeError):
            return False
    buy_zone = trade.get('buy_zone')
    if not buy_zone or not isinstance(buy_zone, str):
        return False
    current_price = stock.get('current_price')
    if current_price is None:
        return False
    # 解析 "1500-1700" 或 "1500~1700"
    parts = buy_zone.replace('~', '-').split('-')
    if len(parts) != 2:
        return False
    try:
        upper = float(parts[1].strip())
    except (ValueError, IndexError):
        return False
    return current_price > upper * (1 + pct / 100)


def check_roe_collapse(stock: dict, analysis: Optional[dict],
                       pp: float = 10) -> bool:
    """规则 4: ROE 同比下降 > pp 个百分点 → 强制调出

    依赖 _history_roe.last_year 字段（由 _load_history_roe 注入）。
    """
    history = stock.get('_history_roe')
    if not history:
        return False
    last_year = history.get('last_year')
    current = stock.get('roe')
    if last_year is None or current is None:
        return False
    return (last_year - current) > pp


def check_veto_triggered(stock: dict, analysis: Optional[dict]) -> bool:
    """规则 5: AI 快速否决红线触发（veto_checklist.triggered_count >= 1）→ 强制调出

    依赖 analysis['veto_checklist']（由 ai_analyzer prompt 产出的结构化字段）。
    """
    if not analysis:
        return False
    vc = analysis.get('veto_checklist')
    if not isinstance(vc, dict):
        return False
    count = vc.get('triggered_count')
    if isinstance(count, (int, float)):
        return count >= 1
    # 兜底：任一红线 true 也视为触发
    for key in ('cannot_explain_business', 'negative_fcf_3y_no_improvement',
                'management_integrity_issue', 'moat_eroding_irreversibly',
                'greater_fool_required', 'cannot_afford_total_loss',
                'following_the_herd', 'cannot_write_200_char_thesis'):
        if vc.get(key) is True:
            return True
    return False


def check_argument_drift(stock: dict, analysis: Optional[dict]) -> bool:
    """规则 6: 论点漂移——入池理由含正面词但最新 AI 分析 signal=AVOID → 强制调出

    入池理由（ai_watchlist.added_reason）是「低PE」「高ROE」「高质量」等正面描述，
    但最新 AI 分析的 signal=AVOID，说明基本面已变，论点不再成立。
    """
    if not analysis:
        return False
    reason = stock.get('added_reason', '')
    if not reason:
        return False
    trade = analysis.get('trade_strategy', {})
    if isinstance(trade, str):
        try:
            trade = json.loads(trade)
        except (json.JSONDecodeError, TypeError):
            return False
    signal = trade.get('signal', '').upper()
    if signal != 'AVOID':
        return False
    positive_keywords = ('低PE', '高ROE', '低估值', '高质量', '稳定',
                         '成长', '护城河', '低估', '优质', '龙头')
    return any(kw in reason for kw in positive_keywords)


# ── B7 周报全覆盖校验（纯函数） ──

def check_journal_coverage(pool_codes, content_md: str) -> list:
    """深度版发布前校验：池内每个 code 都应在 journal 正文出现。

    缺一只即记账（由调用方写入 actions_summary.coverage_missing），
    warn-only，永不阻断落库（architecture.md §6 演进方向约束）。
    """
    if not pool_codes:
        return []
    if not content_md:
        return sorted(pool_codes)
    return sorted(c for c in pool_codes if c not in content_md)


def _check_cross_period(prev_details: dict, cur_codes: list,
                        sig_pairs: dict) -> list[dict]:
    """跨期对照（分析师 critique #8）：上期 vs 本期矛盾显式标注，warn-only。

    Args:
        prev_details: 上期 journal actions_summary.details
            {add:[{code}], keep:[...], watch:[...], remove:[...]}，缺失/异形 → 空池对待
        cur_codes: 本期复盘前池内代码
        sig_pairs: {code: (上期signal, 本期signal)}，None=未知（未知不判翻转）

    Returns:
        findings [{type, message, severity}]，类型：
        vanished（上期在池本期已不在，非复盘调出）/
        unrecorded（本期池内股无上期记录）/
        signal_flip（两期信号都已知且不同；基本面无实质变化则视为模型波动）
    纯函数，可单测。
    """
    findings = []
    if not isinstance(prev_details, dict):
        prev_details = {}
    prev_pool = set()
    for k in ("add", "keep", "watch"):
        for i in (prev_details.get(k) or []):
            if isinstance(i, dict) and i.get("code"):
                prev_pool.add(i["code"])
    cur_set = set(cur_codes or [])
    if prev_details and prev_pool:
        for code in sorted(prev_pool - cur_set):
            findings.append({
                "type": "vanished",
                "message": f"{code} 上期在池、本期复盘前已不在（非复盘调出），检查是否手动干预",
                "severity": "warning",
            })
        for code in sorted(cur_set - prev_pool):
            findings.append({
                "type": "unrecorded",
                "message": f"{code} 本期在池但无上期记录（新纳入未走复盘或首期），结论从紧",
                "severity": "info",
            })
    for code in sorted(cur_set):
        pair = (sig_pairs or {}).get(code) or (None, None)
        try:
            ps, cs = (list(pair) + [None, None])[:2]
        except Exception:
            continue
        if ps and cs and ps != cs:
            findings.append({
                "type": "signal_flip",
                "message": f"{code} Signal 翻转：上期 {ps} → 本期 {cs}"
                           "（若基本面无实质变化，视为模型波动，结论从紧）",
                "severity": "warning",
            })
    return findings


# ── 复盘引擎 ──

class WatchlistReviewer:
    """AI 观察池复盘引擎

    单一职责：输入数据 → 输出复盘结果 + 落库。
    模块级锁防并发，跟每日流水线锁 _pipeline_lock 独立。
    """

    _module_lock = threading.Lock()

    def __init__(self, config: dict):
        self.cfg = config or {}
        ai_review_cfg = self.cfg.get('ai_review', {})
        self.hard_rules_cfg = ai_review_cfg.get('hard_rules', {})
        self.watchlist_size = ai_review_cfg.get('watchlist_size', 5)
        self.candidate_weeks = ai_review_cfg.get('candidate_pool_weeks', 4)

    def _apply_hard_rules(self, current: list[dict],
                          analyses: dict[str, dict]) -> list[dict]:
        """对当前观察池应用 4 条硬规则，返回必须调出的股票列表。

        返回: [{"code": "002415", "name": "海康威视", "reasons": ["signal_avoid", ...]}]
        """
        forced_out = []
        for stock in current:
            code = stock['code']
            analysis = analyses.get(code)
            reasons = []

            if self.hard_rules_cfg.get('signal_avoid', True):
                if check_signal_avoid(stock, analysis):
                    reasons.append('signal_avoid')

            threshold = self.hard_rules_cfg.get('roe_below', 5)
            if check_roe_below(stock, analysis, threshold=threshold):
                reasons.append(f'roe_below_{threshold}')

            pct = self.hard_rules_cfg.get('price_above_buyzone_pct', 20)
            if check_price_above_buyzone(stock, analysis, pct=pct):
                reasons.append(f'price_above_buyzone_{pct}')

            pp = self.hard_rules_cfg.get('roe_collapse_pp', 10)
            if check_roe_collapse(stock, analysis, pp=pp):
                reasons.append(f'roe_collapse_{pp}')

            if self.hard_rules_cfg.get('veto_triggered', True):
                if check_veto_triggered(stock, analysis):
                    reasons.append('veto_triggered')

            if self.hard_rules_cfg.get('argument_drift', True):
                if check_argument_drift(stock, analysis):
                    reasons.append('argument_drift')

            if reasons:
                forced_out.append({
                    'code': code,
                    'name': stock.get('name', ''),
                    'reasons': reasons,
                })
        return forced_out

    # 下面的方法在后续 Task 实现
    def review(self, run_id: str) -> dict:
        """复盘主入口。

        流程：
        1. 加载当前观察池 + 候选池 + 周五分析 + 大盘
        2. 硬规则预过滤
        3. 调用 LLM 决策
        4. 校验 + 落库
        """
        with self._module_lock:
            from src.models.ai_watchlist import (
                AiWatchlistDAO, AiWatchlistHistoryDAO, AiJournalDAO
            )
            from src.models.database import (
                ScreeningResultDAO, MarketIndexDAO, StockAnalysisHistoryDAO
            )

            # 1. 加载数据
            current = AiWatchlistDAO().get_all()
            candidates = self._load_recent_candidates(self.candidate_weeks)
            if not candidates and not current:
                logger.info("[复盘] 候选池为空，跳过")
                return {"skipped": True, "reason": "no_candidates"}

            analyses = self._load_recent_analyses(current + candidates)
            market = MarketIndexDAO().get_latest()
            # 历史财务（用于 ROE 同比判断）
            self._inject_history_roe(current)

            # 注入 stock_snapshot 财务字段（PE/ROE/毛利率等，监控条件检查需要）
            self._inject_snapshot_financials(current)

            # 2. 硬规则预过滤
            forced_out = self._apply_hard_rules(current, analyses)

            # 2b. 监控条件检查（B6/B7）
            monitor_triggered = self._check_monitor_conditions(current, analyses)
            if monitor_triggered:
                logger.info(f"[复盘] 监控条件触发 {len(monitor_triggered)} 只: "
                            f"{[t['code'] for t in monitor_triggered]}")

            # 2c. 跨期对照（分析师 critique #8）：上期 journal + 两期 signal 对比
            from src.models.ai_watchlist import AiJournalDAO as _JDao
            from src.models.database import StockAnalysisHistoryDAO as _HDao
            _today = now_cn().strftime("%Y-%m-%d")
            try:
                _prev_journal = _JDao().get_previous(_today)
            except Exception:
                _prev_journal = None
            prev_details, prev_add = {}, []
            if _prev_journal and _prev_journal.get('actions_summary'):
                try:
                    _pd = json.loads(_prev_journal['actions_summary'])
                    prev_details = _pd.get('details') or {}
                    prev_add = [i.get('code') for i in prev_details.get('add', [])
                                if isinstance(i, dict) and i.get('code')]
                except Exception:
                    prev_details, prev_add = {}, []
            _hist_dao = _HDao()
            sig_pairs = {}
            for s in current:
                _c = s['code']
                try:
                    _rows = _hist_dao.get_history(_c, limit=2)
                except Exception:
                    _rows = []
                _sigs = []
                for _r in _rows or []:
                    _t = (_r or {}).get('ai_trade_strategy')
                    try:
                        _t = json.loads(_t) if isinstance(_t, str) else (_t or {})
                    except Exception:
                        _t = {}
                    _sigs.append((_t.get('signal') or '').upper() or None)
                # history 倒序：[本期, 上期]
                sig_pairs[_c] = ((_sigs[1] if len(_sigs) > 1 else None),
                                 (_sigs[0] if len(_sigs) > 0 else None))
            cross_findings = _check_cross_period(
                prev_details, [s['code'] for s in current], sig_pairs)
            if cross_findings:
                logger.info(f"[复盘] 跨期对照 {len(cross_findings)} 条")

            # 3. 调用 LLM
            prompt = self._build_prompt(
                current, candidates, analyses, market, forced_out
            )
            if cross_findings:
                prompt += ("\n\n【上期对照（程序计算，非 LLM 输出）】\n" + "\n".join(
                    f"  - [{f['type']}] {f['message']}" for f in cross_findings
                ) + "\n本次结论如与上期矛盾，必须在 journal 正文解释原因。")
            result = self._call_llm(prompt)
            if result is None:
                logger.warning("[复盘] LLM 调用失败，跳过本次")
                return {"skipped": True, "reason": "llm_failed"}

            # 4. 校验 + 落库
            if isinstance(result, dict):
                result['cross_period'] = cross_findings
            validated = self._validate_and_persist(
                result, run_id, forced_out, current, candidates,
                analyses=analyses, prev_add=prev_add,
            )
            return validated

    def _build_prompt(self, current: list[dict], candidates: list[dict],
                      analyses: dict[str, dict], market: list[dict],
                      forced_out: list[dict]) -> str:
        """构建 LLM prompt。

        - current 为空 → 初始化模式
        - current 非空 → 复盘模式
        """
        size = self.watchlist_size
        is_initial = len(current) == 0

        # 规则细化（role/rule 的唯一定义处，勿重复定义——后者覆盖前者易成死代码）
        if is_initial:
            role_line = (
                f"你是一位价值投资基金经理，这是观察池初始化（首次启动）。"
                f"请从候选池选 {size} 只作为初始成员。"
            )
            rule_line = (
                f"观察池固定 {size} 只。全部记为 action=add。"
                f"优先选评分高、ROE 稳定、护城河宽的股票。"
            )
        else:
            role_line = (
                f"你是一位价值投资基金经理，每周复盘一次观察池（固定 {size} 只）。"
            )
            rule_line = (
                f"观察池固定 {size} 只。优先保持稳定，没有充分理由不要换。"
                f"调入决策要给出理由，调出决策也要给出理由。"
                f"action 允许 add/remove/keep/watch：拿不准、需继续观察的不调出，"
                f"判 watch 并给观察项与期限（watch_until 写 YYYY-MM-DD 日期）。"
                f"watch 动作判断标准：基本面明显恶化但未达硬规则调出线，"
                f"或需等待事件确认（财报/政策/行业变化），观察项要具体明确。"
            )

        # 构建各个部分
        forced_section = (
            "【本次硬规则强制调出】（你必须接受这些调出）\n" +
            ("\n".join(f"  - {f['code']} {f['name']}: {', '.join(f['reasons'])}" for f in forced_out) if forced_out else "无")
        )
        
        # 当前观察池（Signal 防御：trade_strategy 可能以 JSON 字符串存储，
        # check_signal_avoid/买入区规则均保留同款 isinstance(str) 解析）
        if current:
            current_lines = []
            for s in current:
                analysis = analyses.get(s['code'], {})
                trade = analysis.get('trade_strategy', {}) if analysis else {}
                if isinstance(trade, str):
                    try:
                        trade = json.loads(trade)
                    except Exception:
                        trade = {}
                signal = trade.get('signal', '--') if trade else '--'
                current_lines.append(
                    f"  - {s['code']} {s.get('name', '')} | ROE={s.get('roe', 'N/A')}% "
                    f"| Signal={signal} | 置信={s.get('ai_confidence', '--')} "
                    f"| 在池{s.get('review_count', 1)}周 | 进入理由: {s.get('added_reason', '')}"
                )
            current_section = "【当前观察池】\n" + "\n".join(current_lines)
        else:
            current_section = "【当前观察池】空（首次启动）"
        
        cand_section = (
            "【候选池】（最近 4 周 Top 20 去重）\n" +
            ("\n".join(f"  - {c['code']} {c.get('name', '')} | 评分={c.get('score', 'N/A')} "
                      f"| ROE={c.get('roe', 'N/A')}% | PE={c.get('pe', 'N/A')} "
                      f"| 市值={c.get('market_cap', 'N/A')}亿"
                      for c in candidates) if candidates else "无")
        )
        
        mkt_section = (
            "【大盘近况】\n" +
            ("\n".join(f"  - {m['index_name']}: {m.get('current_value', 'N/A')} "
                      f"({m.get('change_percent', 'N/A')}%)"
                      for m in market) if market else "无数据")
        )

        # 论文与假设（复盘核验用；无论文则不注入本段）
        thesis_section = ""
        if not is_initial:
            try:
                from src.models.database import WatchlistThesisDAO
                theses = WatchlistThesisDAO.get_many(
                    [s["code"] for s in current])
            except Exception:
                theses = {}
            if theses:
                t_lines = []
                for s in current:
                    t = theses.get(s["code"])
                    if not t:
                        continue
                    a_txt = "；".join(
                        f"{i+1}) {a.get('content','')}（验证:{a.get('verify_method','')} "
                        f"/{a.get('verify_freq','')}，状态:{a.get('status','未验证')}）"
                        for i, a in enumerate(t.get("assumptions") or [])) or "无"
                    r_txt = "；".join(
                        f"{r.get('condition','')}→{r.get('action','')}"
                        for r in (t.get("red_lines") or [])) or "无"
                    t_lines.append(
                        f"  - {s['code']} {s.get('name','')}: 论点「{t['core_thesis']}」\n"
                        f"    假设: {a_txt}\n"
                        f"    红线: {r_txt}\n"
                        f"    卖出条件: {'；'.join(t.get('sell_conditions') or []) or '无'}")
                thesis_section = (
                    "【当前论文与假设（上次分析写入，本周必须逐条核验状态）】\n"
                    + "\n".join(t_lines)
                    + "\nassumption.status 只能是 成立/证伪/未验证；证伪或红线触发"
                      "必须在 thesis_updates 说明，并影响该股 action 与 journal 三问。")
            else:
                thesis_section = "【当前论文与假设】\n  （池内暂无论文记录）"

        return f"""{role_line}

【规则】
{rule_line}
- 你只能在候选池中选调入，不能选候选池外的股票
- 输出严格 JSON，不包含其他任何内容

{forced_section}

{current_section}

{cand_section}

{mkt_section}

{thesis_section}

【输出 JSON schema】{{
    "watchlist_actions": [
        {{"code": "000792", "action": "keep", "reason": "..."}},
        {{"code": "600519", "action": "add", "reason": "..."}},
        {{"code": "002415", "action": "remove", "reason": "Signal 转 AVOID"}},
        {{"code": "600276", "action": "watch", "reason": "毛利率拐点待确认", "watch_until": "2026-10-15"}}
    ],
    "new_watchlist": ["000792", "600519", "300750", "600276", "002415"],
    "thesis_updates": [
        {{"code": "000792", "assumptions": [
            {{"content": "钾肥价格维持高位", "verify_method": "季报毛利率≥55%", "verify_freq": "季度", "status": "成立"}}
        ], "red_lines": [{{"condition": "毛利率连续两季<50%", "action": "重新评估"}}]}}
    ],
    "journal": {{
        "title": "本周复盘 - 市场震荡，观察池稳定",
        "content_md": "# 本周复盘\\n## 市场观察\\n..."
    }}
}}

thesis_updates 只写池内有论文记录的股票：逐条给假设 status（成立/证伪/未验证，
证伪必须写清依据）；red_lines 原样带回并在触发时注明。无论文记录的股票不要写。
没有需要更新的就输出空数组 []。

journal.content_md 用 Markdown，按周报深度版结构写（小白可读：每节第一句必须是结论；
术语必须括号白话注释；禁用未解释缩写），包含：
1. 池变动（调入写触发条件，调出写原因；无变动写一句"无变动及原因"；watch 名单写观察项与期限）
2. 市场观察（大盘走势、情绪，一句话结论先行）
3. 池内逐股财报五句（在池每只都要写：生意一句/财务一句/估值一句/风险一句/操作一句）
4. 用新价格重审旧决策——对池内每只（至少对本周有异动的）回答三问：
   ① 今天空仓，你还会在当前价格买入吗？② 明天停牌 5 年你舒服吗？
   ③ 当初的买入论点还完整吗（哪条假设被证伪/仍未验证）？三问答案矛盾于当初信号的，写清为什么
5. 风险提示

注意：每节第一句必须是结论；术语必须括号白话注释；禁用未解释缩写
"""

    def _resolve_model(self) -> str:
        """获取当前可用的模型名（从 FreeModelPool 或配置）。

        可被测试 monkeypatch 覆盖以跳过池调用。
        """
        ai_cfg = self.cfg.get('ai', {})
        model = ai_cfg.get('model', 'nvidia/nemotron-3.5-super-vl-120b-a12b')
        pool = getattr(self, '_pool', None)
        if pool:
            acquired = pool.acquire()
            if acquired:
                return acquired
        return model

    def _call_llm(self, prompt: str) -> Optional[dict]:
        """调用 LLM 并解析 JSON。

        复用 ai_analyzer 的 FreeModelPool 做模型轮换，但独立实现重试逻辑
        （复盘只需 1 次成功调用，不需要像 analyze_batch 那样的长重试链）。
        """
        import httpx
        from src.analyzer.ai_analyzer import (
            get_model_pool, parse_ai_response, BACKOFF_SCHEDULE
        )

        ai_cfg = self.cfg.get('ai', {})
        api_base = ai_cfg.get('api_base', 'https://integrate.api.nvidia.com/v1').rstrip('/')
        api_key = ai_cfg.get('api_key') or os.getenv('STOCK_AI_API_KEY')
        model = ai_cfg.get('model', 'nvidia/nemotron-3.5-super-vl-120b-a12b')

        # 免费模型用池
        is_free = model.endswith('-free')
        self._pool = get_model_pool(api_base, api_key) if is_free else None

        headers = {'Content-Type': 'application/json'}
        if api_key:
            headers['Authorization'] = f'Bearer {api_key}'

        url = f"{api_base}/chat/completions"
        max_retries = 3  # 复盘只重试 3 次，避免长时间阻塞

        for attempt in range(max_retries):
            current_model = self._resolve_model()
            payload = {
                'model': current_model,
                'messages': [
                    {'role': 'system',
                     'content': '你只输出JSON，不输出其他任何内容。'
                                '必须严格按照用户指定的JSON结构输出。'},
                    {'role': 'user', 'content': prompt},
                ],
                'temperature': ai_cfg.get('temperature', 0.3),
                'max_tokens': ai_cfg.get('max_tokens', 6000),
            }
            try:
                timeout = float((self.cfg.get('ai') or {}).get('llm_timeout', 300) or 300)
                with httpx.Client(timeout=timeout) as client:
                    resp = client.post(url, headers=headers, json=payload)

                if resp.status_code == 200:
                    data = resp.json()
                    content = data['choices'][0]['message']['content']
                    if not content or len(content) < 10:
                        if self._pool:
                            self._pool.mark_dead(current_model)
                        continue
                    # 复用 ai_analyzer 的健壮 JSON 解析
                    result = parse_ai_response(content)
                    if result is not None:
                        if isinstance(result, dict):
                            result['model'] = current_model
                        return result
                    # parse_ai_response 校验 ai_analyzer 特有字段（analysis/
                    # investment_strategy/trade_strategy），观察池复盘 schema 不同
                    # （watchlist_actions/new_watchlist/journal），回退到清洗后直接解析
                    text = content.strip()
                    if '```json' in text:
                        text = text.split('```json', 1)[1].split('```', 1)[0].strip()
                    elif '```' in text:
                        parts = text.split('```')
                        text = parts[1] if len(parts) > 1 else text
                    start = text.find('{')
                    end = text.rfind('}')
                    if start != -1 and end > start:
                        text = text[start:end + 1]
                    try:
                        result = json.loads(text)
                    except json.JSONDecodeError:
                        logger.warning("[复盘] JSON 解析失败，重试")
                        continue
                    if isinstance(result, dict):
                        result['model'] = current_model
                    return result

                # 非 200 → 轮换模型 + 退避
                if self._pool and resp.status_code in (500, 502, 503):
                    self._pool.mark_dead(current_model)
                import time
                time.sleep(BACKOFF_SCHEDULE[min(attempt, len(BACKOFF_SCHEDULE) - 1)])

            except httpx.TimeoutException:
                logger.warning(f"[复盘] 超时, 重试 {attempt + 1}/{max_retries}")
                if self._pool:
                    self._pool.mark_dead(current_model)
            except Exception as e:
                logger.warning(f"[复盘] 异常: {e}, 重试 {attempt + 1}/{max_retries}")
                import time
                time.sleep(5)

        logger.error("[复盘] 已达最大重试次数，放弃")
        return None

    def _check_monitor_conditions(self, current: list[dict],
                                  analyses: dict[str, dict]) -> list[dict]:
        """检查监控条件，返回触发的条件列表。

        条件格式：{"metric": "pe", "operator": "lt", "threshold": 10}
        支持的 metric：pe, roe, gross_margin, net_margin, debt_ratio,
          dividend_yield, roe_volatility, fcf_yield, current_price
        支持的 operator：lt, le, gt, ge, eq
        """
        triggered = []
        for stock in current:
            code = stock['code']
            cond_json = stock.get('monitor_condition')
            if not cond_json:
                continue
            try:
                cond = json.loads(cond_json)
            except (json.JSONDecodeError, TypeError):
                continue
            metric = cond.get('metric')
            op = cond.get('operator')
            threshold = cond.get('threshold')
            if not metric or op is None or threshold is None:
                continue
            # 从 analysis 或 stock 本身取指标值
            analysis = analyses.get(code, {})
            value = self._get_metric_value(metric, stock, analysis)
            if value is None:
                continue
            if self._compare(value, op, threshold):
                triggered.append({
                    'code': code,
                    'name': stock.get('name', ''),
                    'metric': metric,
                    'operator': op,
                    'threshold': threshold,
                    'actual_value': value,
                })
        return triggered

    def _get_metric_value(self, metric: str, stock: dict,
                          analysis: dict) -> Optional[float]:
        """从 stock/analysis 中提取指标值"""
        # 优先从 analysis 的 trade_strategy 取
        trade = analysis.get('trade_strategy', {})
        if isinstance(trade, str):
            try:
                trade = json.loads(trade)
            except (json.JSONDecodeError, TypeError):
                trade = {}
        # 从 trade_strategy 取估值相关
        if metric == 'pe':
            return trade.get('pe') or stock.get('pe')
        if metric == 'roe':
            return stock.get('roe') or stock.get('roe_5y_avg')
        if metric == 'gross_margin':
            return stock.get('gross_margin') or stock.get('gross_margin_5y_avg')
        if metric == 'net_margin':
            return stock.get('net_margin') or stock.get('net_margin_5y_avg')
        if metric == 'debt_ratio':
            return stock.get('debt_ratio')
        if metric == 'dividend_yield':
            return stock.get('dividend_yield')
        if metric == 'roe_volatility':
            return stock.get('roe_volatility')
        if metric == 'fcf_yield':
            fcf = stock.get('fcf_5y_sum')
            mc = stock.get('market_cap')
            if fcf is not None and mc:
                return fcf / 5 / (mc * 1e8)
            return None
        if metric == 'current_price':
            return stock.get('current_price')
        return None

    def _compare(self, value: float, op: str, threshold: float) -> bool:
        """比较操作符"""
        if op == 'lt':
            return value < threshold
        if op == 'le':
            return value <= threshold
        if op == 'gt':
            return value > threshold
        if op == 'ge':
            return value >= threshold
        if op == 'eq':
            return value == threshold
        return False

    def _validate_and_persist(self, result: dict, run_id: str,
                              forced_out: list[dict], current: list[dict],
                              candidates: list[dict],
                              analyses: Optional[dict] = None,
                              prev_add: Optional[list] = None) -> dict:
        """校验 LLM 输出 + 落库。

        校验规则：
        - 强制调出的股票必须调出（无论 LLM 想干嘛）
        - 调入的股票必须在候选池内
        - new_watchlist 不超过 watchlist_size
        """
        from src.models.ai_watchlist import (
            AiWatchlistDAO, AiWatchlistHistoryDAO, AiJournalDAO
        )
        from src.models.database import MarketIndexDAO

        candidate_codes = {c['code'] for c in candidates}
        forced_out_codes = {f['code'] for f in forced_out}
        current_map = {s['code']: s for s in current}

        actions = result.get('watchlist_actions', [])
        new_watchlist = result.get('new_watchlist', [])
        journal = result.get('journal', {})

        # 构建最终动作列表（强制调出 + LLM 动作，去重）
        final_actions = {}  # code → (action, reason)

        # 1. 强制调出优先
        for f in forced_out:
            final_actions[f['code']] = (
                'remove',
                f"硬规则强制调出: {', '.join(f['reasons'])}"
            )

        # 2. LLM 动作（不覆盖强制调出）
        for action in actions:
            code = action.get('code')
            if not code:
                continue
            if code in forced_out_codes:
                continue  # 强制调出已处理
            act = action.get('action', 'keep')
            reason = action.get('reason', '')
            # 调入必须在候选池
            if act == 'add' and code not in candidate_codes:
                logger.warning(
                    f"[复盘] 拒绝调入 {code}: 不在候选池"
                )
                final_actions[code] = ('remove', f"rejected: not in candidate pool")
                continue
            final_actions[code] = (act, reason)

        # 3. 落库
        action_date = now_cn().strftime("%Y-%m-%d")
        watchlist_dao = AiWatchlistDAO()
        history_dao = AiWatchlistHistoryDAO()

        for code, (action, reason) in final_actions.items():
            name = current_map.get(code, {}).get('name', '')
            if action == 'remove':
                watchlist_dao.remove(code, reason)
            elif action == 'add':
                # 从候选池找 name
                for c in candidates:
                    if c['code'] == code:
                        name = c['name']
                        break
                watchlist_dao.add(code, name, added_reason=reason)
            elif action == 'watch':
                # 观察态：留池，记观察项与期限（B6a 状态机）
                wu = next((a.get('watch_until') for a in actions
                           if a.get('code') == code), None)
                watchlist_dao.set_status(code, 'watch', reason, wu)
            elif action == 'keep':
                watchlist_dao.update_reviewed(code)
                # watch→core 回流：基本面确认无事，状态回到 core（B6a 状态机）
                if current_map.get(code, {}).get('status') == 'watch':
                    watchlist_dao.set_status(code, 'core', reason)

            history_dao.append(
                code=code, name=name, action=action,
                reason=reason, review_run_id=run_id, action_date=action_date
            )

        # 3b. 监控条件触发记录（B6/B7）
        monitor_triggered = self._check_monitor_conditions(current, analyses)
        if monitor_triggered:
            for t in monitor_triggered:
                history_dao.append(
                    code=t['code'], name=t['name'],
                    action='monitor_triggered',
                    reason=f"监控条件触发: {t['metric']} {t['operator']} {t['threshold']} (实际值 {t['actual_value']})",
                    review_run_id=run_id, action_date=action_date
                )

        # 4. 笔记落库 + 覆盖率校验
        if journal and journal.get('title'):
            market = MarketIndexDAO().get_latest()
            # 构造调入调出详情（code + reason）
            action_details = {
                a: [{'code': c, 'reason': r}
                    for c, (act, r) in final_actions.items() if act == a]
                for a in ('add', 'remove', 'keep', 'watch')
            }
            
            # B7 全覆盖校验：新池每只都应在 journal 正文出现，缺的记账不阻断
            content_md = journal.get('content_md', '')
            new_codes = {c for c, (a, _) in final_actions.items()
                         if a in ('add', 'keep', 'watch')}
            new_codes |= {s['code'] for s in current
                          if s['code'] not in final_actions}

            coverage_missing = check_journal_coverage(new_codes, content_md)

            if coverage_missing:
                logger.warning(f"[复盘] journal 未覆盖池内股: {coverage_missing}")

            # C3 数字抽检聚合：只读已落库 ai_analysis 中的 numeric_mismatch，
            # warn-only，不阻断落库
            mm_codes = []
            if analyses:
                for code, a in analyses.items():
                    items = (a or {}).get('numeric_mismatch') or []
                    if items:
                        mm_codes.append(code)
            if mm_codes:
                logger.warning(f"[复盘] 数字抽检偏离 {len(mm_codes)} 只: {mm_codes}")

            journal_dao = AiJournalDAO()
            # 跨期对照落库（分析师 critique #8）：本期 vs 上期矛盾显式记账
            cross_in = list(result.get('cross_period') or []) \
                if isinstance(result, dict) else []
            fast_drop = [
                {'type': 'fast_drop',
                 'message': f"{c} 上期新加本期即调出：当初调入理由是否站得住",
                 'severity': 'warning'}
                for c in (prev_add or [])
                if final_actions.get(c, (None,))[0] == 'remove'
            ]
            journal_dao.save(
                journal_date=action_date,
                run_id=run_id,
                title=journal.get('title', ''),
                content_md=journal.get('content_md', ''),
                market_snapshot=json.dumps(
                    {'indices': [{'name': m.get('index_name'),
                                  'value': m.get('current_value'),
                                  'change_percent': m.get('change_percent')}
                                 for m in (market or [])]}
                ),
                actions_summary=json.dumps({
                    'add': sum(1 for a, _ in final_actions.values() if a == 'add'),
                    'remove': sum(1 for a, _ in final_actions.values() if a == 'remove'),
                    'keep': sum(1 for a, _ in final_actions.values() if a == 'keep'),
                    'watch': sum(1 for a, _ in final_actions.values() if a == 'watch'),
                    'details': action_details,
                    'model': result.get('model') if isinstance(result, dict) else None,
                    'coverage_missing': coverage_missing,
                    'numeric_mismatch': {
                        'total': len(mm_codes), 'codes': sorted(mm_codes)},
                    'cross_period': cross_in + fast_drop,
                })
            )

        # 论文假设状态更新（复盘核验写回；无论文则跳过该 code）
        thesis_updates = (result.get("thesis_updates")
                          if isinstance(result, dict) else None)
        if isinstance(thesis_updates, list):
            from src.models.database import WatchlistThesisDAO
            for tu in thesis_updates:
                if not isinstance(tu, dict) or not tu.get("code"):
                    continue
                try:
                    updated = WatchlistThesisDAO.apply_updates(
                        tu["code"], tu.get("assumptions"), tu.get("red_lines"))
                    if updated:
                        logger.info(f"[复盘] 论文假设状态已更新: {tu['code']}")
                except Exception as e:
                    logger.warning(
                        f"[复盘] 论文状态更新失败（不阻断）{tu['code']}: {e}")

        return {
            "new_watchlist": [w['code'] for w in watchlist_dao.get_all()],
            "actions": dict(final_actions),
            "journal_date": action_date,
            "journal": journal,
        }

    def _load_recent_candidates(self, weeks: int) -> list[dict]:
        """加载最近 N 周 screening_result 去重"""
        from datetime import timedelta
        from src.models.database import ScreeningResultDAO, db_conn

        cutoff = (now_cn() - timedelta(weeks=weeks)).strftime("%Y-%m-%d")
        with db_conn() as conn:
            rows = conn.execute(
                "SELECT * FROM screening_result "
                "WHERE run_date >= ? "
                "GROUP BY code "
                "ORDER BY MAX(score) DESC LIMIT 50",
                (cutoff,)
            ).fetchall()
        return [dict(r) for r in rows]

    def _load_recent_analyses(self, stocks: list[dict]) -> dict[str, dict]:
        """加载最近一次 AI 分析（按 code）"""
        from src.models.database import StockAnalysisHistoryDAO
        dao = StockAnalysisHistoryDAO()
        analyses = {}
        for s in stocks:
            code = s.get('code')
            if not code:
                continue
            hist = dao.get_latest_for_code(code)
            if hist and hist.get('ai_analysis'):
                try:
                    parsed = json.loads(hist['ai_analysis'])
                    if parsed and parsed != {}:
                        # 合并 ai_trade_strategy 字段（生产代码写入 ai_analysis
                        # 时通常已包含 trade_strategy，但历史/测试数据可能拆分
                        # 存储，这里做兼容处理）
                        if 'trade_strategy' not in parsed and hist.get('ai_trade_strategy'):
                            try:
                                parsed['trade_strategy'] = json.loads(
                                    hist['ai_trade_strategy']
                                )
                            except (json.JSONDecodeError, TypeError):
                                pass
                        analyses[code] = parsed
                except (json.JSONDecodeError, TypeError):
                    pass
        return analyses

    def _inject_snapshot_financials(self, stocks: list[dict]):
        """注入 stock_snapshot 财务字段（PE/ROE/毛利率等，监控条件检查需要）"""
        from src.models.database import StockSnapshotDAO
        dao = StockSnapshotDAO()
        for s in stocks:
            row = dao.get_by_code(s['code'])
            if row:
                for field in ('pe', 'pb', 'roe', 'roe_5y_avg', 'gross_margin',
                              'gross_margin_5y_avg', 'net_margin', 'net_margin_5y_avg',
                              'debt_ratio', 'dividend_yield', 'roe_volatility',
                              'fcf_5y_sum', 'market_cap', 'current_price'):
                    if row.get(field) is not None:
                        s[field] = row[field]

    def _inject_history_roe(self, stocks: list[dict]):
        """注入历史 ROE（用于 ROE 同比判断）"""
        from src.models.database import FinancialHistoryDAO
        dao = FinancialHistoryDAO()
        for s in stocks:
            reports = dao.get_annual_reports(s['code'])
            if len(reports) >= 2:
                # reports 按日期降序，[0] 是最新年报，[1] 是去年
                s['_history_roe'] = {
                    'last_year': reports[1].get('roe'),
                    'this_year': reports[0].get('roe'),
                }
            else:
                s['_history_roe'] = None
