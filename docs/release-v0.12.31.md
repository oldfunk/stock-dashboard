# v0.12.31 发布说明：策略归因（当前归属）+ 数据口径定稿

> 发布：2026-12-07 凌晨。G3 起步：日报/周报新增**按策略归因**（当前归属
> 近似，边界显式）；同时把 qfq/raw 双源决策写成 `docs/data-caliber.md`。

## G3-1a 策略归因

- 新增 `strategy/attribution.py`：
  - 标的→策略取 `strategy_alloc_pos` **最近一次买入归属**；
  - 按策略汇总买入/卖出金额、费用、净现金、当前持仓数/市值/浮动盈亏；
  - 找不到归属的进 `unassigned`，不猜、不填 0；
  - 明确标注“历史换手不追溯、成交现金口径、持仓成本口径”。
- `report daily/weekly` 新增 `strategy_attribution` 字段。
- 新增 `tests/test_strategy_attribution.py`。

## G3-3 数据口径定稿

- 新增 `docs/data-caliber.md`：决策为 **双源保留 + 门禁 + parity 隔离**：
  - 执行/AI/NAV 继续 `auto`（母库 qfq 优先、本地 qfq 兜底）；
  - 分钟 raw 只用于执行，不用来给日线 NAV 估值；
  - 引擎 parity 必须同源或显式 `--source raw`；
  - `data qfq-check` 进发布/研究前置；warn/bad 必须在报告里写明；
  - 不自动改历史、不填 0。

## 验收

- 全量：**1200 passed / 13 skipped**；
- 日报/周报接口仍只读，不写账本；
- 归因当前为“最近买入归属”近似，精确历史归因见 G3-1b（order/fill 加 strategy）。

## 边界

- G3-1a 不是完整 PnL 归因；同一标的历史换策略时不追溯；
- 归因只读，不改变策略/额度/下单；
- 回滚：删除 `strategy_attribution` 字段不影响其他报告。
