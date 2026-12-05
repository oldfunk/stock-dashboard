# v0.12.20 发布说明：verify-instance 非交易日不再假 FAIL

> 发布：2026-12-05。**合并验收修复**：周末/节假日跑 `deploy/verify-instance.sh`
> 时，`minute_bars=0` 和 `/api/overview prices_ready=False` 被判 `[FAIL]`，
> 导致母项目 vendor 验收在非交易日假红。本版只改验收脚本，不改交易逻辑。

## 修复

- `deploy/verify-instance.sh` 增加 `TRADING_DAY`（用实例自己的
  `paper_trading.utils.trading_calendar.is_trading_day` 判断今天）：
  - 非交易日：`minute_bars=0` → `[WARN] 非交易日，跳过`；
  - 非交易日：`/api/overview prices_ready=False` → `[WARN] 非交易日，跳过`；
  - 交易日语义完全不变：无分钟线仍 `[FAIL]`，prices_ready=False 仍 `[FAIL]`。
- 其余检查（版本/文件/cron/计划/接口/health）不变。

## 验收

周末在 :8080 / :8081 实测：

```text
PASS: /home/nec/paper-trading
PASS: /home/nec/stock-dashboard/paper_trading
[WARN] 今日 minute_bars=0（非交易日，跳过）
[WARN] /api/overview prices_ready=False today_pnl=None（非交易日，跳过）
```

## 合并

- 合并/验收目标：**v0.12.20**（本版）；
- 母项目 vendor 后：

```sh
cd /home/nec/stock-dashboard/paper_trading
bash deploy/verify-instance.sh \
  --root /home/nec/stock-dashboard/paper_trading \
  --port 8081 --expect 0.12.20 --allow-external-minute
```

预期 `PASS`（非交易日允许两条 WARN）。

## 边界

- 只改验收脚本；v0.12.19 的限价单修复、v0.12.18 的 symbol 归一、
  v0.12.17 的撮合 v1（默认关闭）均不变。
