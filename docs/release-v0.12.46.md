# v0.12.46 发布说明：审计复核修复 + 数据/执行闸收口

> 发布：2026-12-13。上游：母项目 `stock-dashboard` 对子项目 v0.12.45 的审计
> （`docs/audit-review-paper-trading-v01245-20261213.md`，Issue
> `oldfunk/paper-trading#18`），以及审计分支 `muse/t86-wiring-fix` 的代码复核。
> 本版不改变策略方向：:8080 仍自主，:8081 仍遵循母 `ai_trade_strategy` 方向；
> 只修数据完整性/执行闸与已核实的执行 bug。

## 1. 母侧审计结论复核

五条发现逐条复核，**全部确认成立**并修复：

| 级别 | 发现 | 本版修复 |
|---|---|---|
| 高 | `buy_zone` 为 `unknown`/`N/A`/`合理区间`/`暂无` 或价格+市值混合文本时放行 | `classify_buy_zone` 区分价格/市值/无效；占位、否定、PE/PB 倍数一律 fail-closed；混合文本按价格部分校验 |
| 高 | 买入条件单未走母信号闸；AVOID 不取消已挂买入条件 | 挂单时 `_arm_conditions` 接 `buy_violation`；`ConditionRunner` 触发时再校验；母信号转非 BUY 时撤销已挂买入条件 |
| 中 | `parse_price_zone("PE 8-12")` 被当价格 | 估值倍数文本识别为 invalid；带“元”的价格表达式优先，避免误吞 PE/PB |
| 低 | `_held_trading_days` 只看 30 根日线，`min_holding_days=120` 会误锁仓 | 30 根覆盖不到建仓日时按 `min_holding_days` 补足；仍覆盖不到才放弃闸门 |
| 文档 | release 称 `ai_analysis`（verdict/估值/风险/论点）为权威，但执行上下文只注入 `ai_trade_strategy` | 明确执行口径以 `ai_trade_strategy` 为准；`ai_analysis` 用于价值研究卡展示，不额外作为子项目否决 |

## 2. 数据质量闸（修正后）

- 空区间、`N/A`、`unknown`、`暂无`、`无买入区间`、`不适用`、`暂不建议`、
  `观望`、`数据不足`、`PE/PB` 倍数等 → 不交易；
- 明确以“亿/市值”表述的区间无法对价，按已声明例外只校验母 signal；
- 价格+市值混合文本（如 `5.5-6.5元（市值50亿）`）→ 按价格部分校验；
- `元/股`、`/股`、`每股`、`低于系统估值基准9.33元` 等真实母库文本可解析；
- 现价与区间偏离 >50% → 不交易并标记数据口径/单位异常（沿用 v0.12.45）。

这不是投资观点否决：只拒绝“无法确认价格/区间/时效/信号”的坏数据，
不添加 MOS/护城河/质量/持有期/固定周频等子项目否决。

## 3. 执行闸

- 买入条件单与直接买入共用 `buy_violation`：signal、过期、区间、占位文本；
- 条件触发时由 `ConditionRunner` 再校验一次——条件过夜/母信号更新后不会
  带着旧 BUY 触发；
- 母信号转 HOLD/AVOID/分析失效时，`_arm_conditions` 会撤销已挂买入条件
  并在 `cancelled` 留痕；即使本批没有新条件也会复核；
- 卖出条件不受影响；AVOID 持仓的强制卖出仍在执行层补全。

## 4. 合并的审计分支

`origin/muse/t86-wiring-fix`（2026-11-18）复核后保留 5 项仍有效的修复：

- `_raw_has_today` 异常改为 fail-closed（data.db 不可读不再放行陈旧价 NAV）；
- `close_prices(require_today=True)`：NAV 只认当日 raw；
- `_submitted_keys` 只在真正提交框架后才占位（NOT_CREATED 不挡同跳重试）；
- `build_config(extra=...)` 禁止覆盖 `base/mod/extra` 顶层键；
- `aggregate_day_from_minutes` 回退只认上一交易日，缺 T-1 分钟线宁可失败。

`cli.py` 的 tick 写回取 main 已有实现（`apply_outcomes` + 策略归属），
不采用分支旧版 `mark` 写法。合并后全量测试见 §6。

## 5. 文档修正

- `docs/value-strategy-8081.md`：执行输入以 `ai_trade_strategy` 为准；
  `ai_analysis` 只用于研究卡；
- `docs/trading-strategy-doctrine.md`、`AGENTS.md` 同步边界；
- `docs/decision-principles.md` 增加占位/PE/混合文本与条件单同闸；
- `MOTHER_RULES` prompt 同步：买入条件同闸、不得编造价格区间。

## 6. 验收

- 全量 **1281 passed / 14 skipped**；
- 两实例同 tag v0.12.46；
- :8080 release-gate **GO**（1281 passed / 14 skipped；repo hygiene PASS；
  qfq 锚点不一致 warn、周末无成交/无计划/心跳非应跳时段 warn，均为已知黄项）、
  `verify-instance --expect 0.12.46` **PASS**；
- :8081 按 tag 干净 vendor（母仓 `bd2a4a4`）：母 gate **1716 passed**、
  vendor **1281 passed / 14 skipped**；重启后 `verify-instance --expect
  0.12.46` **PASS**、`m3 verify` red=0、`m3 daily-check` red=0；
- 过期条件单 #2（002215 sell，expiry 12-10）已用 `expire_due` 标 expired；
- `:8081` 当前 plan #34 全 hold、conditions=[]，本版不改变现有持仓；
- 生产本地 v0.12.44/45 vendor 提交已备份为 `backup/prod-v0.12.45-20261213`，
  不推 origin。

## 7. 边界

- 2026-12-13 母侧复核残留：无空格 `PE8-12`/`PB2.5-2.8` 仍可能被当价格；
  已由 **v0.12.47** 收口（Issue #19），不影响本版主闸；
- 不改变母项目代码；不反向改母项目；不手改 vendored 代码；
- 不因为审计标签直接合并：分支 diff、测试、影响面逐项复核后才接入；
- 研究结论仍不限制 :8081 执行母信号。
