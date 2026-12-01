# v0.12.4 发布说明

> 发布：2026-12-01。功能版本：引擎迁移 P0–P4（rqalpha 回测适配 + parity +
> 生产影子）。**默认仍是 legacy**，未切默认回测引擎。

## 范围

- P0：`engine.backtest_engine=legacy|rqalpha`（默认 legacy）；CLI backtest 路由；
- P1：`paper_trading/engine/rq_backtest.py`（自研规则信号 + rqalpha 撮合）；
- P2：组合/现金约束对照（部分边界待补）；
- P3：`optimize/walk_forward` 接 rqalpha（日线网格）；
- P4：`tools/rq_shadow.py` 生产影子（只读，不写账本）。

## 关键设计

- `handle_bar` 只记 T 日收盘信号；下一交易日 `open_auction` 下单；
- rqalpha 在 BAR 事件按 `open_auction=True` 撮合，成交价取日线 `open`；
- 费用/持仓/现金/T+1 由 rqalpha 负责；自研保留规则评估、数据适配、账本审计、风控闸门；
- 集合竞价不叠加固定滑点：与 legacy 的价格差 ≤0.01 视为已解释；
- 默认回测仍走 `Backtester`，`backtest_engine=rqalpha` 需显式配置。

## Parity 证据（2026-12-01）

- **P1 单标的 7/7 通过**：600036/601899/000792/603979/000848/002648/603998，
  58 个交易日、raw/raw；成交日期/方向/股数一致，费用一致，NAV 差在
  `max(1 元, 0.01%, 成交股数×0.01)` 内。
- **P2 组合通过**：5 标的、初始 35,000 现金约束，10 笔一致，NAV 差 74.99 ≤ 75。
- **P3 网格 parity**：`ma_cross` top5 排序/参数与 legacy 完全一致，收益差 ≤0.02pp。
- **P4 生产影子**：生产规则 7 标的、60 个交易日，3 笔一致，NAV 差 3.99 ≤ 10，
  费用一致，`ok=true`。

## 附带修复

- 自研 `Backtester` 的 `day_orders/day_turnover` 原来只在回测开始时初始化一次，
  阈值实际是“整个回测累计上限”，第 6 笔后静默不交易；P1 parity 发现并改为
  **按日重置**（`tests/test_backtest_daily_cap.py`）。
- `build_config` 增加 `slippage/slippage_model`（默认 0/PriceRatioSlippage，
  生产执行路径行为不变）。
- evidence trades 增加 `order_id`，供规则归因。

## 已知差异（P2/P3 待办）

- `603998` 2026-11-11：本地 qfq open 10.10，raw open 10.20，差 0.09；
  属于复权源差异（本地 qfq vs bundle/raw），P1/P2 用 `--source raw` 隔离。
- 涨跌停/停牌/公司行为/多规则卖出优先的边界用例尚未补齐。

## 测试

- 全量：**1132 passed / 13 skipped**。
- 新增：`tests/test_backtest_daily_cap.py` 2 条。

## 回滚

- 回测：`engine.backtest_engine=legacy`（默认就是 legacy，无需改）；
- 代码：回 `v0.12.3` 并重启 dashboard；
- 本版本未改交易/账本路径，不需要数据回滚。

## 发布结果（2026-12-01）

- tag：`v0.12.4`（commit `3f8458d`）
- Release：https://github.com/oldfunk/paper-trading/releases/tag/v0.12.4
- 生产 `release-gate`（含全量 pytest）：**GO**
  - 全量 **1132 passed / 13 skipped**；
  - 钱类快照前后一致：cash 55,540.5552 / 持仓 4 / fills 49 / nav 41；
  - `ops check` 0 红，`intraday=green`；面板 5 接口 200；
- 独立版 :8080：`3f8458d`，`paper_trading.__version__ = 0.12.4`；
  `verify-instance.sh` **PASS**；
- **P4 影子已上 cron**：`10 21 * * 1-5` 跑 `tools/rq_shadow.py`，
  首份报告 `var/shadow/rqalpha-20261201-142922.json`：`ok=true`，
  7 标的/60 日、3 笔一致、NAV 差 3.99 ≤ 10、费用一致；
- 默认 `engine.backtest_engine=legacy`，未切换；P5 需连续 5 个交易日
  影子零未解释差异后另行拍板。

## 边界

- 本版本**不**把默认回测切到 rqalpha；P5 需 P4 连续 5 个交易日零未解释差异后另行拍板；
- 母项目 vendor v0.12.4 后仍按 `engine.backtest_engine=legacy` 运行。
