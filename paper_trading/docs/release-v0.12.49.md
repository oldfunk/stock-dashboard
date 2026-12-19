# v0.12.49 发布说明：空仓实例 verify-instance 分钟线假红修复

> 发布：2026-12-16。v0.12.48 部署后 :8081 已清仓空仓（12-16 卖 002215），
> `minute_sync_mother.sh` 只取当前持仓 ⇒ 无标的可采、minute_bars=0；
> `verify-instance.sh` 把交易日 0 分钟线直接判 FAIL，形成假红。

## 1. 修复

- `deploy/verify-instance.sh`：分钟线检查前查 `paper_account.db`
  `positions where total_volume>0`；为 0 时输出
  `[WARN] 今日 minute_bars=0（当前无持仓，跳过分钟线检查）`，不再 FAIL。
- 非交易日 WARN、开盘前 09:40 前 WARN、交易时段有持仓仍严格判 FAIL，
  原有检查强度不变。
- 新增 `tests/test_verify_instance_script.py` 源级回归。

## 2. 验证与发布结果

- 全量 **1295 passed / 14 skipped**；
- :8080 release-gate **GO**（1295 passed / 14 skipped、repo hygiene PASS）、
  `verify-instance --expect 0.12.49` **PASS**；
- :8081 按 tag vendor（母仓 `6e5e80b`）：母 gate **1716 passed**、
  vendor **1295 passed / 14 skipped**；重启后 `verify-instance --expect
  0.12.49` **PASS**（仅空仓 `minute_bars=0` WARN）；
  `m3 verify` red=0 / warn=1、`m3 daily-check` red=0；:8080 `ops check`
  red=[]、warn=`qfq`；
- :8081 空仓原因：12-16 09:31 卖出 002215 100@6.79，持仓为 0、现金 97,215.01；
  服务 health healthy、prices_ready=true、NAV 正常。
