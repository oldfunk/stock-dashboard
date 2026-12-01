# v0.12.5 发布说明

> 发布：2026-12-01。补丁版本：修复第二实例 `ops check` 的行情红灯误报
> （母方案实例用 screening 池，却被拿本地 config `stock_pool` 判红）。

## 问题

2026-12-01 18:09，第二实例 `:8081`（v0.12.1）的运维巡检：

- `ops check`：`quote=red`，10/10 只落后 2 个交易日；
- `m3 daily-check`：同样 `raw_gate=red`；
- 但当天实际计划（#26）用的是母库 screening 池，15 只里 12 只当日、
  3 只 11-30 被 freshness 正常丢弃；计划动作只有 `buy 002215`、
  `hold 000848`，两只都有 12-01 数据；engine 还是 `enabled=false`。

根因：`ops check` / `daily-check` 的行情闸取 `config.stock_pool`（本地 10 只），
而母方案实例用 `--pool-from screening`，本地这个池子长期不喂 raw。
**不是交易数据坏了，是巡检拿错了宇宙**。

## 修复

`paper_trading/utils/ops_status.py`：

- 有效宇宙 = **当前持仓 ∪ 最新计划里 `buy/sell` 的标的 ∪
  `engine.enabled=true` 的规则标的**；
- 只有三者都为空时，才回退 `config.stock_pool`（保持 fail-closed）；
- `quote` / `qfq` 都按有效宇宙检查；
- 计划里真有买卖的标的仍然会被检查——如果它缺 raw，照样红。

## 预期效果（:8081）

> 注意：本版只修了“宇宙”。如果实例 `data.daily_source=auto` 且计划标的
> 本地 raw 缺失（如 `002215`），仍会被 local raw 判红；`v0.12.6` 才按实际
> `bar_source` 检查。:8081 需 vendor **v0.12.6**。

- `quote` 只检查 `002215`、`000848`（均有 12-01 raw）→ 绿；
- `qfq` 不再检查未使用的 `600036`/`600276`；
- 不再需要为了消红去补 10 只本地池的 raw。

## 测试

- 新增 `tests/test_ops_effective_universe.py` 4 条：
  - 计划买卖覆盖未使用的 stock_pool；
  - 持仓 ∪ 计划；
  - 无计划/无持仓才回退 stock_pool；
  - 启用 engine 的规则标的进宇宙。
- 全量：**1136 passed / 13 skipped**。

## 边界

- 不改交易/账本/撮合；只改巡检取数范围；
- 若实例真的使用 config stock_pool（engine 规则/手工 `--symbols`），
  仍会检查该池；
- 要检查整池，显式跑 `data raw-coverage --symbols ...`。

## 回滚

- 回 `v0.12.4` 并重启 dashboard；巡检恢复旧口径（:8081 会重新红）。
