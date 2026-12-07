# v0.12.28 发布说明：verify-instance 交易日开盘前不假红

> 发布：2026-12-07 凌晨。v0.12.27 部署后 `verify-instance` 在交易日
> **09:40 前**把 `minute_bars=0` / `prices_ready=False` / 分时不可用判成
> FAIL——这是验收工具的时段误判，不是采集故障。

## 修复

- `deploy/verify-instance.sh` 增加 `PREOPEN`：交易日 09:40 前
  （给 09:30 计划 + 09:36 首根 5 分钟 bar 留余量）：
  - `minute_bars=0` → `[WARN] 开盘前，09:40 后再判`；
  - `/api/intraday available=False` → WARN（开盘前暂无分时）；
  - `/api/overview prices_ready=False` → WARN；
- 09:40 之后仍按交易日严格判：分钟线/实时价缺失照旧 FAIL；
- 非交易日 WARN 语义不变。

## 验收

- 凌晨在 :8080 实测：版本/文件/cron/计划/health 全 OK，
  `minute_bars=0`、`prices_ready=False` 为开盘前 WARN，脚本 **PASS**；
- :8080 部署 v0.12.28，release-gate **GO**（1192 passed / 13 skipped）；
- 盘前副本排练：三笔 SELL 全部入 `rq_intents(queued)`，副本未新增 orders；
- 纯验收脚本变更，不影响交易/账本/回测；全量测试基线仍
  **1192 passed / 13 skipped**。

## 部署

```sh
cd /home/nec/paper-trading
git pull --ff-only
systemctl restart paper-trading-dashboard
bash deploy/verify-instance.sh --root /home/nec/paper-trading \
  --port 8080 --expect 0.12.28
```

09:40 后如仍无分钟线/实时价，脚本会恢复 FAIL——开盘后要看真采集。
