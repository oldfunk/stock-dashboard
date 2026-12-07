# v0.12.29 发布说明：G2-6 风控预算规模化 + G2-7 卖出切片

> 发布：2026-12-07 凌晨。把“旧自研引擎时期”的固定金额/单笔卖出模式
> 再往前推一层：单笔买入改为 **NAV% + 绝对护栏**；大额卖出按 ADV
> 参与率切片、跨 tick 执行，而不是一次性砸盘或被固定金额挡住。

## G2-6：单笔买入 = NAV% 为主

- `RiskManager` 新增 `max_single_order_pct_nav` / `floor` / `ceiling`：
  `cap = min(ceiling, max(floor, NAV × pct))`；`pct=0` 退回旧固定上限。
- 现网配置：`pct=10%`、`floor=5,000`、`ceiling=500,000`；
  `agent.max_order_value` 作为绝对护栏（500,000），不再单独决定单笔预算。
- AI prompt 显示实际生效上限（`_prompt_order_cap`），不再让模型看到
  与风控不一致的“绝对护栏”。
- 10 万账户单笔 ≈1 万、100 万 ≈10 万、1,000 万封顶 50 万；受仓位上限
  （30%）与现金约束继续约束。

## G2-7：卖出切片

- 新增 `engine/sell_slicing.py`：
  - `average_volume` / `sell_slice_plan`：按 `ADV × participation`
    拆子单，量合计不丢，offset 按分钟递增；
  - `enqueue_sell_plan`：写 `rq_intents`，`not_before` 控制跨 tick。
- `rq_intents` 的 `detail.not_before` 生效：`pending` 只返回已到点子单；
  未到点的子单不会在同一 5 分钟会话里被一次性执行。
- Agent / 规则引擎 / 条件单的 rqalpha 卖出都接切片；默认参与率 10%，
  `sell_participation=0` 可关闭。买入不受影响。
- 现网 plan #37 三笔卖出（600/200/400）远小于 ADV×10%，仍为单笔，
  不改变明天成交路径。

## 验收

- 新增/扩展 `tests/test_liquidation_safety.py`：NAV% 上限、切片总量/偏移、
  `pending(not_before)`、Agent/引擎切片入队；
- 全量：**1197 passed / 13 skipped**；
- `:8080` 部署 v0.12.29：release-gate **GO**（1197 passed / 13 skipped），
  verify-instance **PASS**（开盘前 2 WARN）；
- 盘前副本排练：`cap@100k=10000`、`cap@1m=100000`；三笔 SELL 仍全部入队
  （ADV 远大于 10% 参与率，不触发切片）；切片关闭/开启路径均有测试。

## 边界

- 切片只覆盖 rqalpha 路径；legacy 直撮仍整单（生产 executor=rqalpha）。
- `sell_participation` 是“执行质量”参数，不改变“该不该卖”；
- 交易所约束（T+1/涨跌停/停牌/整手/可用持仓）不变；
- 回滚：`sell_participation: 0` + `max_single_order_pct_nav: 0` 即回旧口径。
