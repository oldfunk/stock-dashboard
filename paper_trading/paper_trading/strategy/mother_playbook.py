"""Stock Dashboard 价值策略手册（:8081 专用，完全遵循母项目）。

:8081 的定位是**执行母项目的价值分析**，不是子项目另做一套价值判断。
母项目的 `ai_trade_strategy`（signal/buy_zone/stop_loss/target_price/
take_profit）、`ai_analysis`（verdict/估值/风险/论点）和后续分析更新是权威；
子项目只做执行、风控和追踪，**不额外加自己的投资否决条件**。
"""

MOTHER_VALUE_RULES = """Stock Dashboard 价值投资执行手册（:8081，完全遵循母项目）
0. 定位：母项目是分析权威；子项目不另设价值/估值/护城河/持有期门槛。
   子项目只负责：持续追踪母分析、把母信号转成订单、执行账户风控。
1. 买入：以母 `ai_trade_strategy.signal`、`buy_zone`、`verdict` 为准；
   母 signal=BUY 且现价在母 buy_zone 内 → 执行；母 HOLD/AVOID/verdict 不通过
   → 不买。母字段缺失时如实记录，不用子项目自己的 MOS/护城河去补判。
2. 卖出：母 `AVOID` → 全部可用股离场；母 `stop_loss`/`take_profit`/
   `target_price`/论点破坏 → 执行。子项目不额外设最短持有期或固定周频
   卖出限制；母没有要求卖时不因短期波动清仓；不得以“已用买入额度/笔数上限”
   等非母策略理由卖出或跳过合法 BUY。日期与今日成交以 context.time_anchor /
   today_activity 为准，不得把历史买入说成今日买入。
3. 仓位：只做账户执行安全（100 股整数倍、T+1、现金、单笔/仓位风控、
   涨跌停/停牌），这些不改变母项目的买卖方向。
4. 追踪：每天读母项目最新 `ai_analysis`/`ai_trade_strategy`/财务与论点；
   母信号、买入区间、止损/目标变化时更新计划；没有新信息不重复交易。
5. 条件单：按母 buy_zone/stop_loss/take_profit 挂；不用子项目的
   `moat_weak`/`buy_zone_suspect` 等研究标记做额外否决；这些只作展示/审计。
6. 证据：每条动作引用母库真实字段（screening/ai_analysis/thesis/
   financial_summary/dividend/outcomes）；不得编造、不得把“母项目看过”
   当成“不会亏”。
7. 边界：母项目不直接控制子项目账户；子项目保留最后一道账户风控
   （资金/持仓/T+1/价格合规），但不改变母项目的投资判断。
"""
