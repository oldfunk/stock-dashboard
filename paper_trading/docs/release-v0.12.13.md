# v0.12.13 发布说明

> 发布：2026-12-04。补丁版本：修复 v0.12.12 默认切 rqalpha 后
> `engine optimize` 在无 `--split` 参数时 `args.split` 不存在。

## 问题

v0.12.12 把 `engine.backtest_engine` 默认切到 rqalpha 后，`engine optimize`
走 `rq_client.run_optimize`，代码直接读 `args.split`；optimize 子命令没有
`--split`（只有 walkforward 有），报：

```text
AttributeError: 'Namespace' object has no attribute 'split'
```

## 修复

- optimize/walkforward 路由统一用 `getattr(args, "split", 0.6)`；
- 不改变默认引擎、不改变回测口径。

## 测试

- `engine optimize --grid ma_cross --symbols 601899 603998 --days 60`
  通过 worker 返回 top3；
- `strategy research` 通过 worker 返回 `decision`；
- 全量：**1145 passed / 13 skipped**。

## 说明

v0.12.12 的 P5 默认切换、`bars_override`、OHLC 0.01、open_auction 滑点、
P4 影子 5/5 等证据不变；本版只是 CLI 参数修复。

## 发布结果（2026-12-04）

- tag：`v0.12.13`（commit `c8f8cc4`）
- Release：https://github.com/oldfunk/paper-trading/releases/tag/v0.12.13
- `:8080` 已部署 `0.12.13`，`engine.backtest_engine: rqalpha`；
- `release-gate` GO；1145 passed / 13 skipped；
- 主 venv 无 rqalpha：CLI/面板/研究/优化通过 `rq_client` 调 rq-engine worker；
  `engine optimize` / `strategy research` 已实测返回；
- `:8081` 仍 v0.12.8（legacy），需母项目 vendor v0.12.13 才能使用默认 rqalpha；
- 12-04 09:30 是 12-02/03 指纹停摆后的首个真实执行跳，仍需验证。
