# v0.12.17 发布说明：G2 撮合细化 v1（默认关闭）

> 发布：2026-12-05。按 `docs/matching-refinement.md` 实现 **G2-1（纯函数）
> + G2-2（legacy 路径接线）**：成交量参与率、一字板/涨跌停排队近似。
> **默认 `max_volume_participation=0.0`，生产行为不变**；只有显式配置 >0 才生效。

## 新增能力

- `paper_trading/engine/matching.py`（纯函数）：
  - `validate_rate`：参与率必须 `[0, 1)`，非法配置直接抛错，不静默回退 0；
  - `check_buy_volume`：买入量 ≤ `floor(当日量 × rate / 100) × 100`；
    缺失/为 0 的当日量 **fail-closed 拒买**；`rate=0` 关闭；
  - `locked_limit_reason`：买入价在涨停且参考收盘仍在涨停 ⇒ 保守拒买；
    卖出价在跌停且参考收盘仍在跌停 ⇒ 保守拒卖；
  - `limit_pct_for`：10% / 20%（300/688）/ 30%（8/4）统一来源。
- `PaperBroker.submit_order`：接入上述两闸；**卖出永不因成交量比例被拦**；
  拒因写 `Order.reason` 并保留原有日志/落库；
- `Backtester._buy`：日线路径用执行日 `bar.volume` 做买入参与率检查；
  日内路径 v1 不覆盖（保持旧行为）；
- `Order` 新增 `ref_volume` / `ref_close` / `reason`；`TradingConfig` 新增
  `max_volume_participation`（默认 0）；
- 引擎规则/条件单下单时携带实时报价的 `volume` / `price`；
- 回测指纹纳入 `max_volume_participation`（研究可复现，参数变化即新实验）；
- 面板回测/网格/走查、CLI `engine backtest/optimize/walkforward` 均把
  `trading.max_volume_participation` 传入 legacy 回测。

## 默认与边界

- **默认关闭**：`config.yaml` `trading.max_volume_participation: 0.0`；
- 开启后：
  - 只影响买入；止损/清仓卖出始终豁免；
  - 缺当日量/参考价时拒买/拒卖，不把未知当无限量；
  - rqalpha 执行路径不调用该闸（框架自己撮合，避免双重限制）；
  - AI 直接动作的 legacy 路径未携带当日量，开启后会被 fail-closed
    拒买——生产走 rqalpha 不受影响；这是 G2-3 影子观察要补的点。
- 未做：部分成交、集合竞价撮合、涨跌停排队队列仿真。

## 验证

- 新增 `tests/test_matching_refinement.py` 12 项：参与率通过/拒绝/缺失/
  关闭、卖出豁免、10/20/30 档、涨停/跌停/非一字、回测 skipped；
- 全量：**1166 passed / 13 skipped**；
- 默认 rate=0 的旧回测行为保持不变（`test_backtest_rate_zero_keeps_full_fill`）。

## 后续（G2-3/G2-4）

1. 影子统计：rate=0.05 只记录“本应拒”，不实际拒，观察 1–2 周；
2. 显式启用/回滚：用户配置才启用，回滚=0，不改账本；
3. 再评估部分成交/竞价，不提前复杂化。

## 12-07 计划恢复 + :8080 模型切换

- 周五 429/超时导致 12-07 无计划；周六 10:00 恢复：
  - :8081 NVIDIA 1m6s 生成 **plan #29**（卖 000848 200）；
  - :8080 原 GLM 两次 240s 超时；切到同一 NVIDIA provider + 关闭 picks 后
    1m21s 生成 **plan #37**（卖 002192/300390/002709，其余 hold）；
- :8080 provider 切换备份：`secrets.local.json.bak-20261205-1015`；
  配置 `picks_enabled: false`（Nemotron 下 picks 预算不够）；
- 两边计划均 `pending`，周一执行窗口消费；:8081 母库 12-04 AI 策略已补齐
  （0 空/0 失败），issue #15 可关。
