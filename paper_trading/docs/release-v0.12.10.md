# v0.12.10 发布说明

> 发布：2026-12-04。补丁版本：修复 `basis` 简写导致 :8081 买入连续被拒，
> 以及“已入队待执行”摘要被误判返工。

## 问题 1：`ai_trade_strategy.*` 被当成未知字段

`:8081` 12-02/12-03/12-04 的计划买入 `002215` 都带：

```json
"basis": ["screening.score", "screening.pe", "screening.roe",
          "ai_trade_strategy.signal", "ai_trade_strategy.buy_zone"]
```

模型把上下文里的 `screening.ai_trade_strategy` 写成了顶层
`ai_trade_strategy.*`；`_basis_known` 只认 `screening` 前缀，于是连续
“拒绝：basis 含未知数据字段”，买入一直没执行。

修复：`_normalize_basis` 把 `ai_trade_strategy.*` 规范化为
`screening.ai_trade_strategy.*`，审计记录指向真实上下文；白名单本身不放宽。

## 问题 2：已入队摘要被误判为“完成态买入”

`:8080` 12-03 的摘要 `买入002192已入队待执行` 被
`summary_issues` 判成“买入完成态但无成交”，触发一次不必要的 AI 返工，
最终降级确定性摘要。修复：`已入队/待执行` 从句不再按完成态检查。

## 测试

- `ai_trade_strategy.signal` → `screening.ai_trade_strategy.signal` 且
  `_basis_known` 为真；
- `买入002192已入队待执行` 不再触发 summary 返工；
- 全量：**1144 passed / 13 skipped**。

## 边界

- 不改交易/账本/撮合；只改 basis 规范化与摘要校验；
- 12-04 的 :8081 计划 #28 已生成，母项目需 vendor v0.12.10，或对 pending
  计划做一次等价的 basis 前缀修正（见事故/运维记录）。

## 发布结果（2026-12-04）

- tag：`v0.12.10`（commit `9a81959`）
- Release：https://github.com/oldfunk/paper-trading/releases/tag/v0.12.10
- `:8080` 已部署 `0.12.10`；`release-gate` GO；1144 passed / 13 skipped；
- `:8081` 仍 v0.12.8，但 **12-04 计划 #28 的 basis 已按 v0.12.10 规则修正**
  （`ai_trade_strategy.*` → `screening.ai_trade_strategy.*`，仅审计字段，
  不改 action/volume/price；已备份 `pre-plan28-basis-20261204` 并写
  `op_log[plan:basis-fix]`）；12-04 09:30 应能通过 basis 闸；
- 母项目 vendor v0.12.10 后，后续新计划不再需要手工修 basis。
