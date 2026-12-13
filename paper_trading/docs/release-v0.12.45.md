# v0.12.45 发布说明：修正“完全遵循”的机械执行 + 数据质量闸

> **勘误（2026-12-13，v0.12.46）**：执行上下文实际消费的是
> `ai_trade_strategy` 的结构化字段；`ai_analysis`（verdict/MOS/护城河等）
> 由 `value-cards` 研究卡展示，不作为子项目执行否决。v0.12.45 发布时
> “完全遵循母项目”的表述过宽，以 v0.12.46 与 `docs/value-strategy-8081.md`
> 为准。
>
> 发布：2026-12-13。用户指出：“完全按照母项目”不能变成抠字眼式机械执行；
> 子项目必须独立判断语义、边界与责任。本版修正 :8081 的数据质量/执行责任，
> 不添加 MOS/护城河等投资观点否决。

## 1. 修正内容

- 新增 `docs/decision-principles.md` + AGENTS 0.1：
  - 不抠字眼；先拆目标/边界/例外/责任；
  - 分析（母项目）与执行（子项目）分层；
  - 数据缺失/过期/区间异常 fail-closed；
  - 用户要求与硬风控冲突先说明，不静默绕过。
- :8081 保持“遵循母项目方向”，并恢复**数据完整性闸**：
  - 母 BUY 但 `buy_zone` 缺失 → 不交易（不能猜价格）；
  - 母 BUY 但现价与 `buy_zone` 偏离 >50% → 不交易，标记
    “数据口径/单位异常（fail-closed）”；
  - 缺失/过期/`ai_failed` → 不交易（原有）；
  - 不添加子项目 MOS/护城河/质量/持有期/周频投资否决。
- 保留账户执行风控：100 股、T+1、现金、单笔/仓位、涨跌停/停牌。
- :8081 `agent.local.yaml`：仅 `rebalance_enabled=false`，持续追踪母信息。

## 2. 研究/工具

- 影子价值组合 `strategy shadow-value`（只读）：
  - 母 BUY+buy_zone 变体：2026-07~12 +1.03% vs 沪深300 -16.10%、
    池子等权 -9.45%，MDD -6.48%；仅 9 个平仓，不能当结论；
- 因子 IC/组合排序：质量类正、成长/score 负；样本 5 个月，仅作线索；
- 文档：`decision-principles.md`、`shadow-value-20261213.md`、
  `factor-ic-20261213.md`、`research-program.md`。

## 3. 验收

- 全量 **1239 passed / 13 skipped**；
- 两实例同 tag v0.12.45；
- :8080 保持通用/自主；:8081 遵循母方向 + 数据质量/执行责任；
- release-gate / vendor / verify 见发布结果。

## 4. 边界

- 数据闸不是投资观点否决；只拒绝“无法确认价格/区间/时效”的坏数据；
- 研究结论不限制 :8081 执行母信号；
- 不因短期成绩改交易频率。

## 5. 发布结果

- :8080 release-gate **GO**（repo hygiene PASS、1239 tests）、verify **PASS**；
- :8081 vendor v0.12.45（母本地 commit `17fd73b`）、m3 red=0、verify **PASS**；
- :8081 `agent.local.yaml` 仅 `rebalance_enabled=false`；规则为“遵循母方向 +
  数据质量闸”，不是 MOS/护城河投资否决；
- 两实例统一 v0.12.45；周一 08:45/09:45 自动化已更新。
