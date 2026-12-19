# Stock Dashboard — 班次交接 (Handoff)

> 账本索引 `docs/iteration-log.md` + 最新月账本（`docs/iteration-log/2026-12.md`）是真相源；
> 本文件是下一班开工速览（≤100 行）。历史交接原文见 `docs/handoff-archive-2026.md`。
> 每班收尾重写本文件三段（最后状态/下一步/已知隐患），历史追加到 archive。

## 最后状态（2026-12-19：子项目 v0.12.52 verify-instance 无 venv 修复；v0.12.51 Issue #21；v0.12.50 L1 收口 + :8081 迁移 rqalpha）

- **子项目 v0.12.52（2026-12-19）**：v0.12.51 的 EXECUTOR 块在 :8081 因 vendor 根无 venv、回退系统 python3（无 numpy）仍 WARN；改为只导入轻量 `paper_trading.engine.config.load_engine_config`（同缺省/合法值语义），不依赖 numpy；:8080 release-gate **GO**（1315/14）、verify-instance 0.12.52 **PASS**（executor=rqalpha + rq tick cron OK）、重启 health 200；母仓按 tag vendor（`4650c4f`）gate/verify 证据见 `docs/iteration-log/2026-12.md` 12-19 条。
- **子项目 v0.12.51（2026-12-19）**：修复 Issue #21——`sell_violation`/`classify_exit_type` + `clean_mother_actions`/`_mother_sell_block` 双闸拒绝非 AVOID 无止损/止盈/论点破坏证据的常规清仓（plan #36 式 `mother_avoid` 在 BUY 下被拒），canonical `prices` 校验不采信 AI 自报；计划 context 增 `time_anchor`/`today_activity`/`execution_limits`，`plan_claim_issues` 标虚假额度/今日断言；`universe_limit` 15→20（生产 :8081 agent cron `--pool-limit 20`）；修 v0.12.50 verify-instance EXECUTOR 命令替换坑；`install-instance-cron.sh` 补全池 raw cron。**边界不变**：不新增 MOS/护城河/质量/最短持有期/固定周频等投资否决。测试 Windows **1314/15**、Linux 生产 gate **1315/14**；:8080 release-gate **GO**、verify PASS；:8081 按 tag vendor（`6b64e31`）gate 母 **1734** / vendor **1315**、verify PASS（executor 检查 WARN 由 v0.12.52 修）、`--pool-limit 20`、m3 daily-check red=0、ops red=[]。
- **子项目 v0.12.50（2026-12-19）**：周度审计发现 :8081 无 `engine.local.yaml`/无 rq tick cron、计划单仍走 legacy 自研撮合（立项约束未收口）；按用户批准完成 L1 默认收口——`engine/config.py` DEFAULTS/`executor_from_config` 缺省 rqalpha、手动 CLI 单入 `rq_intents`（未知底座 fail-closed）、`run_daily`/`main.py` 旧入口拒绝、`strategy compare`/面板/研究回测默认 rqalpha、`ops check`/`verify-instance`/`install-instance-cron` 补 rq tick 心跳与互锁；合入 daily-check 降噪+行情源空窗（原 cfe9130）。:8081 周六切 rqalpha：写 `paper_trading/engine.local.yaml`（executor=rqalpha）+ 本实例 rq tick cron + 重启 + 全池 raw 拉取 cron（回填 41 只/3608 行修复 raw_gate 红）；副本 parity 卖 002215 100 股（6.70/费 5.3417/现金 94,646.63）与账本逐笔一致；:8081 m3 daily-check red=0、ops red=[]/warn=[]。PaperBroker 持久账本/T+1/NAV 记为 User 批准的 L2 镜像（唯一写入=rqalpha 成交 evidence）。子项目 **1307 passed / 14 skipped**；按 tag vendor（`21b3be3`，母 gate 1734/vendor 1307），vendor gate/verify 证据见 `docs/iteration-log/2026-12.md` 12-19 条；v0.12.50 verify-instance EXECUTOR 命令替换坑由 v0.12.51 修复。
- **周度运行（2026-12-14→18，详见 `docs/weekly-report-20261219.md`）**：5/5 日 completed、5527 只/日、daily_close 5527/5527、Q0 PASS（仅 12-16 AI 19/20 WARN）。TopN AI **99/100**；自选池 **8/20**（12 次 `decimal.ConversionSyntax`，000504×5/002582×4/600418×3，根因 `_enforce_intrinsic_discipline` 文本估值直接 Decimal，已修+3 测试；gate **1723**/vendor **1295** 通过并已部署/验证）；12-16 候补 **603998** 成功但 Q0 仍 19/20。纸盘 NAV 97,222.35→**97,264.97（+0.04%）**，HS300 +0.02%，3 笔成交、费用 15.38、换手 4.01%；当前 002215 100/002648 100、仓位 **3.4%**、现金 93,981.97；plan #39（12-21）pending 全 hold。**异常**：plan #36 在母信号 BUY/区间内以“已用买入额度”清仓 002215，次日 #37 回补；15 只计划池漏 rank18/20 BUY，已开 `paper-trading#21`。preflight 12-14..18 每天假 FAIL（`stock-dashboard#19`），修复已并入 main（`9fefcb5`）、gate 通过并部署；生产 `preflight --strict` 实测 PASS，`#19` 已关闭。
- **迭代2（2026-12-19）**：`docs/iteration-log.md` 按月拆分 + 索引；`handoff.md` 收敛 **41 行/9.5KB**，旧内容迁 `handoff-archive-2026.md`；新增 `scripts/check_context_budget.py`+4 测试，必读 **96.9KB** PASS；`worktree prune`、本地 main ff；纸盘周度合规审计检出 plan #36 卖侧违背 1 笔 + 漏 selected BUY 7 个；H-004b 初步 80-90 档控制后 20 日 -7.62pp/60 日 -19.74pp（`docs/h-004b-20261219.md`）。目标测试 15 passed；生产 gate 母 **1734** / vendor **1295** 通过，生产已同步。
- **交易上限假拒绝修复 + 空仓 verify：vendor v0.12.49（2026-12-16）**：:8080 `agent_decisions` 中大量 `拒绝：超出单轮处理上限 8 条` 来自自研 L2 `AgentTrader._execute_actions` 的隐藏 `n_cap=max_orders_per_run+5`（近 10 日 127 条全是 hold；历史 11-23 曾挡 buy 600519 + sell 000426，非 rqalpha L1）。v0.12.48 移除 n_cap、hold 全记持有不动、≥8 卖单后不再丢买单；`clean_mother_actions` 卖单不再占买单额度；面板 `/api/cond/tick` 日预算读配置 6（原硬编码 8）。v0.12.49 修 `verify-instance.sh`：空仓时 `minute_bars=0` 记 WARN 不再假 FAIL（:8081 12-16 卖 002215 后清仓）。`max_orders_per_run=3`、规则/条件日预算、事件复盘 LLM 预算和风控仓位/现金/T+1 保留。全量 **1295 passed / 14 skipped**；按 tag vendor（`d4e175c`），gate/verify 证据见 `docs/iteration-log.md` 12-16 条。**分类：自研 L2 编排/执行/验收脚本 bug，不是社区引擎 rqalpha L1**。
- **审计复核与残余均已解决：vendor v0.12.47（2026-12-13 晚）**：v0.12.45 的 buy_zone 占位/PE/混合文本绕过、买入条件单未接母信号闸、AVOID 不撤销已挂买入条件、持有期窗口只看 30 根日线，由 v0.12.46 修复；无空格 PE/PB 残余由 v0.12.47 收口（Issue #19）。母侧按 tag 干净 vendor（v0.12.46 `e3f8e3f`、v0.12.47 `e34c6b3`），生产 :8081 与 :8080 统一 **0.12.47**；母侧独立复核子项目全量 **1291/14**、gate 母 **1716**/vendor **1291**、verify PASS、m3 red=0，证据见 `docs/audit-review-paper-trading-v01245-20261213.md` §7-§9。生产本地 v0.12.44/45 vendor 提交不推 origin。**流程问题**：审计/修复曾直接推 main；已加入 `subproject-protocol.md` §7.5 反模式，后续先 review 分支 + gate/verify 证据再合。
- **H-003/H-004 初步报告（2026-12-13）**：R6-lite 快照 `study-20261213T000736`（40.3MB，sha256 `b704c5bf...`）；2571 条候选、113 个 run、57 只股票，用 `kline_daily.close_adj` 直接算前瞻超额。结果：评分与 20 日超额相关 **-0.286**、60 日 **-0.093**；20 日 <70 组 +5.31%、80-90 -4.13%、≥90 -7.40%；60 日 <70 +9.89%、80-90 -1.43%；龙头（同轮市值前 1/3）20/60 日差约 -0.46%/-0.25%，60 日 CI [-2.66%, +1.68%] 跨 0。**不能证明高分=龙头=更好收益**；评分只作质量/排序，不作收益预测，不改 S-BASE-v1。**行业/市值/时间中性（12-13）**：行业固定效应 + `log(market_cap)` + run_date FE + 聚类 bootstrap；全样本 20 日 -2.74pp/1SD，加日期 FE 后缩到 **-1.05pp**（95% CI -1.80~-0.34pp），但分半年**符号翻转**：H1（7-9 月）-0.31pp（CI 跨 0）、H2（10-12 月）**+1.17pp**（CI +0.42~+2.18pp）；60 日 +1.16pp（CI -1.13~+2.43pp 跨 0）。结论：评分与收益方向不稳定，不能当收益因子，也不能反向交易。**复权审计（12-13）**：无跳变窗口 raw/复权收益差 ≤0.03pp；20/60 日跳变窗口 3.0%/13.2%，剔除后 20 日 **-0.90pp**（CI -1.57~-0.24）、60 日 +0.52pp（CI 跨 0），H1/H2 仍符号翻转；600285/000833 的 20%/11% 跳变无法用分红解释，只标记不修数据。**分桶（12-13）**：控制行业/市值/日期后，80-90 档 20/60 日 **-5.54/-5.50pp**（20 日 CI -8.00~-3.68pp），70-80 半年符号翻转，>=90 不差（+1.81pp，CI 跨 0）→ 不是单调“高分更差”，H-004b 待验。120/250 日无样本（最早 run 2026-07-08）。下一步：按公告日重建 PIT 总回报、全市场对照。详见 `docs/h-003-preliminary-20261213.md`。
- **门禁**：母 **1734** / vendor **1315**（生产 main <待回填>，vendor v0.12.52/tag `4650c4f`；含 preflight/Decimal、上下文预算/纸盘合规/H-004b、子项目 L1 默认收口 rqalpha + :8081 迁移（rq tick cron + 全池 raw cron，m3 daily-check red=0、ops red=[]）、v0.12.51 Issue #21 卖出纪律/事实校验 + `--pool-limit 20`、v0.12.52 verify 轻量底座判断；含 S1 数据源策略 + S2-S5 缺口台账/行业兜底/ROE原因/B3/成交量口径 + 运维探针/金丝雀/开盘预检/母库备份 + R5 研究页/R6 快照审计 + 每周归因/漂移 + AI 批次限速/超时/尝试台账/候补补位 + 筛选漏斗台账/报告 + 主列表动态化/历史页 + 研究/提交规程 + R6-lite/H-003 行业/市值/日期中性/复权审计/分桶 + coverage 索引 + 审计修复/条件单双闸）；生产 main 同步后 Q0 PASS；三端口 200。

> 12-13 及更早的状态、旧基线见 `docs/handoff-archive-2026.md` §1。

## 下一步方向（按此顺序，一次一步，每步带生产证据）

1. **12-21（周一）交易窗口**：plan **#39 pending**（12-21，15 个动作全 hold、`conditions=[]`）、freshness 1.0、持仓 002215 100 / 002648 100。本轮两项修复已部署（`9fefcb5`/`35fa230`，gate 1723/1295，preflight 实测 PASS）；**:8081 现已切 rqalpha**：开盘前只读核对 08:20 preflight PASS、计划执行入 `rq_intents` 后由 09:02 起每 5 分钟 `rq tick` 消费（核对 cron 行、`rq_tick.log`、心跳与无意外成交预期）、16:00 AI 批次自选池 000504/002582/600418 是否恢复、17:45 新计划与条件单、Q0。`agent.local.yaml` 仍仅 `rebalance_enabled=false`；`engine.local.yaml` 为 `executor: rqalpha`。
2. **子项目执行问题反馈（paper-trading#21；母侧不跟进实现）**：plan #36 在母 BUY/区间内以“已用买入额度”清仓 002215，次日 #37 回补（费用 15.38、往返净约 -8.35）；#38/#39 有“今日已买入/T+1”日期混淆；15 只计划池漏 rank18/20 BUY。已提 Issue + 母侧只读审计证据；执行层修复与池契约由子项目自行决定，母侧不代调策略、不追每个 tag，只在周报记录观察事实。
3. **H-003/H-004 研究（Q2 12-26 到期）**：H-003 初步：评分不预测 20/60 日超额、中性后 H1/H2 方向翻转、PIT 审计剔除跳变后不变；H-004b 初步（12-19）：80-90 档在 EP/BP/ROE/毛利/净利/负债/规模/行业/日期控制后仍 20 日 **-7.62pp**（CI -9.79~-5.26）、60 日 **-19.74pp**（CI -30.24~-13.75），非估值质量代理，但样本内仅线索。下一步样本外/120-250 日（2027）/PIT 总回报/全市场对照；无研究备忘录不改 S-BASE-v1 阈值/仓位。
4. **上下文/仓库卫生（stock-dashboard#18，已完成）**：必读 96.9KB（≤120KB）、handoff 41 行（≤100 行）、iteration-log 按月拆分；`scripts/check_context_budget.py` 已加入测试；prunable worktree 已清、本地 main 已 ff；3 个旧未合并分支各有 1 个独有提交，保留并留证。

> 路线与 Q0–Q5 见 `docs/value-project-roadmap.md`；旧步骤见 archive §2。

## 已知隐患

- **纸盘执行异常已由子项目 v0.12.51 修复（paper-trading#21；母侧只读）**：plan #36 在母 BUY/区间内以臆测“已用买入额度”清仓 002215、#38/#39 “今日已买入/T+1”日期混淆、15 只池漏 rank18/20 BUY 已由子项目 v0.12.51 修（卖出双闸 `sell_violation`/`_mother_sell_block`、canonical price、`time_anchor`/`today_activity`/`plan_claim_issues`、`universe_limit` 20 + 生产 cron `--pool-limit 20`）；母侧不改 vendored、不代调执行策略，仅保留周度只读合规审计回归与观察周一计划事实。
- **上下文负载（stock-dashboard#18，已解决）**：历史必读三件套曾约 463KB；已拆分 iteration-log + 收敛 handoff（当前必读 96.9KB、handoff 41 行），`scripts/check_context_budget.py` 检查 ≤120KB / ≤100 行；旧内容在 archive 与月度账本。
- **2026-10 分析缺口**：无原始 AI 文本，按决策不重建、不插补；`data_quality_report` 持续标注，不进绩效样本。
- **K 线/行业覆盖**：活跃 5527；13 只无 K 线在 allowlist（9 退市 + 4 停牌/无新 bar）；5 只 >30 日 stale（002717/002731/301139/688121/688496）；`sector_null=6`；轮换池每日仅约 63 只有新 K 线是设计。
- **deploy 窗口纪律**：交易日 15:30–19:00 禁止部署/重启；部署排收盘窗口或周末，改 routes/模板/采集需重启 `stock-dashboard.service` 并 verify。
- **nec 运行约束**：双项目同机互不干扰；CPU 老（无 sse4.2/popcnt）依赖已钉住；主工作树归母方，不在生产 worktree 跑非母进程。
- **AI 自选池**：12 次 Decimal 崩溃已修（gate 1723），周一 16:00 批次需验证 000504/002582/600418 失败清零；连续失败需告警。
- **纸盘 002215 条件单 #2**：已由子项目 `expire_due` 标 expired（12-13），无残留风险。

> 其余历史隐患（旧 F1/basis/模型/数据源/历史 bug）见 `docs/handoff-archive-2026.md` §3。

## 历史交接区（追加，不删）

> 原历史交接区已迁至 `docs/handoff-archive-2026.md` §4；今后历史交接直接追加到该文件，避免 handoff 膨胀。
