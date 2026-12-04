# v0.12.8 发布说明

> 发布：2026-12-01。补丁版本：母库日线“部分 qfq + 部分 hfq”混序列修复。

## 问题

`mother.daily_bars` 之前逐行取
`close_qfq or close_adj or close`。当 `close_qfq` 在窗口内部分为 NULL
（老数据/回填中）时，同一只股票的序列会变成：

- 新行用 `close_qfq`（前复权）；
- 老行用 `close_adj`（后复权）；
- `adj` 标签却按第一行（最新）写成 `qfq`。

这比“raw open + qfq close”更隐蔽：回测/信号会拿到一条**跨复权口径**的曲线，
而且标签还说是 qfq。

## 修复

一条序列只选一个复权列：

- 全部行有 `close_qfq` → `close_qfq`，`adj=qfq`；
- 否则全部行有 `close_adj` → `close_adj`，`adj=hfq`；
- 否则退回 `close`（母库 `close` 按契约是前复权），`adj=qfq`；
- `open/high/low` 按该列与 `close` 的比例同步缩放，`adj_factor` 一致。

不再逐行混用；`adj` 标签与整条序列实际用列一致。

## 测试

- 新增 `test_daily_bars_partial_qfq_does_not_mix_columns`：
  一行有 `close_qfq`、一行 NULL，且 `close_adj` 不完整 → 整条序列退回
  `close`，`adj=qfq`、`adj_factor=1`，不出现 200/9 混排。
- 全量：**1140 passed / 13 skipped**。

## 边界

- 不改交易/账本/撮合；只改母库日线读数；
- 母库数据请求仍见 issue #14（adjusted OHLC/adj_factor、market_index、sector）；
- 若母库后续提供 adjusted OHLC/adj_factor，本模块可直接改用，不再反推。

## 回滚

- 回 `v0.12.7` 并重启 dashboard。

## 发布结果（2026-12-01）

- tag：`v0.12.8`（commit `ef84ed2`）
- Release：https://github.com/oldfunk/paper-trading/releases/tag/v0.12.8
- 生产 `release-gate`：**GO**；全量 **1140 passed / 13 skipped**；
  `:8080` 部署 `0.12.8`；
- 母项目 vendor 请用 **v0.12.8**（包含 v0.12.6/7 的 ops、OHLC、同源回测修复
  和本版单一复权列修复）；
- 母库数据请求 issue #14 仍开。
