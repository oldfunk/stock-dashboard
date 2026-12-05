# v0.12.19 发布说明：限价单不得越过限价（:8081 下单问题）

> 发布：2026-12-05。**下单正确性修复**：`PaperBroker` 对限价单直接做
> `limit ± slippage`，导致买单成交高于限价、卖单低于限价。:8081 历史 11 笔
> 订单全部越过限价；:8080 走 rqalpha，成交价等于限价，未受影响。

## 现象（:8081）

| order | 标的 | 方向 | 限价 | 旧成交价 | 越界 |
|---|---|---|---|---|---|
| 11 | 002215 | 买 | 6.68 | **6.69** | +0.01 |
| 9 | 000792 | 卖 | 22.90 | **22.89** | -0.01 |
| 10 | 603979 | 卖 | 49.30 | **49.29** | -0.01 |
| 1/2/4/5/7/8 | — | 买 | — | 限价 **+0.01** | 全部 |
| 3/6 | — | 卖 | — | 限价 **-0.01** | 全部 |

根因：`PaperBroker._apply_slippage(limit, direction)` 无条件加/减固定滑点，
`submit_order` 把它直接当成交价；限价单的语义是“不差于限价”。

## 修复

- `PaperBroker` 新增 `_fill_price(order)`：
  - 买入：`min(limit + slippage, limit)` ⇒ **≤ 限价**；
  - 卖出：`max(limit - slippage, limit)` ⇒ **≥ 限价**；
  - 无 `limit_price` 的旧路径保持原行为（当前实盘只下限价单）；
- 买入资金检查与最终成交共用同一价格，避免“检查价”和“成交价”不一致；
- 历史成交不回写（只影响新订单）；:8081 下一次下单（12-07 plan #29）起生效。

## :8080 对照

- :8080 当前执行底座是 **rqalpha**，orders 45–54 的 `filled_price` 全部等于
  `limit_price`，没有该问题；
- :8080 的 **legacy 执行路径**和 `PaperBroker` 共用本模块，已一并修复；
- :8080 回测走 `Backtester._exec_price`（T+1 开盘市价 ±0.01），不是限价单，
  与实盘限价成交保留 0.01 的口径差（测试已注明）。

## 验证

- 新增 `tests/test_limit_fill_price.py`：买 6.68→6.68、卖 22.90→22.90；
- 更新 `test_backtest_vs_simulated_live_tick_parity`：日期/方向/股数一致，
  价格允许 0.01 市价滑点差；
- 全量：**1171 passed / 13 skipped**；release-gate GO。

## 部署

- 子项目 v0.12.19 部署 :8080；
- **vendor v0.12.19 到 :8081**（母项目 `paper_trading` 子树）并重启
  `paper-trading-parent`，否则 :8081 的 PaperBroker 仍是旧逻辑。
