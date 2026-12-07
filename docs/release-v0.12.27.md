# v0.12.27 发布说明：清仓安全重构（买入侧限额不再拦卖出）

> 发布：2026-12-07 凌晨（开盘前）。承接 v0.12.26 的单笔金额修复，按
> `docs/risk-control-design.md` 把“旧自研引擎时期”买断侧的几类限额
> 统一改为**买卖分账**：亏损熔断只停买入，卖出/止损/清仓不被预算、
> 单轮条数、审计型 basis 拦住。

## 变更

- `agent/loop.py`
  - 单轮 `max_orders_per_run` 只计买入；卖出不占单轮条数，`n_cap` 超限
    也只审计 hold，不丢卖出；
  - 账户回撤/日亏熔断进入 **sell-only**：待执行计划照常执行卖出，买入
    明确拒因；无 pending 时跳过本轮；
  - `require_basis` / 未知 basis 只强校验买入；卖出缺 basis 记 warning；
  - 单笔金额上限（v0.12.26）继续只限买入。
- `engine/runner.py`
  - 规则引擎：熔断时继续判定/执行卖出规则，买入返回“仅允许卖出”；
  - 日笔数、日成交额、冷却只约束买入；卖出不占买入预算；
  - 条件单：熔断时买入条件保持 `armed`，卖出条件继续执行；卖条件不占
    买入日预算。
- 新增 `tests/test_liquidation_safety.py`（6 项）：
  4 笔卖出不受单轮 3 笔上限、`require_basis` 卖出放行、熔断 sell-only、
  引擎卖出豁免预算/熔断、条件单卖出豁免预算/熔断。
- 同步更新 `docs/liquidation-safety.md`、`docs/risk-control-design.md`、
  开发计划 G2-5。

## 验收

- 全量：**1192 passed / 13 skipped**；
- 盘前 plan #37 三笔卖出 dry-run / 副本入队排练全部通过；
- `:8080` 部署后跑 release-gate + verify-instance（见 WORKER T167）。

## 边界

- 交易所约束（T+1、涨跌停、停牌、整手、可用持仓）不变；
- 价格偏离/无基准 fail-closed 保留；
- 固定金额 → NAV%/ADV（G2-6）与卖出切片（G2-7）是执行质量升级，
  不在本次开盘前硬塞；本次只做“卖出不被拦”的安全重构。
- 回滚：回退 v0.12.26 即可；无账本迁移、无配置迁移。
