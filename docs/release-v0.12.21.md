# v0.12.21 发布说明：G2-3 撮合影子统计（只记录，不拒单）

> 发布：2026-12-05。按 G2 计划进入**影子观察**阶段：正式成交量参与率仍为
> `max_volume_participation=0.0`（成交行为不变），新增
> `max_volume_participation_shadow=0.05`，只把“如果启用 5% 本应拒”的买入
> 记到 `op_log[matching:shadow]`，观察 1–2 周后再决定是否正式启用。

## 变更

- `engine/matching.py`
  - 新增 `shadow_buy_volume()`：与 `check_buy_volume()` 同一口径；
  - `validate_rate(rate, name=...)`：影子率非法时错误信息可区分。
- `broker/paper_broker.py`
  - 新增 `log_matching_shadow()` / `_log_shadow()`；
  - legacy `submit_order` 的买入路径在正式检查通过后写影子流水；
  - 写流水失败只告警，不影响真实成交。
- `engine/backtest.py`
  - `Backtester(max_volume_participation_shadow=...)`；
  - `BacktestResult.shadow`；`metrics` 增加 `shadow_count/shadow_counts`
    （仅在有样本时出现，默认输出不变）；
  - 影子不进入回测指纹（不改变实验结果，避免同一实验换 hash）。
- `agent/loop.py` / `engine/runner.py`
  - 生产 live executor 是 **rqalpha**，不调用本地撮合闸门，因此在
    **意图入队前**做影子判定：AI 计划 `rqalpha-agent`、规则
    `rqalpha-rule`、条件单 `rqalpha-cond`；
  - AI 计划订单补 `ref_volume/ref_close`（最近一根完整日线，盘中通常
    为 T-1，避免用当日未完成量做前视）。
- `cli.py` / `dashboard.py` / `engine/optimize.py`
  - legacy 回测构造传入影子率；CLI/面板输出 `shadow_sample`。
- `config.yaml`
  - `max_volume_participation: 0.0`（正式闸门仍关闭）；
  - `max_volume_participation_shadow: 0.05`（影子观察开启）。

## 验收

- 新增 8 项测试，覆盖：影子判定与正式口径一致、照常成交、
  通过/已拒不重复记、影子率 0 无输出、缺量 fail-closed、回测不阻断。
- 全量：**1179 passed / 13 skipped**。
- 默认 `max_volume_participation=0` 的成交结果、`skipped` 与旧版一致；
  `op_log[matching:shadow]` 是唯一新增副作用。

## 部署与观察

```sh
# :8080（独立版）
cd /home/nec/paper-trading
git pull --ff-only
systemctl restart paper-trading-dashboard

# 观察影子（不拒单）
sqlite3 paper_account.db \
  "select timestamp, params, result from op_log \
   where action='matching:shadow' order by id desc limit 20;"
```

- 观察窗口建议 1–2 周；重点看影子拒单的标的/占比、是否集中在低流动性票，
  以及若启用 5% 会漏掉哪些计划买入；
- 回滚：`max_volume_participation_shadow: 0` 即停止记录，无需迁移数据；
- 母项目 `:8081` 的 vendor 由母侧负责，本版不直接改 `:8081`。

## 边界

- 影子只统计**买入**；卖出始终不受成交量比例限制；
- 不改账本、不改成交价、不改 T+1/费用/涨跌停；
- 规则/条件单的 `ref_volume` 仍是触发时 `quote.volume`（与 G2-2 正式
  闸门输入一致），AI 计划用最近完整日线；两者都在流水里可回溯。
