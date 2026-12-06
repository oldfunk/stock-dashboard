# 纸盘纪律只读审计（2026-12-07）

> 范围：:8081 纸盘 2026-12-04 账本/运维/数据质量；只读，不调模型、不下单。

## 1. 12-04 审计

`paper_trading.cli audit day --date 2026-12-04`：
- outcome：有买入成交；
- turnover 0.5487、fee_drag 0.064%、fees_total 62.88、turnover_notional 53,576；
- risk_events：[]；
- decision_allocations：未配置，沿用单方案。

## 2. 运维巡检

`ops check --json`：**red=[]、warn=[]**；分时采集已启用（当前非采集时段），风控未熔断。

`m3 daily-check --json`：green 6 / warn 3 / red 0 / skipped 10，`rollback_required=false`，ok=true。warn 属未覆盖/非交易时段检查，不是账本红。

## 3. 备份

`ledger backup-status --out-dir backups --json`：
- latest `paper_account.20261206T211002.db`；
- age 3.55h（<26h）、integrity **ok**、count 10、size 712,704；
- row_counts：account 1 / positions 2 / orders 11 / fills 11 / nav_history 23 / op_log 264 / risk_state 13。

## 4. 数据质量

`data quality --json`：检查 config 池 10 只、30 天，`clean=false`，3 个 finding：
- 601318：末根 2026-10-22（32 个交易日）；
- 601398：末根 2026-09-30（43 个交易日）；
- 601888：末根 2026-09-30（43 个交易日）。

这是**本地 config 池**的历史 K 线陈旧，不是当前 `--pool-from screening` 的母库候选池；不影响 12-07 plan #29。若以后切回 config 池，先跑 `data fetch-raw`/`data quality` 复核。

## 5. 周度审计（11-28–12-04）

`paper_weekly_audit.py --start 2026-11-28 --end 2026-12-04 --json`：
- plans 5、matched 2、unmatched 2（#26/#27 的 002215 买入，basis 白名单历史问题，v0.12.10 已修）；
- rejected 1（#25 买 000426，母策略 HOLD，仅 BUY 允许买入）；
- fills 4（买 2 / 卖 2），fees 27.20，turnover 15,497（15.94%）；
- NAV 97,205.31 → 97,193.12。

## 6. 结论

- Q3 纪律基线：账本、备份、ops、m3 均无红；无重复成交/未终态订单。
- 12-07 plan #29 pending（卖 000848 200，可用 200），预检 PASS。
- 数据质量 finding 属 config 池历史深度，记录为运维项，不在交易前夜改口径。
