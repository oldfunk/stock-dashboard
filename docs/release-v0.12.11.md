# v0.12.11 发布说明

> 发布：2026-12-04。补丁版本：修复 00:00–15:00 巡检把“上一交易日已定稿”
> 误判为“今天落后”的假红。

## 问题

2026-12-04 00:25 对 `:8081` 跑 `ops check`：

```text
quote red: 落后 2/2 只（000848@2026-12-03, 002215@2026-12-03）
```

但 12-03 的日线已经定稿，12-04 尚未开盘；`_effective_quote_check` 拿
“今天 12-04”当 required，把 12-03 判成落后。21:20 的 cron 在午夜前不会
触发，但午夜后手工巡检会看到假红。

## 修复

`ops_status._required_bar_day(day, now)`：

- 15:00 前或非交易日：required = 上一交易日；
- 15:00 后：required = 当天；
- `quote`（legacy/auto 与 engine/raw 两条路径）都用这个 required；
- 详情写明 `required=YYYY-MM-DD`，便于判断。

## 测试

- 新增：12-04 00:25 + 12-03 bar → green，`required=2026-12-03`；
- 12-01 23:00 + 11-30 bar → 仍 red；
- 全量：**1145 passed / 13 skipped**。

## 边界

- 只改巡检 required 日期；不改交易/账本/撮合；
- 15:00 前不要求当天 bar（当天还没定稿），15:00 后仍要求当天；
- `:8081` 需 vendor v0.12.11 才能消除午夜后的假红；12-04 09:30 的交易
  不受影响（basis 修复已在 v0.12.10 + 计划 #28 修正）。

## 发布结果（2026-12-04）

- tag：`v0.12.11`（commit `ff7e419`）
- Release：https://github.com/oldfunk/paper-trading/releases/tag/v0.12.11
- `:8080` 已部署 `0.12.11`；`release-gate` GO；1145 passed / 13 skipped；
- 用 v0.12.11 代码对 `:8081` 只读跑（00:xx）：
  `ok=True`、`quote=green（required=2026-12-03, daily_source=auto）`、
  `qfq=warn`；
- `:8081` 自身仍是 v0.12.8，vendor v0.12.11 后午夜巡检不再假红。
