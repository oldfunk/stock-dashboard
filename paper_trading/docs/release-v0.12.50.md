# v0.12.50 发布说明：L1 执行底座收口 + :8081 rqalpha 实盘迁移

> 发布：2026-12-19（周六）。合并审计分支 `feature/daily-check-noise-quotes`（cfe9130），
> 并完成 2026-12-19 周度审计发现的 L1 默认/残留出口收口与 :8081 生产迁移。

## 1. 日检查降噪与行情源空窗补漏（原 cfe9130）

- `daily_check`：无成交日的 `fees` 项从 warn 改 skip（费用三项为 0 是常态，不是告警）；
- 新增 `check_quote_source`：扫描 `engine.log` / `rq_tick.log` 当日 `"行情源无数据"`
  空窗，进收盘核对 warn；只认当日，不把历史空窗带进以后每天；
- `m3_verify` 对应接线与测试更新。

## 2. L1 收口：默认 rqalpha，legacy 只能显式回滚

| 出口 | 旧状态 | 现状态 |
|---|---|---|
| `engine/config.py` DEFAULTS | `executor=legacy`、`backtest_engine=legacy` | 均默认 `rqalpha`（`config.yaml` 同步新增 `executor: rqalpha`） |
| `ledger.executor_from_config` 缺省 | `legacy` | `rqalpha` |
| 手动 CLI `buy/sell`（`TradingBridge.place_order`） | 直接 `PaperBroker.submit_order`，可能绕开 rqalpha | `executor=rqalpha` 时只入 `rq_intents`（`rule_ref=manual`，由 `rq tick` 分钟会话撮合落账）；底座不可判定 fail-closed |
| 旧 MA 日线 `run` / `cron-run`（`TradingBridge.run_daily`） | legacy 直接撮合 | rqalpha 默认下拒绝（exit 3），仅显式 `executor: legacy` 回滚可用 |
| 遗留入口 `paper_trading/main.py` | 旧自研 MA 日线调度 | 默认 rqalpha 下初始化即 `RuntimeError` 拒绝；仅显式 legacy |
| `strategy/compare.py`（默认策略对照） | 硬编码 legacy `Backtester` | 读 `engine.backtest_engine`：默认走 `rq_client.run_backtest`（rqalpha）；legacy 仅显式回滚；返回结果标注 `engine` |
| dashboard / CLI / research 回测缺省值 | `or "legacy"` | `or "rqalpha"` |
| `ops check` 心跳 | 不要求 rq_tick | `executor=rqalpha` 时把 `rq_tick`（及装过 minute 的 `minute`）加入心跳检查，与 `m3 verify`/`health` 同口径 |
| `deploy/verify-instance.sh` | 不检查 rq tick cron | `executor=rqalpha` 时要求 crontab 有指向本实例根目录的 `rq tick`；legacy 降级为 WARN |
| `deploy/install-instance-cron.sh` | 第二实例不装 rq tick | 默认装 `rq tick`（`RQP_PYTHON` 指定 rq-engine venv；仅显式 legacy 可 `RQ_TICK=0`） |

**明确保留的 L2/例外（用户 2026-12-19 批准全部迁移工作）**：

- `PaperBroker` 的持久账本/T+1/NAV 镜像保留为 **L2 账本镜像**：rqalpha 分钟会话
  负责撮合、成交价、费用、拒单/T+1 约束；镜像只通过 `apply_external_fill` /
  `post_session` 吃 rqalpha 成交 evidence 落 SQLite，供面板/审计/风控预算读。
  不再作为 rqalpha 下的下单入口；legacy 撮合仅显式回滚开关可达。
- `RiskManager` 为框架缺口保留件（登记自研保留件，下单前闸门）；
- 规则/条件单/AI 计划编排/数据供给/巡检均为 L2；
- `engine/backtest.py` 旧回测保留一个 release 作显式 legacy 回滚，默认路径与
  面板/研究/`strategy compare` 已全部路由 rqalpha。

## 3. :8081 迁移到 rqalpha（2026-12-19 周六切换）

- 现状审计：:8080 早已 `engine.local.yaml executor=rqalpha` + rq tick cron；
  :8081 无 `engine.local.yaml`、无 rq tick cron、`rq_intents=0`，12-16/17 计划单
  由 legacy `PaperBroker.submit_order` 直接成交 —— 与立项约束冲突。
- 切换动作（不静默）：
  1. 先备份 :8081 账本/数据库到 `paper_trading/backups/` 并核对；
  2. 写入 gitignored `/home/nec/stock-dashboard/paper_trading/engine.local.yaml`：
     `engine.executor: rqalpha`（`enabled: false` 维持：:8081 无规则/条件 cron，
     只接 AI 计划执行；rq tick 不需要 engine.enabled）；
  3. crontab 增加 :8081 专属行：
     `2-59/5 9-15 * * 1-5 cd /home/nec/stock-dashboard/paper_trading && /home/nec/venvs/rq-engine/bin/python -m paper_trading.cli rq tick --json >> rq_tick.log 2>&1`
     （日志写仓库根 `rq_tick.log` 以对齐 `daily_check` 的 tick_stall/quote 扫描；
     状态目录 `var/rq_state/live` 与 :8080 隔离）；
  4. 重启 :8081 面板服务，vendor 新版代码与母仓共同验证。
- 隔离副本 parity（2026-12-19 切换前演练，真实 :8081 账本/数据副本）：
  - `ledger_init_state` = cash 93,981.97 / 002215 100 / 002648 100；
  - rqalpha 1m 会话（2026-12-18，09:31）卖出 002215 100 → 成交 6.70，
    佣金 5.00 / 印花税 0.335 / 过户费 0.0067，gates ok、fills=1、rejects=0；
  - `post_session` 落账成功（order 16，fills 1），现金 93,981.97 → 94,646.63，
    002215 持仓清零、002648 保持 100，账本与框架成交逐笔一致；
  - `rq tick` 空队列跳返回 idle 并写心跳，`executor` 互锁生效。
- 回滚：`engine.local.yaml` 改回 `legacy` + 注释 rq tick cron（禁止双活）；
  台账数据不动（账本镜像结构未变）。

## 4. 验证与发布结果

- 本地全量：**1307 passed / 14 skipped**；
- 本地全量：**1307 passed / 14 skipped**（4 分 20 秒）；
- :8080 release-gate：**GO**（repo hygiene PASS、**1307 passed / 14 skipped**、
  ops check PASS（red=[]、warn=`qfq`）、data contract/raw-coverage/qfq-check PASS、
  m3 daily-check red=0、面板五接口 200）；verify-instance（expect 0.12.50）：
  **PASS**（注：v0.12.50 的 EXECUTOR 判断块 bash 命令替换 bug 使 executor 检查
  降级 WARN，v0.12.51 修复）；ops check red=[]、warn=`qfq`；
- :8081 按 tag 干净 vendor（母仓 `043b180`，subtree `21b3be3` / vendor squash
  `7562d62`）：母 gate **1734 passed**（下限 1734）、vendor **1307 passed /
  14 skipped**（下限 1307）；verify-instance（expect 0.12.50）：**PASS**
  （同上 executor 检查 WARN，v0.12.51 修复；`/api/health healthy=true`、三接口 200）；
  生产 :8081 切 rqalpha 后手工复核 `executor=rqalpha`、crontab 含 :8081 专属
  `rq tick`、首次 `rq tick` 返回 idle 并写心跳；
- 迁移中发现并修复数据供给缺口：:8081 原 `fetch_mother_raw.sh` 只采持仓 raw，
  切 rqalpha 后 `m3 daily-check` 的 `raw_gate` 报红（config 池 10/10 只落后 15 个
  交易日）；已用 vendor CLI `data fetch-raw` 回填全 `stock_pool` 41 只（写入
  3608 行），并加 crontab 08:40/15:40/20:40 全池 raw 拉取；复核 `m3 daily-check`
  **red=0**、warn 2（周末 `plan_chain`/`heartbeat` 非交易时段，属已知口径）、
  `raw_gate` 绿（10 只全部新鲜且逐日台账完整）、`ops check` **red=[] / warn=[]**；
- 迁移后生产状态：:8081 `engine.local.yaml executor=rqalpha`、crontab 含本实例
  `rq tick` 与全池 raw 拉取、`rq_intents` 表可用、心跳/备份正常；:8080 继续 rqalpha。
