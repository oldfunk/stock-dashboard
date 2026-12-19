# 周度运行报告与下一步迭代方向（2026-12-19）

> 范围：2026-12-14（周一）→ 2026-12-18（周五）五个交易日 + 周末巡检。
> 数据来源：生产只读 DB/脚本、Q0、`paper_weekly_audit`、`paper_execution_quality`、`data_quality_report`、`logs/preflight.log`、git 账本。
> 结论：采集/调度/数据层稳定，Q0 PASS；本周主要问题集中在 AI 自选池稳定性、纸盘计划质量、以及两处“检查/上下文”盲区。

## 1. 结论摘要

- **运行**：5/5 个交易日 `run_log.completed`；每日 5527 只全市场；`daily_close` 5527/5527；Q0 **PASS**（仅 12-16 AI 19/20 WARN）；三端口 200；每日备份 `integrity ok`；生产 vendor **v0.12.49**。
- **AI**：TopN 选中股 99/100 成功（12-16 600211 失败，候补 603998 补位成功）；**自选池 8/20 成功、12 次失败**，失败全是 LLM 返回后 `InvalidOperation: [<class 'decimal.ConversionSyntax'>]`。根因已定位到 `_enforce_intrinsic_discipline` 对文本估值直接 `Decimal`，修复+3 测试已完成，本轮 gate 通过并已部署/验证。
- **纸盘**：3 笔成交（买 2 / 卖 1），费用 15.38 元，换手 4.01%；NAV 97,222.35 → 97,264.97（周 +0.04%），HS300 同期 +0.02%，周超额约 +0.02pp；当前持仓 2 只（002215 100、002648 100），仓位约 3.4%，现金 93,981.97。
- **异常**：12-16 plan #36 在母信号 **BUY 且在买入区间内** 时以“已用买入额度”为由清仓 002215，次日 #37 又买回；15 只计划池漏掉 rank18/20 的 BUY。已提 `paper-trading#21`（执行层/计划质量，不改母策略）。
- **运维**：08:20 preflight 12-14..18 每天假 FAIL（默认查下一交易日、当日计划未生成）；修复已并入 main，gate 通过并部署，`stock-dashboard#19` 已关闭。
- **研究**：本周无新母策略研究结论；H-003/H-004 停在 12-13，R6 仍 blocked；子项目影子组合成本压力只反馈；Q2 12/26 到期、Q3 12/15 已开始、Q4 12/22 开始。

## 2. 运行状况

| 项目 | 结果 |
|---|---|
| `stock-dashboard.service` / `paper-trading-parent.service` | active / active |
| `:9527 / :8081 / :8080` | 200 / 200 / 200 |
| 母侧 cron | 16 条齐全 |
| 生产 main / vendor | 周报数据基线 `52cbc47d` → 修复后 `9fefcb5` / **paper-trading v0.12.49** |
| 门禁基线 | 母 **1723** / vendor **1295**（含本轮 preflight 4 + Decimal 3 测试） |
| 备份 | 12-16、12-17、12-18 每日 `integrity ok`，`removed 0` |
| `:8081 verify-instance --expect 0.12.49` | PASS（非交易日 minute/prices 两条 WARN） |
| 市场状态 | 12-14..18 均为 `risk_off`（Q0） |

## 3. 流水线与 AI 分析

### 3.1 每日流水线

| 日期 | run | 状态 | 7 门保存/选中 | TopN AI | 自选池 ok/fail | 候补 | daily_close | Q0 AI |
|---|---|---|---:|---:|---:|---|---:|---|
| 12-14 | `20261214_153001` | completed | 27 / 20 | 20/20 | 1 / 3 | -- | 5527 | 20/20 |
| 12-15 | `20261215_153022` | completed | 26 / 20 | 20/20 | 2 / 2 | -- | 5527 | 20/20 |
| 12-16 | `20261216_153004` | completed | 26 / 20 | 19/20 | 2 / 2 | 1 ok | 5527 | **19/20 WARN** |
| 12-17 | `20261217_153000` | completed | 27 / 20 | 20/20 | 1 / 3 | -- | 5527 | 20/20 |
| 12-18 | `20261218_153021` | completed | 27 / 20 | 20/20 | 2 / 2 | -- | 5527 | 20/20 |

- AI 批次窗口 15:30 起，结束约 16:50–17:22；`pipeline_progress` 每日 `ai_total=24`（Top20 + 4 自选池：000504/002582/600418/920186）；12-16 候补 603998 另计 1 次尝试。
- `analysis_history` 每日 21/22/23/21/22 条；`ai_analysis_log` 每日 21/22/22/21/22 条。
- 12-16 候补 `603998`（source=reserve）成功（106s），`run_log.analyzed_count=22`；但 Q0 仍按 `selected_for_ai=1` 判 19/20，候补不消除 Q0 WARN。

### 3.2 AI 尝试台账（12-14..12-18）

| 来源 | 尝试 | 成功 | 失败 | 成功率 |
|---|---:|---:|---:|---:|
| topn | 100 | 99 | 1 | 99% |
| watchlist | 20 | 8 | 12 | 40% |
| reserve | 1 | 1 | 0 | 100% |
| **合计** | **121** | **108** | **13** | **89.3%** |

失败分布（全部为 LLM 返回后处理异常，除 600211 为“分析失败”）：

| 代码 | 来源 | 失败次数 | 日期 | 原因 |
|---|---|---:|---|---|
| 000504 南华生物 | watchlist | 5 | 12-14..18 | `decimal.ConversionSyntax` |
| 002582 好想你 | watchlist | 4 | 12-14/16/17/18 | `decimal.ConversionSyntax` |
| 600418 江淮汽车 | watchlist | 3 | 12-14/15/17 | `decimal.ConversionSyntax` |
| 600211 西藏药业 | topn | 1 | 12-16 | 分析失败 |

- 根因：`src/analyzer/ai_analyzer.py::_enforce_intrinsic_discipline` 对 `intrinsic_value` 三档直接调用 `exact()`（`Decimal(str(value))`）。母 prompt 规则 7/15 明确要求信息不足/C 级写“数据不足，估值参考性有限”或 `unknown`，文本非数值时 `Decimal` 抛 `InvalidOperation`，把整只分析杀掉。已在生产用 000504 合成输入复现（`ERR InvalidOperation`）。
- 修复：`35fa230` 给 `roic_5y`/`fcf_5y`/三档估值加安全转换，非数值跳过 C1/C2 标注、不抛异常；新增 3 条测试。本轮 gate 通过后已部署并重启。
- 结论：TopN 100/100 消失的超时问题已被 `2/3/300/40/4` 参数和候补机制控制住；下一可靠性重点是自选池，不是主池。

### 3.3 信号分布

- 选中股 BUY：12-14 **4**、12-15 **4**、12-16 **3**（另有 1 个 EMPTY）、12-17 **4**、12-18 **4**；其余以 AVOID（每日 12–15）和 HOLD（1–4）为主。
- 反复出现的 BUY：**002215 诺普信、002648 卫星化学、002128 电投能源、600398 海澜之家**。
- 注意到 002128（rank 18）和 600398（rank 20）不在 :8081 plan 的 15 只 symbols 内：`mother_scheme.universe_limit=15`，而母 `selected_for_ai=20`。本周 plan #37/#38/#39 因此只看到 top15 的 BUY，漏掉 rank18/20。

## 4. 纸盘 :8081

### 4.1 计划与成交

| 计划 | plan_date | 状态 | 动作/成交 |
|---|---|---|---|
| #34 | 12-14 | done | 15 hold；0 成交 |
| #35 | 12-15 | done | 全 hold；0 成交；理由称“已用 1 笔买入额度”（实际无成交） |
| #36 | 12-16 | done | 1 sell：002215 100@6.79（09:31）；其余 hold |
| #37 | 12-17 | done | 2 buy：002215 100@6.77、002648 100@25.46（09:30） |
| #38 | 12-18 | done | 全 hold；0 成交；摘要称“今日已买入、T+1” |
| #39 | 12-21 | pending | 全 hold；0 条件单；摘要仍称“今日已买入、T+1” |

本周 3 笔成交：

| 日期 | 代码 | 方向 | 数量 | 成交价 | VWAP 偏离 | 费用 | 策略归属 |
|---|---|---|---:|---:|---:|---:|---|
| 12-16 | 002215 | 卖出 | 100 | 6.790 | +10.1 bps | 5.3463 | S-BASE-v1 |
| 12-17 | 002215 | 买入 | 100 | 6.770 | +51.7 bps | 5.0068 | Stock Dashboard 价值 |
| 12-17 | 002648 | 买入 | 100 | 25.460 | -28.5 bps | 5.0255 | Stock Dashboard 价值 |

### 4.2 绩效

- NAV：12-11 97,222.35 → 12-18 **97,264.97**（周 +0.04%）；12-14 97,224.35 → 12-18 97,264.97（周度审计 +0.04%）；成立以来 -2.735%。
- 基准：HS300 12-11 3989.751 → 12-18 3990.696（+0.02%）；本周纸盘超额约 +0.02pp。
- `paper_performance` 12-09→12-18：纸盘 +0.05% / 基准 -0.13% / 超额 **+0.18%**；`research_attrib.log` 12-12..12-18：total +0.0418%、excess +0.2308%、drift_signals=[]。
- 周度审计：5 份计划、买 2 / 卖 1 / 持有 87、兑现率 100%、0 拒单、0 未兑现；费用 **15.38 元**、成交额 3,902 元、换手 **4.01%**。
- 当前持仓：002215 100（成本 6.82）、002648 100（成本 25.51）；现金 93,981.97；市值 3,283；仓位约 **3.4%**（现金 96.6%）。

### 4.3 计划质量异常（非资金大问题，但纪律问题）

- **plan #36 在母信号 BUY 且 6.79 在买入区间 5.50-7.00 内时清仓 002215**，理由是“今日已用 1 笔买入额度……选择清仓离场”；同一 plan 的 `summary_meta.issues` 已发现“摘要称买入但 actions 无买入”，sell 仍保留。次日 #37 又按母信号买回 002215。
  - 002215 往返：卖 6.79 / 买 6.77，价差 +2 元，但双边费用约 10.35 元 + 卖出印花税 0.34 元，净约 -8.35 元，且 12-16 空仓一天。
  - #35 也出现“已用 1 笔买入额度”臆测（实际无成交）。#36 生成于 12-15，早于 v0.12.48 隐藏 n_cap 修复；需在 v0.12.49 下确认是否仍可复现。
- **日期/T+1 语义混乱**：#38/#39（v0.12.49 之后）仍称“今日已买入 002215/002648 各 100 股，T+1 不可再买”，但实际买入在 12-17；#39 是 12-21 的 pending 计划。未造成成交，但说明 LLM 对 plan_date/asof/entry_day 的“今天”理解不可靠。
- **计划池 15 vs 母池 20**：`universe_limit=15` 漏掉 rank18/20 的 BUY，需母/子确认契约。
- 已提 `paper-trading#21`；建议卖侧纪律（BUY/HOLD 且无 stop/target/AVOID/论点破坏时拒绝常规清仓）+ 摘要“额度”断言校验 + 日期上下文明确。

## 5. 数据质量与运维

- Q0 **PASS**：5 个交易日 run completed、screening 20、AI 20/20（仅 12-16 19/20 WARN）、daily_close 5527、F1=ok、market_state=risk_off。
- 数据：snapshot 5527、sector_null 6、financial_missing 0、kline_missing 13（allowlist）、`sh000922` 最新 12-18、`stale_by_prefix={'002':1}`、`dc_missing=0`。
- `data_quality_report`：daily_close 覆盖率 100%（7 个交易日）；financial_summary 5527，`roic_5y` 5426（98.2%）、`fcf_5y`/`roe_10y` 100%；K 线最新日 63 只（轮换池设计）；5 只 >30 日未更新（002717/002731/301139/688121/688496）；2026-10 分析缺口仍保留“不重建”。
- 备份：12-16/17/18 每日 `integrity ok`；12-16 无持仓，`nav_close_mother` 跳过 NAV（`nav_history` 17:45 仍有一行）。
- **preflight 假 FAIL**：`logs/preflight.log` 12-14..18 每天 `target=下一交易日`、`无计划`、`FAIL`；issue `stock-dashboard#19`。修复分支 `f08d7d5d`（今天开市则查今天、否则下一交易日；hold 不再报未知 action；未来目标缺计划 WARN）+ 测试 4 已并入 main（`9fefcb5`），gate 通过并部署；生产 `preflight --strict` 实测 PASS（today=12-19、target=12-21、plan #39 pending），`#19` 已关闭。
- 审计注意力项 `stock-dashboard#18` 仍开：开工必读三件套约 **463KB**（handoff 94.5KB + iteration-log 333.2KB + architecture 35.6KB），本地 main 落后 `origin/main` 218 个提交，worktree 有 prunable。

## 6. 子项目 / vendor / 审计

- v0.12.47：收口无空格 PE/PB 残余（`paper-trading#19` 关闭）；v0.12.48：移除自研 L2 隐藏 `n_cap`（:8080 近 10 日 127 条 hold 假“超出单轮处理上限 8 条”，历史曾挡 buy+sell，不是 rqalpha L1）；v0.12.49：修空仓时 `verify-instance` 假 FAIL（12-16 清仓后 `minute_bars=0`）。
- 当前生产 v0.12.49，母仓按 tag 干净 vendor；货币/执行/仓位/风控保留，v0.12.48/49 分类均为自研 L2 编排/验收脚本 bug。
- 审计流程：`subproject-protocol.md` §7.5 已加“审计/复核提交不得直接合 main，先 review 分支 + 母侧复核 + gate/verify 证据”。本周审计修复均已复核。
- 新开 `paper-trading#21`（plan #36 卖侧/额度/T+1/15-20 池）；`stock-dashboard#19` 已关闭；`stock-dashboard#18` 为文档上下文/仓库卫生。

## 7. 研究 / 策略进展

- 本周无新母策略研究结论；S-BASE-v1 仍为草案；H-003/H-004 停在 12-13 初步（评分不预测 20/60 日超额、中性后方向不稳定、80-90 档 -5.5pp 但 ≥90 不差；PIT 审计剔除跳变后结论不变）。
- 120/250 日样本仍不足（候选最早 run 2026-07-08，前瞻窗口跨 2027 年）；H-004b 初步已完成（控制估值/质量/规模/行业/日期后 80-90 档仍 20 日 -7.62pp、60 日 -19.74pp；见 §10）；PIT 总回报/全市场对照/样本外未做。
- 子项目影子组合成本压力（只反馈，不改母策略）：双边滑点 0.01 元 BUY+zone +0.87%、0.10 元 -2.67%；buy_zone 过滤在样本内降低回撤但收益对成本敏感，不能当 alpha。
- R6 不可变快照仍 blocked；Q2 研究窗口 12-26 到期；Q3 纸盘纪律 12/15 已开始；Q4 产品化 12/22 开始。

## 8. 下一迭代方向

### P0（周一 12-21 开盘前 / 下一 AI 批次前）

1. **preflight 修复已部署（完成）**：`feature/preflight-today-target` 并入 main（`9fefcb5`），生产 gate 母 **1723** / vendor **1295** 通过，`git pull` + 手动 `preflight --strict` 实测 PASS（today=12-19、target=12-21、plan #39 pending），`stock-dashboard#19` 已关闭。
2. **Decimal 守卫已部署（完成）**：`src/analyzer/ai_analyzer.py` 修复 + 3 测试（`35fa230`），重启 `stock-dashboard.service`，生产 3 条回归测试通过；周一 16:00 AI 批次核对 000504/002582/600418 自选池失败是否清零。
3. **周一观察**：plan #39（12-21）全 hold；09:30 tick、16:00 AI 批次、17:45 新计划；重点看自选池成功数、候补、新增 BUY、计划池是否仍 15 只。

### P1（下周，纸盘纪律/Q3）

4. **:8081 计划质量**：跟进 `paper-trading#21`。卖侧纪律：母 BUY/HOLD 且无 stop/target/AVOID/论点破坏时拒绝常规清仓/臆测额度；摘要/理由与实际 orders/fills 一致；明确 plan_date/asof/entry_day 的“今天”；验证 v0.12.49 后 #36 类行为是否复现。
5. **15 vs 20 只执行池**：确认 :8081 是有意只看 top15，还是应覆盖母 selected 20；若覆盖 20，同步 `universe_limit`、prompt、风控与测试。
6. **仓位/暴露**：本周仓位仅 3.4%，BUY 只买 100 股；与 Q3 风险预算/单笔上限/NAV 目标对齐，避免“信号 BUY 但实际近似空仓”。不因短期收益改策略，先补规则/审计。
7. **Q3 纸盘纪律验收**：每周固定跑 `paper_weekly_audit`、`paper_execution_quality`、`research_weekly_attribution`、`paper_performance`；覆盖 C0 dry-run、执行质量、风险预算、B1 连续 10 日无人工干预。
8. **AI 可靠性**：自选池失败去重/告警（连续失败 2 日提示）；候补/Q0 口径（12-16 reserve 成功但 Q0 WARN 是否符合预期）；500/超时统计。

### P2（研究与 Q4）

9. **H-004b（已有 12-19 初步）**：80-90 档控制 EP/BP/ROE/毛利/净利/负债/规模/行业/日期后仍负（20 日 -7.62pp、60 日 -19.74pp），不是估值质量代理；下一步样本外、120/250 日、是否只是 10-12 月片段。
10. **PIT 总回报 / 全市场对照**：按公告日重建总回报；全市场需更完整 K 线覆盖，不能拿轮换池冒充；120/250 日等 2027 年数据。
11. **Q2 收尾（12-26）**：R6 仍 blocked，写清“不可变快照/重跑”未完成项与替代证据；S-BASE-v1 仍不因短期分数改阈值/仓位。
12. **上下文/仓库卫生（stock-dashboard#18）**：handoff 收敛到 ≤100 行并归档历史；iteration-log 按月拆分+索引；开工必读预算检查；prune worktree、ff 本地 main、清理 3 个未合并旧分支前留证据。这直接对应“长上下文导致注意力不足”。

### 明确不做

- 不接真实账户、不自动真实下单；不改交易频率；不用新闻触发交易；
- 不在无研究备忘录/样本外证据前改 S-BASE-v1 阈值、仓位或新增策略；
- 不因审计标签绕过 review；不把生产本地 vendor 提交直接推 origin。

## 9. 复现与证据命令

```bash
# 母仓（生产 worktree）
.venv/bin/python scripts/q0_acceptance.py
.venv/bin/python scripts/paper_performance.py --limit 8
.venv/bin/python scripts/paper_weekly_audit.py --start 2026-12-14 --end 2026-12-18
.venv/bin/python scripts/paper_execution_quality.py --limit 10
.venv/bin/python scripts/data_quality_report.py --days 7
cat logs/preflight.log

# AI 尝试台账（只读 DB）
sqlite3 data/db/stock_dashboard.db \
  "SELECT substr(created_at,1,10) d,status,source,COUNT(*) FROM ai_analysis_attempt
   WHERE substr(created_at,1,10) BETWEEN '2026-12-14' AND '2026-12-18'
   GROUP BY 1,2,3 ORDER BY 1,2,3;"

# 纸盘
sqlite3 paper_trading/paper_account.db \
  "SELECT id,plan_date,status FROM agent_plans WHERE plan_date BETWEEN '2026-12-14' AND '2026-12-21';"
```

## 10. 12-19 迭代2 补充

- **上下文/仓库卫生（#18）**：`iteration-log.md` 拆为 `docs/iteration-log/2026-{08,09,10,11,12}.md` + 1KB 索引 + `preface.md`；`handoff.md` 349 行/94.5KB → **41 行/9.5KB**，旧内容迁 `docs/handoff-archive-2026.md`；必读总量 **96.9KB**（≤120KB）；新增 `scripts/check_context_budget.py`+4 测试；prunable worktree 已清、本地 main ff；3 个旧未合并分支各有 1 个独有提交，保留留证。
- **纸盘周度合规审计**：`scripts/paper_weekly_audit.py` 新增母库只读信号加载/`plan_compliance`，本周检出 **卖侧违背 1 笔（plan #36 002215）**、**计划池漏 selected BUY 7 个**；+4 测试；子项目修复仍走 `paper-trading#21`。
- **H-004b 初步**：控制 EP/BP/ROE/毛利/净利/负债/规模/行业/日期后，80-90 档 20 日 **-7.62pp**（CI -9.79~-5.26）、60 日 **-19.74pp**（CI -30.24~-13.75），不是估值/质量代理；样本内 57 只/5 个月仅线索，不改 S-BASE-v1。报告 `docs/h-004b-20261219.md`。
- **验证**：目标测试 15 passed；生产 gate 母 **1734** / vendor **1295** 通过；项目脚本已同步生产；`stock-dashboard#18` 关闭。
