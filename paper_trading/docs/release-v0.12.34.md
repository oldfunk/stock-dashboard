# v0.12.34 发布说明：计划摘要声称买卖必须有对应 action

> 发布：2026-12-08 凌晨。12-08 :8081 plan #30 摘要写“今日仅执行1笔买入：
> 诺普信(002215)100股”，但 actions 里 002215 是 `hold`——摘要与 actions
> 不一致。计划本身没有买入，执行不会下单；但摘要会误导人。

## 修复

- 新增 `plan_summary_issues(summary, actions)`：摘要里带 6 位代码的
  “买入/卖出”子句，必须在 actions 中有同方向动作；
- 新增 `deterministic_plan_summary(actions)`：只写 actions 真实存在的买卖，
  绝不写 hold；
- `_plan` 保存前校验；不一致时降级为确定性摘要，并写
  `summary_meta.source=deterministic / issues / original`；
- `ai:plan` 审计流水带 `summary_meta`。

## 验收

- 新增 `test_plan_summary_claim_must_match_actions`；
- 全量 **1210 passed / 13 skipped**；
- 只改摘要文案，不改 actions/orders/fills；计划执行路径不变。

## 边界

- 已存在的 plan #30 摘要仍是旧文案（pending，actions 全 hold，不会下单）；
  本版只保证新生成的计划不再出现该类不一致；
- 回滚：本版无配置/数据迁移。
