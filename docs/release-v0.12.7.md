# v0.12.7 发布说明

> 发布：2026-12-01。补丁版本：母库 OHLC 同口径 + 回测/研究/面板统一走
> `data.daily_source` + legacy `m3 daily-check` 不再按 M3 raw 误红。

## 问题 1：母库 bar 是“混合口径”

`mother.daily_bars` 之前只把 `close` 换成 `close_qfq`/`close_adj`，
`open/high/low` 仍是原始价：

- 603998 2026-11-11：raw open 10.20、raw close 10.11、close_qfq 10.01；
- 旧 bar = open 10.20 + close 10.01（high/low 也 raw）——回测 T+1 开盘价
  会比本地 qfq 高 0.09，且可能 `high < close` / `low > close`。

修复：按 `adj_close / raw_close` 比例同步缩放 open/high/low，并写入
`adj_factor`；`close_qfq` 缺失时用 `close_adj`（hfq）同样缩放。

实测 `bridge.get_bars("603998")`：

```text
2026-11-11  open 10.0986  high 10.1374  low 9.9801  close 10.0087
```

与本地 qfq（10.10 / 10.01）一致。

## 问题 2：回测/研究/面板没走执行源

以下路径原来直接读 `data_db.get_bars`（本地 qfq），而执行/AI 用
`bridge.get_bars`（`data.daily_source=auto` 母库优先）：

- 面板回测/网格 `_load_bars`；
- `strategy research`；
- `engine backtest/optimize/walkforward`（legacy 路径）。

修复：统一走 `bridge.get_bars`；`rqalpha` 路径仍用 raw（引擎撮合口径），
P2 数据 parity 时再单独对齐。这样默认 legacy 回测与实盘/AI 同源，
603998 这类 0.09 的口径差消失。

## 问题 3：legacy 实例被 M3 raw 闸误红

`:8081` 是 `engine.enabled=false` + `executor=legacy`，但 `m3 daily-check`
仍跑 local `raw_gate`，把 10 只本地 config 池的 raw 滞后判红。修复：
`m3_verify.verify_all` / `daily_check` 增加 `raw_gate` 开关；CLI 在
engine 关闭且 legacy 时传 `raw_gate=false`，该项标 `skip`（M3 raw 闸不适用，
日常行情看 `ops check`）。`executor=rqalpha` 或 engine 开启时仍 fail-closed。

## 测试

- `tests/test_mother_contract.py` 增加 OHLC 缩放断言；
- dashboard/research/m3 回归；
- 全量：**1139 passed / 13 skipped**。

## 边界

- 不改交易/账本/撮合；只改数据口径与巡检适用性；
- rqalpha 回测仍读本地 raw（P2 数据 parity 待做）；
- qfq 黄灯仍按“只监控、不自动改”处理。

## 回滚

- 回 `v0.12.6` 并重启 dashboard；OHLC/回测源恢复旧口径。

## 发布结果（2026-12-01）

- tag：`v0.12.7`（commit `b8b17b6`）
- Release：https://github.com/oldfunk/paper-trading/releases/tag/v0.12.7
- 生产 `release-gate`：**GO**；全量 **1139 passed / 13 skipped**；
  `:8080` 部署 `0.12.7`；
- 用 v0.12.7 代码对 `:8081` 只读跑：
  - `ops check`：`ok=True`、`quote=green（2 只，daily_source=auto）`、
    `qfq=warn`；
  - `m3 daily-check`：**0 红**、1 黄（NAV 窗口未过）、10 skip
    （`raw_gate` 明确标“M3 raw 闸不适用”）；
- `bridge.get_bars("603998")` 2026-11-11：open 10.0986 / close 10.0087，
  与本地 qfq 10.10/10.01 一致；
- 母库数据请求：issue #14（adjusted OHLC / market_index / sector）。
