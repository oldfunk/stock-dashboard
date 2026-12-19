# v0.12.51 发布说明：:8081 卖出纪律/事实校验（Issue #21）+ verify-instance 底座核验修复

> 发布：2026-12-19（周六）。v0.12.50 完成 L1 默认收口与 :8081 迁移 rqalpha 后，
> 继续修复母侧审计 Issue #21 与 v0.12.50 verify-instance 的 bash 命令替换运行时坑。

## 1. verify-instance 执行底座判断修复

- v0.12.50 的 `EXECUTOR=$(... <<'PY' ...)` 在该脚本 bash 运行时命令替换
  报语法错误，导致 `engine.executor` 读成空、rq tick cron 检查降级 WARN；
- 改为 `python -c '...' "$ROOT/config.yaml"`（不依赖 heredoc 命令替换），
  新增标记 `# EXECUTOR_BEGIN/END` 与 POSIX 功能回归测试（在 Linux 生产 gate
  实际执行，验证 rqalpha/legacy 两种配置都能解析）。

## 2. :8081 卖出纪律（Issue #21，L2 执行层）

- **`sell_violation`（mother_strategy）+ `classify_exit_type` 单一推断**：
  - 保护性离场放行：`stop_loss` / `take_profit` / `thesis_break`（母策略给出
    明确价位且现价明显反向时拒绝“假止损/假止盈”，如现价高于止损价、
    低于目标/止盈价）；
  - 母信号 `AVOID`：放行（含代码层强制离场）；
  - 信号 `BUY/HOLD`、分析缺失/过期/未知时的常规卖出/清仓/调仓一律拒绝，
    拒因写明信号与 `exit_type`（plan #36 的 `mother_avoid` 在 BUY 下被拒）；
- **计划阶段** `clean_mother_actions` 接入卖出校验，并新增 canonical
  `prices` 参数：买入区间/卖出触发校验只用代码算出的定稿价（不采信 AI
  自报 price；缺 canonical 价 fail-closed）；
- **执行阶段** `AgentTrader._execute_actions` 新增 `_mother_sell_block`
  接线，旧 pending 计划里的无依据卖出也会在执行时被拒；`_sell_exit_type`
  复用 `classify_exit_type`（计划/执行同一推断）；
- **计划日期/额度事实上下文**：计划 prompt/context 新增
  `time_anchor`（生成日 today / data_asof / plan_date）、`today_activity`
  （当日真实买卖成交笔数/标的/委托，无记录=0）、`execution_limits`；
  系统提示写明“今日只指生成日、卖出不占买入额度、不得编造已用额度”；
  `MOTHER_RULES`/`MOTHER_VALUE_RULES` 同步。
- **事实断言校验** `plan_claim_issues`：摘要或动作理由出现“今日已买入/
  已用 N 笔买入额度/单日上限已满”但与当日实际买入成交 0 笔（或笔数不符）
  时，记入 `summary_meta.claim_issues`、追加摘要事实校验并写告警日志
  （动作本身的清仓由卖出闸门拒绝）。
- **计划池对齐**：`mother_scheme.universe_limit` 15 → **20**（母项目
  `selected_for_ai=20`，避免 rank18/20 的合法 BUY 002128/600398 被 15 只
  截断；生产 :8081 三条 agent tick cron 的 `--pool-limit` 同步改 20）。
- **全池 raw 采集入部署脚本**（v0.12.50 迁移发现）：`install-instance-cron.sh`
  默认新增 08:40/15:40/20:40 全 `stock_pool` `data fetch-raw` cron
  （`RAW_TICK=1`；:8081 只采持仓会让 rqalpha `raw_gate` 红），生产 :8081
  已按 v0.12.50 迁移步骤先行补线并回填 41 只 raw。

> 边界不变：不额外加 MOS/护城河/质量/最短持有期/固定周频等投资否决；
> 止损/止盈/论点破坏/AVOID 卖出不被拦截；研究结论不改变 :8081 执行母信号。

## 3. 验证与发布结果

- 本地 Windows 全量：**1314 passed / 15 skipped**（Linux 生产 gate **1315 passed / 14 skipped**，见下）；
- :8080 release-gate：**GO**（**1315 passed / 14 skipped**，repo hygiene PASS、ops check PASS
  red=[]/warn=`qfq`、m3 daily-check red=0、data 门禁 PASS、面板五接口 200）、
  重启后 health 200；verify-instance（expect 0.12.51）：**PASS**
  （`[INFO] engine.executor=rqalpha`、`[OK] cron: rq tick（本实例 /home/nec/paper-trading）`）；
- :8081 按 tag 干净 vendor（母仓 `13a643b`，vendor squash `f29e497`/`e14fdb6`）：
  母 gate **1734 passed**（下限 1734）/ vendor **1315 passed / 14 skipped**
  （下限 1315）；verify-instance（expect 0.12.51）：**PASS**，当日 exec 检查因
  :8081 无本地 venv 回退系统 python3（缺 numpy）仍 WARN——v0.12.52 修复；
  手工复核 `executor=rqalpha`、`:8081` agent cron `--pool-limit` 15→20、
  `m3 daily-check` red=0（warn=周末 plan_chain/heartbeat）、`ops check`
  red=[]/warn=[]、重启后 health 200；
- 回滚：代码回退上一 tag（v0.12.50）；账本结构不变；卖出纪律只拦无依据
  常规卖出，保护性/AVOID 卖出仍放行。
