# v0.12.48 发布说明：交易上限假拒绝/隐藏上限修复

> 发布：2026-12-16。背景：8080 交易记录出现大量
> `拒绝：超出单轮处理上限 8 条（仅审计，未执行）`；复核确认是
> **自研 L2 编排/执行层的隐藏上限** `n_cap`，不是 rqalpha L1 撮合/账本问题。
> 同时收口同类上限与未发版研究修复。

## 1. 修复

### 1.1 移除 `n_cap` 对 hold 的假拒绝（agent/loop.py）

旧实现 `n_cap = max_orders_per_run + 5 = 8` 按排序后的下标截断动作：
- 近 10 日 127 条（历史累计 130 hold + 1 buy + 1 sell）被标成
  `拒绝：超出单轮处理上限`；`hold` 根本不是订单；
- 2026-11-23 实际丢过 `buy 600519` + `sell 000426`；
- 排序修复后仍残留：卖单虽豁免，但下标继续递增，前序 ≥8 笔卖单后的
  买单仍会被 n_cap 丢掉。

修复：
- 删除 `n_cap` 截断；所有 `hold` 正常记 `持有不动`；
- 保留卖→买→hold 排序（2026-11-23 事故修复）；
- 买单仍由 `max_orders_per_run` 限制（只计 buy，卖出/清仓不占额度）；
- 新增回归：大量 hold 全部记录、hold 不挤掉买卖、≥9 笔卖单后买单不被丢。

### 1.2 母方案计划阶段买单额度不再被卖出挤占（mother_strategy.py）

旧 `clean_mother_actions` 用 `room = max_orders - n_sell`，卖单会消耗
买单上限，与执行层“max_orders_per_run 只计买单”不一致。改为
`room = max_orders`，计划与执行口径统一；回归测试覆盖“1 卖 + 2 买
max_orders=2 全保留、max_orders=1 只留 1 买”。

### 1.3 面板条件单 tick 使用配置日预算（dashboard.py）

`/api/cond/tick` 原硬编码 `max_per_day=8`，与 cron/CLI 读取
`engine.max_orders_per_day=6` 不一致；改为 `int(eng.get("max_orders_per_day") or 8)`。
未改变 `max_orders_per_run=3`、`max_orders_per_day=6`、风控仓位/现金/T+1
等有意义的上限。

### 1.4 同时纳入未发版研究修复

- `strategy/shadow_value.py`：卖出滑点双边计（T205）；修正后 0.01 元双边
  +0.87%、0.10 元 -2.67%；`docs/shadow-cost-20261213.md`；
- `:8080` 通用规则基线样本外文档（T206，未改变生产策略）。

## 2. 未改动/边界

- `max_orders_per_run=3` 保留：单轮新买风险额度，12-15 三笔买单全部成交，
  非本次假拒绝根因；
- `event_max_calls_per_day=6` 是事件复盘 LLM 调用预算，不是交易上限；
- `min_ticket_cny=5000` 仍属规则/条件层，AI 直单是否纳入需单独策略决定；
- 不改 rqalpha L1 撮合/账本/费用/NAV；不改母项目；不添加投资否决。

## 3. 验证

- 全量 **1294 passed / 14 skipped**；
- :8080 release-gate **GO**（1294 passed / 14 skipped、repo hygiene PASS）、
  `verify-instance --expect 0.12.48` **PASS**；
- :8081 按 tag vendor（母仓 `ffee78e`）：母 gate **1716**、vendor **1294**；
  部署后 :8081 已因 12-16 清仓为空仓（无持仓），minute_sync 无标的 ⇒
  `verify-instance` 报 `minute_bars=0` 假 FAIL；服务 health healthy、
  prices_ready=true、NAV 正常。假红由 v0.12.49 修 `verify-instance.sh`
  空仓分支；不是交易/引擎故障。

## 4. 发布结果

- 子项目 tag `v0.12.48`（`f4ae215`）；:8080 已部署 PASS；
- :8081 vendor v0.12.48 gate 1716/1294；空仓 verify 假红由 v0.12.49 收口。
