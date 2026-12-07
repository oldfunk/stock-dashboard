# v0.12.33 发布说明：G4-5 启动加固 + G3-1b 成交策略归属

> 发布：2026-12-07。完成 issue #3 的启动加固，并给订单/成交加 `strategy` 字段，
> 让“按策略归因”从当前映射近似升级为可回溯的成交级归属。

## G4-5：启动加固（issue #3）

- `TradingBridge` 启动前检查相对 DB 路径：当前目录没有、但包根有同名
  `data.db`/`paper_account.db` 时 **FileNotFoundError**，拒绝静默建空库；
  两边都没有的全新安装照常建库。
- 配置来源：
  - 显式 `TradingConfig` → `config_source=explicit`；
  - 文件存在且可解析 → `file`；
  - 文件存在但 YAML 坏/为空 → **RuntimeError 拒绝启动**；
  - 文件不存在 → `default` + WARNING（不再是静默默认）；
  - `get_status()` 暴露 `config_source`。
- 新增 `tests/test_startup_hardening_t3.py` 4 项。
- 修正 `tests/test_schedule.py` 子进程显式传绝对 DB，避免“错 CWD 守卫”
  把测试里的临时目录误判成生产错位。

## G3-1b：成交级策略归属

- `Order` 增加 `strategy`；`orders`/`fills` 表加 `strategy TEXT`（旧库幂等
  `ALTER TABLE`，不重建）。
- legacy 路径：Agent/规则/条件单下单时写入 `strategy`；
- rqalpha 路径：`rq_intents.detail.strategy` 随意图进入成交归因，
  `rq tick` 解析后补写 orders/fills；
- `strategy_attribution` 优先用 fill.strategy，空值回退
  `strategy_alloc_pos` 最近买入归属；`unassigned` 仍显式；
- 新增/扩展 3 项测试：broker 持久化、fill 优先、队列结果携带 strategy。

## 验收

- 全量 **1209 passed / 13 skipped**；
- 发布后（收盘后）在 :8080/:8081 跑 release-gate/verify；不在盘中改启动逻辑。

## 边界

- 历史订单/成交没有 strategy：报告回退当前映射，并明确“历史换手不追溯”；
- 新成交才具备精确归属；G3-1b 不重写历史；
- 回滚：列可保留，旧代码忽略；无数据迁移。
