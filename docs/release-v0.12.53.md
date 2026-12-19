# v0.12.53 发布说明：L1 默认收口 + L2 rqalpha 账户快照投影

> 发布：2026-12-19。原则（用户 2026-12-19 明确）：用 rqalpha 是**降低开发难度**，
> 不追求开源占比或零自研；本项目该自研的业务层/策略层/风控安全门禁/数据适配/
> 审计继续自研；最终目标 = **稳定运行 + 盈利**。详见
> `docs/engine-boundary-plan-20261219.md`。

## 1. Phase L1：堵住默认 legacy 口子

- `paper_trading/engine/optimize.py`：`_evaluate` / `grid_search` /
  `walk_forward` 默认 `engine="rqalpha"`；只有显式 `"legacy"` 才走自研
  `Backtester`；未知 engine 立即 `ValueError` fail-closed（不再默默落 legacy）。
- 新增只读审计 `scripts/legacy_boundary_audit.py`（`--strict`）：
  - 校验 DEFAULTS/`config.yaml`/optimize 默认值全部指向 rqalpha；
  - 列出 `submit_order` 调用点、`engine="legacy"` 点与 `Backtester(` 点，让
    legacy 残留可见（L3 观察窗口后再删，不藏）。
- 测试：新增 `tests/test_legacy_boundary.py`（3 项）；直接调用
  `grid_search`/`walk_forward` 的 legacy 单测显式传参
  （`test_engine_cond.py`、`test_walk_forward_overfit_gap.py`）。
- 显式 legacy 回滚调用方（CLI optimize/walkforward、dashboard、`strategy/research`
  的 `backtest_engine!=rqalpha` 分支）把配置的 engine 值传给 optimize，保证
  `backtest_engine: legacy` 回滚仍可用、未知值由 optimize 报错 fail-closed。

## 2. Phase L2：账本以 rqalpha 会话快照为权威投影

目标：rqalpha 会话结束时，现金/持仓数量/可卖量/T+1 冻结不再由自研公式自行
计算，而是抄框架 `POST_SETTLEMENT` 账户快照；自研只做审计、对账、持久化与
成本元数据。

- **快照采集**（`paper_trading/integration/rq_engine/account_snapshot.py` +
  `mod_entry.py`）：`start_up` 监听 `EVENT.POST_SETTLEMENT`，读取
  `stock_account` 的 `cash/frozen_cash/total_value` 与各持仓 `quantity/
  closable/avg_price/last_price`，写入 evidence 的 `account_snapshot`；事件缺失
  或采集异常显式写 `error` 字段（不静默缺快照）。
- **写入前对账 + 投影**（`integration/rq_engine/ledger.py`）：
  - `post_session` 遇到 `account_snapshot` 时，先逐笔验费用三分量/幂等，再核对
    「当前账本 + 本次新成交 == 快照现金/持仓」；不一致/非法/缺字段 → 整批零写入
    fail-closed（不写半本账）；
  - `rq tick`/`rq day` 账本路径传 `require_snapshot=True`，有成交却缺快照拒绝落账；
  - 对账通过后仍逐笔落 orders/fills（审计/归因/幂等），最后由
    `PaperBroker.apply_rqalpha_snapshot` 投影 `account.cash`、
    `positions.total_volume`、`positions.available_volume` 与 `t1_freeze`。
- **成本元数据保留**：`avg_cost`（含费成本）、`entry_day`、`peak_price` 由成交
  审计维护（rqalpha `init_positions` 不带历史成本，这部分属于必要的 L2 成本/
  策略元数据，不参与撮合/拒单）。`RiskManager` 等安全门禁保持。
- **T+1 跨日边界**：
  - `runner.ledger_init_state(account_db, today=...)` 按业务日剔除已到
    `unfreeze_date` 的冻结量，避免把已解冻仓重新注入框架；
  - `rq tick` 开盘先 `broker.unfreeze_t1(today)` 写回到期解冻再读期初三件套；
  - `apply_rqalpha_snapshot` 在框架仍可卖时把 pending `t1_freeze` 标为已解冻；
    仍冻结时按 `quantity - closable` 重建并保留原解冻日/下一交易日。
- **收盘 NAV**：`record_close_nav` 在投影后读取账本现金/持仓数量，金额公式保持
  与历史 NAV 连续；单测锁定「投影后总资产 == 快照 `total_value`」。

### L2 范围边界

- `apply_external_fill` 仍用于写入 orders/fills 审计行、成本元数据与 legacy 兼容，
  但它对现金/数量/可卖量的自算结果会被同一 `post_session` 的快照投影覆盖；
  生产（rqalpha）路径最终以快照为准。
- **不包含 L3 拆除**：legacy `Backtester`/`optimize` legacy 分支/旧
  `run_daily`/`main.py`/`submit_order` 旧撮合保留作显式回滚，观察窗口后按计划删除。

## 3. 测试与副本 parity

- 本地新增 `tests/test_snapshot_projection.py`（11 项）：
  - 快照投影现金/持仓/可卖/T+1 冻结与成本元数据；
  - 快照释放 T+1、非法/现金不一致/持仓不一致/缺快照/error 快照 fail-closed；
  - 已存在持仓的含费成本/entry_day 保留；
  - `ledger_init_state(today=)` 剔除到期冻结、跨日 `unfreeze_t1` + 状态重建；
  - 投影后 `record_close_nav` 总资产 == 快照 `total_value`；
  - `stock_account_snapshot` 对框架对象的读取与缺账户报错。
- **副本 parity（真实 `:8081` 账本/数据副本，2026-12-18 rqalpha 1m 会话）**：
  - 卖出 002215 100@6.70：费用 5.3417（佣 5 / 印花 0.335 / 过户 0.0067），
    现金 93,981.97 → 94,646.63，剩 002648 100；快照 `total_value=97,256.63`；
    落账 order 16、fills=1，与旧账本逐笔一致；
  - 买入 002648 100@25.47：费用 5.02547（佣 5 / 过户 0.02547），现金
    94,646.63 → 91,429.948，002648 200 股 / closable 100 / frozen 100
    （unfreeze_date=2026-12-21）；快照 `total_value=97,322.948`；`avg_cost`
    25.5153（含费）与 `entry_day=2026-12-17` 保留；
  - 同一 evidence 重放：`posted=[]`、`skipped=[already_posted]`、现金/持仓/
    可卖/冻结不变（幂等）；
  - 跨日：`ledger_init_state(today=2026-12-21)` 不再注入冻结；`unfreeze_t1`
    后可用量恢复 200；
  - `ledger reset-state` 副本演练（`/tmp/pt-l2-drill`）：旧状态目录改名为
    `live.pre-reset-20261219-210100`、写 `op_log[ledger:reset-state]` 留痕、
    money_untouched 现金 93,981.97351 / 持仓 200 股不变。
- 本地全量测试：**1328 passed / 15 skipped**（Windows，3 分 52 秒；Linux 生产 gate
  计数见 §4）。

## 4. 发布/部署与验证

**（发布后回填：两实例 release-gate/verify/daily-check/ops/health 证据）**

## 5. 回滚

- 代码回滚：部署上一 tag **v0.12.52**（旧账本结构未变；`account_snapshot` 只是
  evidence 新字段，v0.12.52 的 `post_session` 会忽略它并回退到旧的
  `apply_external_fill` 自算路径）。
- 数据结构：无新增表/列，`t1_freeze`/`positions`/`account` 口径不变。
- 回滚后照常核对 `m3 daily-check`/`ops check`/`verify-instance`，不双活。
