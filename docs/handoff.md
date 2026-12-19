# Stock Dashboard — 班次交接 (Handoff)

> 账本 `iteration-log.md` 是真相源，本文件是下一班开工的 10 行速览。
> 文档分类（真相源 / 规程 / 设计 / 快照报告）见 `docs/README.md`——引用报告里的数字前先确认它是哪一类。
> 每班收尾必须重写本文件（"最后状态"+"下一步方向"+"已知隐患"三段重写，"历史交接区"只追加不删），写完再 push + 简报。后一班只读它 + 账本当日条目就能接上。

## 最后状态（2026-12-19：周报；preflight/Decimal 修复；纸盘 plan #36 复核；Q0 PASS）

- **周度运行（2026-12-14→18，详见 `docs/weekly-report-20261219.md`）**：5/5 日 completed、5527 只/日、daily_close 5527/5527、Q0 PASS（仅 12-16 AI 19/20 WARN）。TopN AI **99/100**；自选池 **8/20**（12 次 `decimal.ConversionSyntax`，000504×5/002582×4/600418×3，根因 `_enforce_intrinsic_discipline` 文本估值直接 Decimal，已修+3 测试；gate **1723**/vendor **1295** 通过并已部署/验证）；12-16 候补 **603998** 成功但 Q0 仍 19/20。纸盘 NAV 97,222.35→**97,264.97（+0.04%）**，HS300 +0.02%，3 笔成交、费用 15.38、换手 4.01%；当前 002215 100/002648 100、仓位 **3.4%**、现金 93,981.97；plan #39（12-21）pending 全 hold。**异常**：plan #36 在母信号 BUY/区间内以“已用买入额度”清仓 002215，次日 #37 回补；15 只计划池漏 rank18/20 BUY，已开 `paper-trading#21`。preflight 12-14..18 每天假 FAIL（`stock-dashboard#19`），修复已并入 main（`9fefcb5`）、gate 通过并部署；生产 `preflight --strict` 实测 PASS，`#19` 已关闭。
- **交易上限假拒绝修复 + 空仓 verify：vendor v0.12.49（2026-12-16）**：:8080 `agent_decisions` 中大量 `拒绝：超出单轮处理上限 8 条` 来自自研 L2 `AgentTrader._execute_actions` 的隐藏 `n_cap=max_orders_per_run+5`（近 10 日 127 条全是 hold；历史 11-23 曾挡 buy 600519 + sell 000426，非 rqalpha L1）。v0.12.48 移除 n_cap、hold 全记持有不动、≥8 卖单后不再丢买单；`clean_mother_actions` 卖单不再占买单额度；面板 `/api/cond/tick` 日预算读配置 6（原硬编码 8）。v0.12.49 修 `verify-instance.sh`：空仓时 `minute_bars=0` 记 WARN 不再假 FAIL（:8081 12-16 卖 002215 后清仓）。`max_orders_per_run=3`、规则/条件日预算、事件复盘 LLM 预算和风控仓位/现金/T+1 保留。全量 **1295 passed / 14 skipped**；按 tag vendor（`d4e175c`），gate/verify 证据见 `docs/iteration-log.md` 12-16 条。**分类：自研 L2 编排/执行/验收脚本 bug，不是社区引擎 rqalpha L1**。
- **审计复核与残余均已解决：vendor v0.12.47（2026-12-13 晚）**：v0.12.45 的 buy_zone 占位/PE/混合文本绕过、买入条件单未接母信号闸、AVOID 不撤销已挂买入条件、持有期窗口只看 30 根日线，由 v0.12.46 修复；无空格 PE/PB 残余由 v0.12.47 收口（Issue #19）。母侧按 tag 干净 vendor（v0.12.46 `e3f8e3f`、v0.12.47 `e34c6b3`），生产 :8081 与 :8080 统一 **0.12.47**；母侧独立复核子项目全量 **1291/14**、gate 母 **1716**/vendor **1291**、verify PASS、m3 red=0，证据见 `docs/audit-review-paper-trading-v01245-20261213.md` §7-§9。生产本地 v0.12.44/45 vendor 提交不推 origin。**流程问题**：审计/修复曾直接推 main；已加入 `subproject-protocol.md` §7.5 反模式，后续先 review 分支 + gate/verify 证据再合。
- **只读桥性能修复（2026-12-13）**：`/api/data/coverage` 在 15.4M 行 `kline_daily` 上 30s 超时；新增 `idx_kline_code`（`COUNT(DISTINCT code)` 11s→1.3s）和部分索引 `idx_kline_null_adj`（`close_adj IS NULL` 20s→5ms），接口 **1.3s** 返回；架构 §9.6 的 19 个只读接口实测全部 200。生产库已建索引，schema 初始化已同步。
- **架构/流程文档对齐（2026-12-13）**：`architecture.md` §9.7 从 10 条更新到 **16 条 cron**（计划窗口 17:45–20:30、分钟线 9-11/13-15、canary/preflight/probe/backup/weekly attribution）；§4.3 增 `ai_analysis_attempt`，§9.6 增 `/selections`、`/api/ai/limits`；`development-workflow.md` 增 precommit 卫生与策略研究备忘录要求。文档与 `install_mother_agent_cron.sh` 对齐。
- **S-BASE-v1 prompt schema（2026-12-13）**：`ANALYSIS_PROMPT` 的 `trade_strategy` 新增 `strategy_id`、`fair_value`（每股低/中/高）、`position_size_pct`、`holding_period_days`、`kill_criteria`，并加规则 15（不超策略上限、持有期整数、kill criteria 可验证、缺数据 unknown）。1 条 prompt 测试；gate 母 **1707** / vendor 1219。生产已 `git merge origin/main`（`0c9132a`），保留子项目本地 v0.12.43 vendor；重启 `stock-dashboard.service` 后 prompt schema 已加载（`position_size_pct/kill_criteria=True`），Q0 **PASS**，limits 2/3/300/40/4，三端口 200。未动 `paper-trading-parent`。
- **H-003/H-004 初步报告（2026-12-13）**：R6-lite 快照 `study-20261213T000736`（40.3MB，sha256 `b704c5bf...`）；2571 条候选、113 个 run、57 只股票，用 `kline_daily.close_adj` 直接算前瞻超额。结果：评分与 20 日超额相关 **-0.286**、60 日 **-0.093**；20 日 <70 组 +5.31%、80-90 -4.13%、≥90 -7.40%；60 日 <70 +9.89%、80-90 -1.43%；龙头（同轮市值前 1/3）20/60 日差约 -0.46%/-0.25%，60 日 CI [-2.66%, +1.68%] 跨 0。**不能证明高分=龙头=更好收益**；评分只作质量/排序，不作收益预测，不改 S-BASE-v1。**行业/市值/时间中性（12-13）**：行业固定效应 + `log(market_cap)` + run_date FE + 聚类 bootstrap；全样本 20 日 -2.74pp/1SD，加日期 FE 后缩到 **-1.05pp**（95% CI -1.80~-0.34pp），但分半年**符号翻转**：H1（7-9 月）-0.31pp（CI 跨 0）、H2（10-12 月）**+1.17pp**（CI +0.42~+2.18pp）；60 日 +1.16pp（CI -1.13~+2.43pp 跨 0）。结论：评分与收益方向不稳定，不能当收益因子，也不能反向交易。**复权审计（12-13）**：无跳变窗口 raw/复权收益差 ≤0.03pp；20/60 日跳变窗口 3.0%/13.2%，剔除后 20 日 **-0.90pp**（CI -1.57~-0.24）、60 日 +0.52pp（CI 跨 0），H1/H2 仍符号翻转；600285/000833 的 20%/11% 跳变无法用分红解释，只标记不修数据。**分桶（12-13）**：控制行业/市值/日期后，80-90 档 20/60 日 **-5.54/-5.50pp**（20 日 CI -8.00~-3.68pp），70-80 半年符号翻转，>=90 不差（+1.81pp，CI 跨 0）→ 不是单调“高分更差”，H-004b 待验。120/250 日无样本（最早 run 2026-07-08）。下一步：按公告日重建 PIT 总回报、全市场对照。详见 `docs/h-003-preliminary-20261213.md`。
- **研究/提交规程（2026-12-12）**：新增 `docs/strategy-research-protocol.md`（证据分级 A-D、研究备忘录、A 股适配、无备忘录不得改策略）、`docs/investment-research-library.md`（价值/质量/应计/A 股/书籍来源）、`docs/repo-hygiene.md`（提交边界+审计）；`AGENTS.md` 增硬规则；`scripts/precommit_check.py` + gate 步骤拦截密钥/本地配置/DB/备份/大文件。审计：tracked 仅 `.env.example` 与 `secrets.py` 代码；历史未发现真实 `.env`/`secrets.local.json`/`config/local.yaml`/DB；`git grep` 仅测试占位。`.gitignore` 补 `/backups/`、`paper_trading/backups/`、`*.bak-*`、`/data.db`。gate 母 **1704** / vendor 1219（周六 T+1 flake）。
- **S-BASE-v1 草案 + 文档对齐（2026-12-12）**：新增 `docs/strategy-s-base-v1.md`（原则→规则、7 门/评分、买入/卖出、仓位、AI 输出契约、AI 不造数、Q5 前不接真实账户）；`subproject-protocol.md` 增加 §8 边界（母做价值策略/分析，子做 :8081 执行/适配，母只维护接口）；`value-project-roadmap.md` 当前基线更新到 2026-12-12（Q0/Q1 完成、Q2 进行中、R6 blocked）；README 当前方向同步。生产 `:8081` 已有子项目本地 v0.12.42，母侧不强行 reset。
- **价值策略研究计划（2026-12-12）**：新增 `docs/value-strategy-research-plan-20261212.md`。初步观察：12-11 选中 20 只市值中位数 337.6 亿，评分前 10 平均 1101.7 亿、后 10 405.5 亿；历史 378 条评分/60 日超额相关 **-0.066**，高分 80-90 的 60 日超额 -1.0%，不能证明“高分=龙头=最好”。设计 H-003（龙头/大市值是否提升风险调整收益）、H-004（评分预测力）、H-005（价值+质量+规模组合）；原则→规则→证据映射（Graham/FF HML、Novy-Marx、QMJ、Sloan、Piotroski 等），名人不入 AI 正文。加速路线：本周 `S-BASE-v1` + AI 输出 schema + H-003/R6-lite 快照；12/20-31 影子评估；Q3 纸盘小预算；2027-01 Q5 才谈真实账户。
- **AI 尝试台账 + 候补补位（2026-12-12）**：新增 `ai_analysis_attempt`（run_id/code/model/status/reason/elapsed_ms/source/tokens），`analyze_batch_parallel` 成功/失败/熔断/无 Key 全部留痕；`screener.reserve_candidates=4`，主批次 `source=topn` 失败时从 rank 21-24 补位（`source=reserve`），补位结果仍写同一 run，主 `pipeline_progress` 不被伪造成 20/20。gate 母 **1701** / vendor 1219（周六 T+1 flake）；已部署：`ai_analysis_attempt` 表已建，`_reserve_stocks` 对 12-11 返回 rank 21-24（600398/000833/603379/603986，source=reserve），limits 2/3/300/40/4，Q0 **PASS**。实际补位等下一个 16:00 批次验证。
- **AI 参数调整 + 子项目边界（2026-12-12）**：`llm_timeout` 240→**300s**、`daily_concurrency` 3→**2**、`daily_interval_seconds` 2→**3s**；保留 `rpm_limit=40`/`max_retries=4`，`/llm` 可调；生产已生效 **2 / 3 / 300 / 40 / 4**（手动队列并发仍 1）。分析池建议 **20 主分析 + 4 候补（rank 21-24）**，reserve 补位作为下一步 P0，不直接全量 30。`:8081` 子项目的策略调试/代码/测试归子项目，母侧只维护 vendor tag、只读桥契约、verify/health 接口。
- **周末运行报告（2026-12-12）**：Q0 **PASS**（修复台账计数口径：按 `selected_for_ai=1`，不再拿 28 行判失败）；12-08→11 流水线全 completed、daily_close 每天 5527；AI 12-11 19/23（选中 18/20）、12-10 21/23，失败主因 **240s 超时**，追加钉选/观察池失败缺完整记录；纸盘 0 成交、NAV 97,222.35、99.3% 现金；F1/备份/周归因正常；vendor 1215/4 失败为**周六 T+1 测试 flake**（周二同版本 1219）。详见 `docs/weekend-report-20261212.md`。
- **主列表动态化 + 历史页（2026-12-09）**：主列表只保留**当前批次 TopN + 用户钉选**，不再混入全部历史分析股票；tab 改为“当前 X / 钉选 Y”，钉选单独徽标，彻底解决 41 张混排和空卡片。历史统一到 `/selections`（小入口，不放顶部大导航）：新增“历史股票池”（首次/最近、观察天数、轮次、最近排名/状态/排除原因）+ 轮次内的选中/未选中表。每日 AI 批次现在会追加钉选 + AI 观察池中不在 TopN 的股票（取最近 screening/snapshot/财务），不再只分析筛选 20 只。gate 母 **1696** / vendor **1219**；已部署：tab 显示“当前 20 / 钉选 2”，主列表 **22** 张卡（20 当前 + 2 钉选，钉选徽标 2），历史不再混入；`/selections` 200，含“历史股票池/观察天数/排除原因”；AI 追加 dry-run：TopN 20 + 钉选/观察池 **3**（600418/000504/002582），下个 16:00 批次生效。
- **12-08 收盘核对（20:55）**：纸盘 NAV 12-08 **97,223.35203**（20:50 写入），cash 96,541.35203 + 002215 100×6.82=682 = total，**一致**；plan #30 done、#31（12-09）pending。母 AI 12-08 **20/20、0 failed**（16:00-16:50，3 并发/2s），F1 `news_review_run=ok`（30 条/0 源失败/366s），`ai_journal close_review` **published 1266 字**（16:12:28）。母库备份 **21:15 已执行**：`stock_dashboard.20261208T211501.db` **3.858G**，日志 404 字节（`integrity: ok, removed: 0`），磁盘 343G；21:20 首次读日志仍 12-07 内容是进程还在 `integrity_check`，21:21 已写入 12-08 记录，不是失败。plan #31 仍 pending。
- **12-09 纸盘计划 #31（12-08 17:46）**：`plan_date=2026-12-09`、**pending**、`asof=2026-12-08`、freshness **15/15 coverage=1.0**；15 个动作**全部 hold**，`actions_rejected=[]`、`conditions=[]`、`conditions_rejected=[]`；`summary_meta.source=llm`、`issues=[]`，摘要“仅持有 002215 100 股不动…”，不再出现“摘要称买入但 actions 无买入”。现金 96,541.35、持仓 002215 100（可用 100），无未终态订单；今日 429/1302/1305 计数 **0**，无 `ai_backoff.json`。12-09 09:30 自动执行，预期无成交。
- **12-08 收盘流水线（15:40 复核）**：run `20261208_153008` **completed** 15:30:08→15:35:51（343s）；total 5527、`daily_close` 12-08 **5527/5527**；`screening_result` 首次跑出新台账：**7门通过/保存 28 只，selected 20，未选中 8 只**（rank 21-28：603998/600398/000833/603379/603986/600160/688155/920239，原因均写 `top_n`）；`run_log.screened_count=20`（选中口径）。`pipeline_progress=screened`，AI `ai_total=20/ai_done=0`（16:00 窗口）。纸盘 :8081 health healthy，`minute_bars` **48 根到 15:00**，三端口 200；未重启。
- **12-08 plan #30 执行（09:30）**：**09:30:37 done**，15 个动作全部按计划执行（`mode=live`），**0 orders / 0 fills**（全 hold，预期无成交）；持仓仍 002215 100（可用 100），现金 96,541.35；`/api/health healthy`；09:41 `minute_bars` 已写入 09:35 bar，`prices_ready=True`、`today_pnl=+14.0`、live 97,210.352。未手工下单。
- **12-08 07:30 开盘前检查**：`:8081` health healthy；plan #30 **pending**（12-08 全 hold）；两服务 active、三端口 200；cron **16 条齐全**；母库备份 12-07 21:15 **3.6G**、账本备份 12-07 21:10 **724K**、磁盘 346G；`verify-instance --expect 0.12.40` **PASS**（开盘前 minute/prices WARN），`m3 red=0`、`ops red=[]`（`qfq` 002215 warn）。**未重启、未 vendor**。注意：生产本地已有子项目提交 `ffb845f`（v0.12.40，worker 超时环境变量），领先 origin 2 个提交；不阻断交易，收盘后再跟 tag/reset。
- **12-07 收盘核对（21:00）**：纸盘 NAV 12-07 **97,196.35203**（20:50 写入），cash 96,541.35203 + 002215 100×6.55=655 = total，**一致**；plan #30 仍 **pending**；F1 12-07 `news_review_run=ok`（30 条/0 失败/181.9s，20:58 刷新），`ai_journal close_review` **published 1882 字**（20:58:26）。母库备份 cron `15 21 * * *` **21:15 已执行**：新备份 `stock_dashboard.20261207T211501.db` **3.6G**，`PRAGMA integrity_check=ok`（约 4m19s），日志 202 字节（src/dst + integrity ok/removed 0），保留 2 份，磁盘 346G。旧 `20261207T013628` 仍保留。21:20 首次读日志为 0 字节是因为备份进程仍在 `integrity_check`（4m19s）；21:21 日志写入 202 字节，不是失败。
- **12-08 纸盘计划 #30（2026-12-07 17:46）**：`plan_date=2026-12-08`、**pending**、`asof=2026-12-07`、freshness **15/15 coverage=1.0**；15 个动作**全部 hold**；条件单 `002215 sell 100 @ price_below 6.0`（可用 100，合法），一条 `50 股 sell` 条件因非 100 股整数倍被拒。现金 96,541.35、持仓 002215 100、无未终态订单；今日无 429/1302/1305、无退避。**发现摘要/理由与事实不符**（声称“今日买入 002215 100@6.55”，实际只有卖 000848 200@7.51）→ 已提子项目 [paper-trading#15](https://github.com/oldfunk/paper-trading/issues/15)；执行侧按 actions 全 hold，未产生错误交易。母 AI 19/20，600211 失败但不在 Top15 池，未影响计划。
- **AI 批次限速放开 + Web 可调（2026-12-07）**：`config.yaml` 取中庸默认：`daily_concurrency=3`、`daily_interval_seconds=2`、`rpm_limit=40`（安全阀，不日常节流）、`max_retries=4`（退避 5/15/30/60s，合计约 110s）。新增 `GET/POST /api/ai/limits` 与 `/llm`「每日批次限速」卡（并发 1-10、间隔 0-60s、RPM 0-600、重试 1-10），写 `config/local.yaml`，`load_config` 热重载，**下个批次生效**，不用重启；手动队列并发仍在“高级设置”（1-5，`/api/llm/concurrency`）。旧版 4/1/0 已按“中庸平衡”回调；生产已 pull 并重启，实测 `GET/POST /api/ai/limits` 返回 **3/2/40/4**、`/llm` 200、三端口 200；`config/local.yaml` 的旧 4/1/0 覆盖已清理，再按新默认写回。
- **筛选台账已落地（2026-12-08）**：`screening_result` 新增 `rank/selected_for_ai/excluded_stage/excluded_reason`；`run_screener` 全量保存 7 门通过者，TopN 才 `selected_for_ai=1`，其余写 `top_n` 原因；`get_latest_results`/`get_results_for_run` 默认只返回 selected，AI/首页行为不变，审计可传 `selected_only=False`。顺带修复 `_max_n()` 只读顶层导致 `screener.max_candidates` 从未生效（实际永远 20）；多策略 union 也统一按 TopN 标记。生产已迁移：`screening_result` 新列存在，12-07 历史 20 行 `selected_for_ai=1`、`rank` 为空（老行不补造）；下次 15:30 会写入全量通过者。新增 `scripts/screen_funnel.py` 只读漏斗报告（选中/未选中/排名/原因）；首页 tab 改为“当前 X / 历史 Y”，不再只显示 41。下一步：R6 不可变快照、首页历史折叠、prefilter 计数落库。
- **候选池/分析池设计复核（2026-12-07）**：`docs/candidate-pool-design-review-20261207.md`。结论：需要迭代，但不是简单把 20 改 40。三个独立问题：① `max_candidates=20` 在 `score_candidates` 里截断后才落库，7 门通过者（12-07 只读复算约 35，生产日志 820→20）中约 15 只被静默丢弃；② 首页把最新 20 与 `stock_analysis_history`（41 个 code）合并，显示 41 只；③ 12-07 同日有两个批次（12-04 run 补跑 + 12-07 run）各 20 条，`analysis_date` 是生成日（`3def84c` 的逐日累积设计，不改），但表里缺 `run_date`，页面把它们当成同一天 40 条。多策略 union 还没有最终上限。已先落**筛选漏斗日志**（`[筛选] 7门通过 N 只，取 Top20`，`dff52c9` 已部署，下次 15:30 可见真实通过数）；下一步做漏斗台账 + `run_date`/首页分区，再按 token/时间预算评估 30/40。
- **12-07 母流水线（15:40 只读检查）**：run `20261207_153013` **completed** 15:30:13→15:36:32（379s）；total 5527、screened 20、`daily_close` 12-07 覆盖 **5527/5527**；`pipeline_progress=screened`，AI 尚未开始（`ai_total=20/ai_done=0`，16:00 窗口跑）。纸盘 :8081 health healthy，minute_bars **48 根到 15:00**，三端口 200；未重启服务。
- **12-04 母流水线**：run `20261204_153017` completed 15:30:17→15:37:40（443s）；screening 20；`daily_close` 12-04 覆盖 5527/5527。
- **纸盘 :8081 模型同步（2026-12-05）**：provider `custom` + NIM `nvidia/nemotron-3.5-super-vl-120b-a12b`（与母同一 key）；`llm_max_tokens=16000`、`llm_timeout=240`、`ask_max_tokens=8192`、`picks_enabled=false`；`llm ask` 真实 12,432 prompt / 7,378 token 一次通过；`paper-trading-parent.service` 已重启，health healthy，三端口 200。`config.yaml`/`secrets.local.json` 是本地运行时配置，下次 vendor tag 可能覆盖；picks 预算代码已随 v0.12.16 进生产（`picks_max_tokens=8192`），`picks_enabled` 仍 false，重开归用户/子项目。`verify-instance` 周末 `prices_ready=False/today_pnl=None`、`minute_bars=0` 是休市/源缺，非模型；12-07 再看。
- **纸盘 v0.12.40 已 vendored/部署（2026-12-08 晚）**：v0.12.32→v0.12.40 连续跟 tag（启动加固/错 CWD 拒建空库、成交级 `strategy` 归属、计划摘要与 actions 一致性修复 paper-trading#15、多基准/风格暴露、写口令轮换、撤销条件单保留 detail、买入条件按 NAV 单笔上限预裁、日内研究窗口收窄、rq worker timeout 可配）；vendor gate **1219 passed**；生产 vendor tree 与 tag 完全一致（`0b2cade`），已备份 `backup/prod-ffb845f` 后 reset 到 `origin/main`，重启 :8081；`verify-instance --expect 0.12.40` **PASS**（minute 48 到 15:00、prices_ready=True、today_pnl=27.0、health healthy）；limits 3/2/40/4，plan #31 pending。根目录 0 字节 `data.db`（00:27 误建）已移到 `/home/nec/attic/20261208-empty-db/`，不入库。旧 plan #30 摘要仍是历史文案（actions 全 hold，不下单）；paper-trading#15 已关闭。生产根目录 0 字节 `data.db`（00:27 误建）已移到 attic，不入库。
- **纸盘 v0.12.32 已 vendored/部署（2026-12-07 上午）**：v0.12.31→v0.12.32（`m3 verify` 在 `engine.enabled=false` 时不再要求 engine 心跳，修 :8081 假红；engine 开启仍严格）；vendor gate **1202 passed**；生产 main `e131d4e`（vendor 提交 `b384be9`，与子项目在生产本地提交 `2d34195` 的 vendor tree **完全一致**，hash `d50269d`），已备份 `backup/prod-2d34195` 后 reset；重启 :8081 实测 `m3 verify red=0`、heartbeat warn 且注明“engine.enabled=false，engine 心跳不适用”、`ops check red=[]/warn=[]`、`verify-instance --expect 0.12.32` **PASS**（minute 24 根到 11:30、today_pnl +1.234）。issue #17 已回复并关闭。
- **纸盘 v0.12.31 已 vendored/部署（2026-12-07 开盘前）**：v0.12.20→v0.12.31（清仓卖出不被买入限额/熔断拦、NAV% 单笔预算、卖出 ADV 切片、策略归因/数据口径）；vendor gate **1200 passed**，:8081 版本 **0.12.31**，`verify-instance --expect 0.12.31` **PASS**（开盘前 minute/prices 两 WARN）；plan #29 **09:31:12 done**，卖 000848 200 成交 **7.51**，持仓只剩 002215 100（可用 100），现金 96,541.35，health healthy。
- **纸盘 v0.12.20 已 vendored/部署（2026-12-05）**：v0.12.16→v0.12.20（限价单不越过限价、AI 计划 symbol 归一、verify 非交易日不假 FAIL；撮合 v1 默认关闭）；picks 8192 hotfix 保留，`AgentConfig`/`load_config` 实测均 8192；生产 main `9af6950`，仅重启 :8081（母站未重启），版本 **0.12.20**、health healthy、三端口 200；`picks_enabled=false` 未重开（重开归用户/子项目）。`verify-instance --expect 0.12.20` 周末 **PASS**（minute/prices 两条 WARN）；plan #29 仍 pending。
- **Q1 北交所 K 线兜底（2026-12-05）**：实测新浪 `stock_zh_a_daily(bj920156)` 等 920 号段有数，只有停牌 920305 报错；`fetch_kline_data` 在东财失败后对 BJ 走新浪双拉。gate 母 **1631**（+3）/ vendor **1171**；批量回填 **305/305 成功、12,810 行**，920xxx 覆盖 **320/321**，`kline_daily` 最新日 **498** 只；stale >30 日从 320 降到 **4** 只（002717/301139/688121/688496）；920305 停牌无 K 线。财务 308 只全部从现有 `financial_history` 重建，`financial_summary` **5527/5527、缺 0**；688520 `roe_5y_avg` 为空（负 ROE/口径）保留缺失。
- **Q1 单只边界修正（2026-12-05）**：`sina_price.fetch_kline_sina_adjusted` 删除“北交所整体不支持”守卫，改为单只 `JSONDecodeError` 才 `SourceUnsupportedError`（只试一次、不写进度）；920156 正常双拉，920305 单只跳过。行业源复核：新浪 S8 2993 只/74 只 BJ，申万 0 BJ，东财/雪球不可用；275 只 BJ `sector` NULL 是源覆盖缺口，Q0 以 warning 暴露，不插值。
- **结构性修复 S1（2026-12-05）**：新增 `src/data_source_policy.py`，把“市场 -> 有序源链”集中为单一事实源；`fetch_kline_data` 不再按市场写 if，测试/运维探针共用同一链。后续每个缺口按 `docs/data-gap-remediation-20261205.md` §6 的类级/契约/可观测原则做，不再只补眼下实例。
- **交易日前夜预检（2026-12-07）**：`scripts/preflight_trading_day.py` 已部署，08:20 cron 自动跑；自检发现并修复 cron LINES/KEYS 错位（probe 重复、preflight 漏装）和周末 required 的 strict 误红。2026-12-07 plan #29 pending（卖 000848 200，available 200），预检 **PASS**；cron 16 条。
- **Q4 母库备份（2026-12-07）**：新增 `scripts/backup_mother_db.py`（sqlite backup + integrity + 保留 14 份），cron `15 21 * * *`，cron 16 条；生产实测 `stock_dashboard.20261207T013628.db` **3.6G**、integrity **ok**，磁盘 350G 可用。
- **Q2 R5 研究页（2026-12-07）**：新增 `/research` 五块只读视图（市场状态/假设/实验/策略与部署/决策），空值统一“暂无记录”，证据链按 假设→实验→结果→策略→部署→归因→决策；新增 2 条 Web 测试。
- **Q1 验收/Q3 审计/Q5 设计（2026-12-07）**：Q1 通过（`docs/q1-acceptance-20261207.md`）：A2 1.0/1.0/0.8667、daily_close 建表以来 **99.66%**、financial 5527/5527、BJ 行业 320/321、B3 PASS；G1 PASS。Q3 只读审计（`docs/paper-discipline-audit-20261207.md`）账本/备份/ops/m3 无红。Q5 接管门槛（`docs/takeover-gate-design-20261207.md`）当前未达标，不接真实账户。
- **Q2 归因/漂移闭环（2026-12-07）**：新增 `scripts/research_weekly_attribution.py`（上一期 `period_end+1` → 纸盘最新 NAV 日，fail-closed，只写研究表），周五 21:30 cron；手动补跑 11-30→12-04 归因（超额 +2.63%、费用 27.20、已实现 +99），`run_drift` 无信号，`DL-20261128-001/002` 两条 open 已复核 **closed**（滚动均值 +0.60%、胜率 50%）。cron 15→**16 条**（备份 `~/crontab-backup-20261207-100005.txt`）；gate 母 **1673** / vendor **1200**，生产已 pull `0872a99`，`--check` 16 条，dry-run 正确 skip（今日 NAV 未写），Q0 **PASS**，三端口 200。
- **结构性修复 S2-S5（2026-12-06）**：`expected_no_kline` **17 只**（13 无 K 线 + 4 stale，有来源/到期日）/`known_data_gaps`；`sector_csrc/source/level` + CNInfo（274/275 回填，BJ 覆盖 **320/321**，不覆盖 S8/SW `sector`）；688520 `roe_unavailable_reason` 已写；BJ 成交量口径确认为“股”，`volume` **320/320**；B3 全市场复核 **PASS**；Q0 `sector_null` 280→**6**、`stale_by_prefix={}`、`dc_missing_by_prefix={}`；gate 母 **1658** / vendor **1171**。
- **运维补强（2026-12-05/06）**：新增 `scripts/ops_source_probe.py`（每周多板块源能力矩阵）、`scripts/ops_board_canary.py`（每板块数据金丝雀）与 `scripts/preflight_trading_day.py`（开盘前计划/持仓/服务预检），cron 由 11 条增至 **15 条**（备份 `~/crontab-backup-20261205-212901.txt`）；Q0 增加 `daily_close`/`sector` 前缀缺口；文档 `docs/ops-data-sources.md`。实测：源探针 `--strict` **PASS**（920305 unsupported、`index_sina/sh000922` stale 到 2019、`index_tx/sh000922` 12-04）；板块金丝雀 `--strict` **PASS**（5 板块，pipeline 12-04/screening 20/daily_close 5527）；Q0 `dc_missing_by_prefix={}`。
- **Q1 防回归（2026-12-05）**：Q0 增加前缀级系统性缺口守卫（某前缀 K 线 stale>=10 或 `financial_summary` 缺失>=10 直接 FAIL）；周维护在 `refresh_outcomes` 后全量 `rebuild_financial_summaries(None)`，防止非候选/北交所 summary 长期缺失。
- **Q0 验收脚本（2026-12-05）**：新增 `scripts/q0_acceptance.py`（只读）：近 5 日 run_log/screening/AI/daily_close/F1/market_state、A2 三个 plan freshness、B1 服务/端口/cron、F1 事实指数、数据缺口、纸盘持仓/NAV/下一交易日预检。首次运行 FAIL 仅因 cron 漂移（09:30 错 2 分、17:45 窗口被旧 `7-59/15 17-20` 覆盖）；已按仓内脚本重装，`--check` **11 条通过**（备份 `~/crontab-backup-20261205-034145.txt`）；复跑 **PASS**，warning：12-02 AI 19/20、11-30 F1 degraded、plan #29 周末 required 元数据（Q0 已按前一交易日重算；sh000922 收尾已补到 12-04）。
- **F1 指数事实别名（2026-12-05）**：`facts.py` 对 `benchmark_daily` 做前缀/裸码双查（`sh000001`↔`000001` 等），并输出 `asof/stale`；12-04 实测沪深300/上证/深证/创业板均到 12-04；刷新前 `sh000922` 显示 `close=None/asof=11-30/stale=true`，腾讯兜底后已补到 12-04（close 5432.61、stale=false）。回退稿会显式写 stale 日期，不再误报三个指数缺失。
- **基准腾讯兜底（2026-12-05）**：`refresh_benchmarks` 以 `daily_close` 最近交易日为参照，东财/新浪不够新时用腾讯 `stock_zh_index_daily_tx`；只选最新一条源，不合并/不插值，三源都缺则保留旧行并告警。新增 5 条测试；收尾已刷新 `sh000922` 到 12-04（5432.61）。
- **12-05 母项目 NIM 修复 + 12-04 补跑（已完成）**：模型 `nvidia/nemotron-3.5-super-vl-120b-a12b`；`max_tokens` 6000→16000→**98304**（6000 时 reasoning 吃满预算、content=0；先 16000 验证，后拉满到 API 上限），`max_retries=5`，`analyze_batch_parallel` 连续 3 只失败熔断，`run_ai_analysis --retry-failed` 支持换模型后补跑。`screening_result` 12-04 **20/20 策略、ai_failed=0**；`pipeline_progress` **20/0**；`run_log.analyzed_count=20`；`stock_analysis_history` 12-05 20/20。单只 000848 实测 4254 字 AVOID，002192 补跑成功。注意：`ai_analysis_log` 12-04 只有 9 条（慢喂补跑脚本未写全 token 日志），token 统计少 11 条。
- **12-05 调度错峰**：母 AI 分析正常 16:00–17:30；纸盘 :8081 计划窗口 16:30–20:30 → **17:45–20:30**（cron `45,50,55 17` + `*/5 18-20`），退避 **30 分钟**；F1 20:55 在纸盘后；母侧 cron `--check` 11 条通过。模型分工：价值=母项目 NIM Nemotron；量化=纸盘 :8081 也同步母项目 NIM Nemotron（用户决定），`llm ask` 真实 12k prompt 已通过；纸盘配置 `llm_max_tokens=16000`、`llm_timeout=240`、`ask_max_tokens=8192`、`picks_enabled=false`（picks 代码已支持 8192，暂未重开）。
- **12-04 F1 12-05 重新生成**：用 Nemotron 生成 12-04 笔记：run=ok，1593 字、7/7、30 来源、3 引用、0 建议、asof 12-04、`paper:bridge`；`check_news_review`/eval 硬检查通过；20:55 的 fallback 已被 AI 正文替换。
- **纸盘 12-04 收盘**：plan #28 09:31 done，买 **002215 100@6.69**；持仓 002215 100（可用 0）/ 000848 200；20:50 NAV **97,193.12（-2.81%）**，今日 **-34.01**，现金 95,045.12；`prices_ready=True`、`estimated=False`。
- **12-07 计划已执行（#29）**：12-05 10:10 用 `agent run --plan-only --force` 生成，`plan_date=2026-12-07`、asof 12-04；唯一动作母策略 AVOID 卖 000848 200。**09:31:12 done，成交 200@7.51**；持仓剩 002215 100（可用 100），现金 96,541.35，无未终态订单。注意：周一 08:30 `agent tick --force` 会指向 12-08 并写 NAV，不能用来补当天计划。
- **子项目 v0.12.15 + 退避 hotfix**：`git subtree pull` v0.12.15；gate 母 **1623** / vendor **1150**；:8081 版本 0.12.15、`/api/health healthy=true`、三端口 200。`verify-instance` 只剩 `minute_bars=0` FAIL（源无 000848/002215 12-04 bars，手动 sync 仍 0）；`prices_ready=True/today_pnl=-34.01/health/version` 均 OK。母侧 cron 三条 tick（09:30 / 17:45 / 18-20）已加 `PAPER_AI_BACKOFF_MINUTES=30`；subproject issue **#13** 已回复。
- **基准/数据**：`benchmark_daily` 12-04 已覆盖 000001/399001/399006/sh000300；`sh000922` 已由腾讯兜底刷新到 12-04（5432.61）；`sector` NULL（sector+sector_csrc 都空）**6/5527**；`financial_summary` **5527/5527、缺 0**；`kline_daily` 13 只无记录 + 4 只 stale 全部在 17 只 allowlist 内。
- **issue 状态**：母 **#15 已关闭**（12-04 20/20 补跑完成）；**#16 母侧已落地**（模型/时间/退避），纸盘 :8081 已同步 NIM，`:8080` 仍需子项目同步；#14 数据契约、#13 部署 v0.12.2 仍开。子项目 #12（basis）v0.12.10 已修，12-04 成交确认；#13（退避可配置）已回复；#9/#7/#3 仍开；#11 已修但开。
- **门禁**：母 **1723** / vendor **1295**（代码 `9fefcb5`，vendor v0.12.49/tag `d4e175c`；含 preflight/Decimal 修复；含 S1 数据源策略 + S2-S5 缺口台账/行业兜底/ROE原因/B3/成交量口径 + 运维探针/金丝雀/开盘预检/母库备份 + R5 研究页/R6 快照审计 + 每周归因/漂移 + AI 批次限速/超时/尝试台账/候补补位 + 筛选漏斗台账/报告 + 主列表动态化/历史页 + 研究/提交规程 + R6-lite/H-003 行业/市值/日期中性/复权审计/分桶 + coverage 索引 + 审计修复/条件单双闸）；生产 main 同步后 Q0 PASS；三端口 200。

### 12-03 基线（历史，保留）

- **12-03 母流水线**：run `20261203_153025` completed 15:30:25→15:35:59（334s）；screening 20；AI 20/20（16:07–17:02，0 失败）；12-02 同类 340s、20/20。`pipeline_progress` screened 20/20。
- **12-03 F1 降级后已恢复（gate 通过，已部署 eb64f59）**：15:45 首跑 ok（30 条/0 事件）；20:55 刷新正文 LLM 返回空（`llm_empty`），旧逻辑用 2698 字回退稿覆盖了已发布 AI 笔记。修复：`run_close_review(..., allow_fallback=False)` + scheduler 传 `allow_fallback=first_attempt`，刷新失败保留旧笔记、只把 run 记 degraded；当天无笔记仍写回退稿。23:43 重启触发当日刷新，23:50 成功（run=ok，1373 字，7/7，2 引用，0 建议，asof 12-03），12-03 笔记已恢复为 AI 正文；失败保留路径由 2 条回归覆盖。
- **纸盘 12-02/12-03 买入被 basis 拒**：plan #26/#27 都写买 002215 100 + 持有 000848；09:30 `ai:decide` 均报 `拒绝：basis 含未知数据字段`（basis 写顶层 `ai_trade_strategy.signal/buy_zone`，白名单只认 `screening` 前缀），两天无成交；最后成交仍是 12-01 卖 000792/603979。12-04 plan #28 pending（asof 12-03，freshness 1.0），仍写买 002215。已提子项目 **[paper-trading#12](https://github.com/oldfunk/paper-trading/issues/12)**，母侧不改 vendor，等 tag。
- **NAV/基准**：12-03 收盘 NAV **97,227.12（-2.77%）**，今日 -14.00（-0.01%），现金 95,719.12，持仓 000848 200@7.465（市值 1,508）；12-02 97,241.12、12-01 97,201.12。`sh000300` 到 12-03；`sh000922` 仍 11-30（落后 3 个交易日；主策略基准是 sh000300，绩效不受影响）。
- **数据/健康**：`daily_close` 12-03 5527/5527，screening 20/20 有 K 线；`financial_summary` screening 20/20 有，全市场仍 308 只缺；`kline_daily` 13 只无记录 = 10 只退市 + 3 只活跃（601059/601198/920305）；`stock_snapshot.sector` NULL 280/5527（5.1%）。`:9527/:8081/:8080` 200，服务 active；`verify-instance.sh --root /home/nec/stock-dashboard/paper_trading --port 8081 --expect 0.12.8 --allow-external-minute` PASS（0.12.8，分钟线 48 根最新 15:00，`today_pnl=-14.0`，`/api/health healthy=True`）。
- **巡检口径**：`check_news_review` / `news_review_eval --check` 硬检查通过；12-03 23:50 后 run=ok。但两者都不看 `news_review_run.status`，20:55 的 degraded 是人工从 run 表发现的；`check_paper_agent` 绿（只看计划 pending），看不出买入被拒。两处都要人工补看 run/op_log。
- **门禁**：本次生产 worktree gate 母 **1621**（1619→1621，+2 回归）/ vendor **1139**（`test_ops_t126` cwd 已知失败，记录不阻塞；基线 1140 不降）。

### 12-01 基线（历史，保留）

- **F0 收盘检阅完成（提前）**：11-25/26/27 三份真实新闻笔记已发布到 `ai_journal`（`note_type=close_review`）；引用 14/11/18 条、无效引用 0、买卖建议 0；NAV/成交按笔记日期截断。`/news` 页与首页"收盘检阅"卡可读。
- **F1 代码就绪**：15:45 首跑 / 18:30 重试 / **20:55 面板 asof 到当天时刷新当日笔记**（不覆盖人工批注）；新闻源扩到财联社/东财快讯；P0/P1/P2 规则事件只落库提醒，不交易。
- **组合变量接实际收益**：收盘检阅优先 GET :8081 `/api/performance|overview|positions`，写入 total_return / 已实现盈亏 / 费用 / 胜率 / 最大回撤 / 暴露 / 今日盈亏 / 逐仓未实现；失败回退 E0 桥。11-28 dry-run 已让模型在第 4 节写出"截至 2026-11-27，累计 -2.87%，已实现 -2859.54，费用 40.68，MDD 4.17%，暴露 15.16%"。新增 `/api/paper/performance`。
- **E2/B3 完成**：`paper_execution_quality.py` 逐笔 VWAP/区间/收盘偏离（7 笔，2 笔在当日高低点外，记录子项目按昨收撮合）；`paper_weekly_audit.py` 11-20→11-27 兑现率 100%、费用 30.47 元、换手 18.36%。
- **E3 绩效页完成**：`/performance` + `/api/performance`：纸盘 vs 沪深300（共有交易日、累计超额），AI 信号前向收益按 BUY/HOLD/AVOID 汇总；已按子项目 issue #12 修正为**只统计所选基准、按 analysis_id 去重**（生产 570 条/60 日 264 条，不再是 1140/528）。
- **子项目 finding 已处理**：`oldfunk/stock-dashboard#12`（`/api/performance` analysis×benchmark 双计）修复并加回归；子项目只读、未改母码。
- **F1.5/F5 补齐**：市场级 P2/P0 事件（指数单日 ±3%，≥5% 升 P0；成交额 ±50%）已并入收盘检阅事件；`scripts/news_review_eval.py` 可查章节/引用/建议/面板 asof，带人工标注时算 precision/recall，`--check` 硬失败 exit 1；标注模板见 `docs/news-review-annotations-template.json`。
- **F2 周报**：`src/news_review/weekly.py` + `news_weekly` + 周六 09:30 调度 + `/api/news/weekly` + `/news` 周报区；本周（11-23→11-27）已生成，日间重复主题/事件/组合实际收益/下周关注/来源。
- **E4 分析上下文**：20 只单股分析 prompt 现在带只读组合上下文（实际收益/持仓/待执行计划，面板优先、桥回退、300s 缓存），并明确"不得据此给交易建议"。
- **R3 策略/归因**：`S-BASE-v0` 已登记（7 门+五维权重）；CLI `scripts/research_strategy.py` 支持 new/promote/retire/deploy/attribute/drift；部署 `D-20261128-001`（100,000，2026-09-28 起）；11-20→11-27 归因已落库（总收益 +1.31%、超额 -1.43%、费用 30.47、regime risk_off）；漂移写 `DL-20261128-001`。
- **数据质量与巡检**：`scripts/data_quality_report.py` 查出 2026-10 分析记录两边都缺、market_state `pe_percentile_5y` 近 10 日全缺、daily_close 近 10 日 ≥98%；`scripts/check_news_review.py` 可做收盘后硬检查。
- **收尾路线定稿**：`docs/value-project-roadmap.md`（Q0 稳定验收 → Q1 数据 → Q2 研究 → Q3 纸盘纪律 → Q4 产品 → Q5 接管设计）；真实账户接管不在本轮开工，终局目标不变。
- **数据决策（11-28）**：2026-10 分析缺口**不重建**（无原始文本，重建非 PIT，按“缺就缺”处理）；`pe_percentile_5y` 已按“5 年年报 EPS/PIT 全市场 PE 中位数”实现并回填，11-27 分位 **62.9%**、覆盖 **98.7%**；13 只活跃股无 K 线先归因/白名单，不硬凑 100%。
- **R4-lite 已落地**：`/llm` 新增“研究助手”卡（默认开启；跟随分析模型或自定义模型/Key/地址）；只读假设/实验/结果，生成实验复核备忘录，带引用/未知引用/建议/数字校验；不写策略、不下单。E-H002b 真实试跑通过（1 分钟，引用 E/R、无建议）。
- **纸盘（11-30 盘中）**：plan #24 09:30 done，买入 **000848 100@7.43**，现持仓 000792 400 / 603979 100 / 000848 200；live 总资产 97,119.31（data_asof 11-27），11-27 收盘 NAV 97,125.32（-2.87%）。
- **今日流水线异常慢（已修）**：15:30 启动，16:59 才完成筛选；根因是财务增量用“距今天数 >60”，09-30 报告在 11-30 正好 61 天，800 只候选全部重拉。已改为按“本应披露的最新报告期”判断（`expected_latest_report`），下一交易日不再全量重拉；今日进程仍跑旧代码，需 19:00 后重启生效。
- **:8081 健康条假红已由子项目修复**：v0.12.8（issue #8/#9/#11）；engine 关闭时标 `disabled`、不要求心跳；母侧 engine 绕过 cron 已移除，现为 **10 条**（含盘中分钟线采集），`healthy=true`。
- **分时/实时估值已补**：新增 `scripts/minute_sync_mother.sh` + 盘中每 5 分钟 cron，只采持仓分钟线；`:8081 /api/intraday` 由 `available=false` 变为有曲线，`overview.today_pnl` 可估算（estimated=true）。上游已提 **[paper-trading#9](https://github.com/oldfunk/paper-trading/issues/9)**（第二实例 minute 采集/空态），由子项目优化。
- 门禁母 **1619** / vendor **1140**；基线已更新；母套件超时下限 900s。
- **vendor v0.12.8 已合流（2026-12-01）**：含 issue #9 分时/`intraday_enabled`、issue #11 摘要一致性、ops 按实际 bar_source、母库日线混序列修复；vendor 1111 → **1140**；:8081 `verify-instance.sh` PASS（0.12.8，`today_pnl=-4.18`，分钟线最新 15:00）。
- **vendor v0.12.0 已合流（2026-11-28 晚）**：远端 main 的 `paper-trading v0.12.0`（squash 032b896..0091b9b）合入 nightly，无冲突；vendor 用例 996 → **1107**。v0.12.0 的 `test_audit_passes_local_secrets` 要求 secrets 0600，gate 仅对 vendor 套件用 umask 077，vendor 1107 全绿；母侧功能不受影响。:8081 生产进程仍归子项目，母方未重启/未改其配置。

> 以下为 11-24 及更早的历史状态，保留原文（只追加不删）；最新状态以上面为准。

- **vendor v0.10.1（2026-11-24）**：`git subtree pull --prefix=paper_trading paper-upstream v0.10.1 --squash`（单向 tag 流，无冲突），vendor 树与上游逐字节一致；vendor 用例 993 → **996**（基线已更新）。
  - **用户报障修复**：:8081 控制台切换投资方案反复索要 API Key。根因是第二实例与 :8080 不同 origin，localStorage 的 admin_token 不共享；内置方案切换只写 gitignored 的 `strategy.local.yaml`，本不该要求口令（实测我们的 secrets **有** provider Key，但 UI 仍走接管流程，体验上等于死循环）。现在内置方案（mother/general）且不改自定义指令时免口令；`custom` 或改指令仍需口令（指令会进 prompt）。
  - **顺带修复**：旧线实例没有 `rq_intents` 表，`/api/intents` 曾 500；现返回空列表 + `unavailable`。
  - 上游全量 **996 passed / 13 skipped**；生产 gate 与 :8081 冒烟在 deploy.sh 中执行。
  - **生产验证（2026-11-24 凌晨）**：gate 母 **1522** / vendor **996**；:8081 重启后 `/api/intents` **200**（空列表 + `unavailable`）、`POST /api/schemes/active {"name":"mother"}` 免口令 **200**、三端口 200。上游 v0.10.1 **只有 tag、没有 GitHub Release**（由子项目自行决定是否发布）。

- **子项目 v0.10.0 合流（2026-11-23；发布为母方越权，已纠正）**：
  - `git subtree pull ... paper-upstream main`（16+ 提交）→ 冲突 3 个文件（`agent/loop.py`、`agent/mother_strategy.py`、`tests/test_mother_strategy.py`；上游已合入 PR #6，以 theirs 解决）；vendor **993 passed / 13 skipped**。
  - 母方**越权**代改 `__version__`、打 tag `v0.10.0` + GitHub Release；2026-11-24 用户纠正，发布权归子方。子项目随后自行发 **v0.10.1**（仅 tag、无 Release）。
  - 内容：母策略闸门/AVOID 强制离场（PR #6）、**T96 计划新鲜度**（逐只覆盖率、持仓必须当日，修 #5）、卖→买→hold 执行顺序、面板 P1/P2（收益曲线/今日分时/FIFO 已实现盈亏/CSV）、daily-check 交易动作终态门禁。
  - **交互注意**：T96 要求持仓当日 K 线；母侧 16:30 计划依赖 `sync_data` 的本地当日 bar，若源未发布会 `no-fresh-data` 重试（17:00 二次刷新是 A2，待做）。

- **11-23（周一）收盘复核**：
  - **plan #19 执行**：买 **603979 金诚信 100@43.98**（母策略买入区间 40-45），佣金 5.00；持有 000792 400、000426 100。
  - **NAV 11-23 = 96,363.32（-3.64%）**：现金 81,186.32 + 400×21.53 + 100×19.65 + 100×46.00。
  - **plan #20（11-24）已生成**：卖 **000426 100**（母策略 AVOID，代码层强制离场）、持有 000792/603979。
  - 基准：`sh000300`/`000001`/`399001`/`399006` 到 **11-23**；`sh000922` 仍 11-20（来源滞后，标 stale）。当日纸盘 **+0.52%** vs 沪深300 **+0.09%**（日超额 +0.42pp）。
  - 流水线 run **870** `completed` 20/20（AI 17:15 完成）；kline 轮换 435/600、当日 K 线 0（腾讯晚发，次日自愈）；market_state pass。
- **A1b/A5b 兜底上线（cron 5 → 7 条）**：16:30 NAV 因 15:50 raw 未发布跳过（`day_no_today_bar=3`），新增 **20:50 `nav_close_mother.py`**（幂等补写）；16:04 指数首刷 0 行（东财断连 + 新浪未发布），新增 **20:45 `refresh_benchmarks.py`**。两条均已手动验证，明日观察自动执行。

- **修复工序开工（A1 + E0 + Issue #10）**：
  - **A1**：11-20 收盘 NAV 已复算并校正时间戳——`nav_history` id=13，total **95,867.37**（现金 85,589.37 + 持仓 10,278），`op_log[nav:close]` 留痕；根因（`daily_bars_raw` 为空）用 `scripts/fetch_mother_raw.sh` + **15:50/20:40** 两条 cron 补上（母侧 cron 由 3 条变 **5 条**）。周一 16:30 观察自动写入，连续 3 日达标才算 A1 关闭。
  - **E0**：新增 `src/paper_bridge/`（只读桥底座）——`mode=ro`+`query_only`、显式合并树路径（不自动发现 :8080）、缺库/缺列/被锁一律 `unavailable` 降级；8 条夹具测试；gate 母 **1513→1521**。
  - **vendor 计数说明**：周六凌晨 gate 的 vendor **914/918** 是已知墙钟 flake（`test_minute_supply_t59` 2 例 + `test_bar_source` 2 例；后者 fixture 的 `_weekday(-1)` 在周六会回退成与 `_weekday(0)` 同一天）。非回归，工作日复跑应回 918。
  - **Issue #10（子项目数据契约请求）已处理**：`benchmark_daily` 原仅周六刷新、实测 stale 约一周；调度器改为**每交易日流水线后** `refresh_benchmarks`（东财优先/新浪回退，失败只告警）。契约裸码 `000001/399001/399006` 提为 `CONTRACT_INDEX_SOURCES` 并补测试；文档锁定两套键、价格指数不复权、15:30 后可用的口径。`stock_snapshot.sector` 契约写入表清单（缺省 NULL 不回退）。门禁 **1521→1522**。

- **11-19 运行日复核（22:13）**：母项目 run **867** `completed`（15:30:17–15:42:00；5527 → 817 候选 → 20 只，ROE 覆盖 816/817 过闸）；AI 分析 **20/20** 成功（glm-4.5-flash，15:47–17:06），数字抽检 13 只命中（约 0.65 处/只）、自洽检查 1 例（002648 moat≤2 给 BUY）；kline 轮换补 **395/600**（1502s 预算用尽）、**当日 K 线仅 5 行**（腾讯 bar 晚发布，次日自愈），`daily_close` 当日 5527 全；`market_state` 11-19 快照已落。三服务 200、近 3h 零 ERROR。
- **母方案策略纠正（vendored 热修，已部署 :8081；上游 [paper-trading#6](https://github.com/oldfunk/paper-trading/pull/6)）**：发现 plan #15 买入 **601899**，而母项目自己的分析是 **HOLD、买入区间 8-12、现价 23.88**——根因是 `screening_detail()` 根本没查 `ai_trade_strategy`（上下文看不到母策略），参考信号仍是 MA5/20。修复：母方案参考信号换成母策略（signal/buy_zone/stop/评分）+ `MOTHER_RULES`；`_execute_actions` 加**买入硬闸门**（缺分析/过期/非 BUY/超区间即拒，拒因进 `ai:decide`，fail-closed）。
  - 验证：32 条单测；隔离副本复演 → 旧 plan #15 的买入被"母策略信号=HOLD"拒绝、AVOID 持仓 002192 被强制卖出；**新 plan #18**（卖 002192 + 买 000426）两笔都成交（卖 200@43.15、买 100@19.82，T+1/费用正确）；vendor gate **918**（基线 886→918）。
  - **计划已按母策略重生成**：11-19 23:45 用 `agent tick --force` 生成 **plan #18**（`pending`，11-20）；#15/#16/#17 均 `superseded`；计划 JSON 含 `actions_rejected` 与 AVOID 强制卖出，明天 09:30 执行（`check_paper_agent.py` 绿）。
  - **新发现（未修，记录在案）**：母侧 `nav_history` 从 10-22 起没有收盘 NAV——`_snapshot_close_nav` 要求当日 **raw** 收盘，而母侧 `data.db.daily_bars_raw` 为空（raw 由独立版的 `data fetch-raw` cron 供），`daily_close` 虽有当日不复权收盘但没有 integration 接口。要么补 raw 同步，要么加 `daily_close` 契约；**不能拿 qfq 价冒充 raw**。
- **母侧纸盘第一份真实计划（#15）**：16:31 首跳撞 zhipu **429（code 1302）**、16:36 重试成功；`plan_date=2026-11-20`、`asof=2026-11-19`、20 只标的，动作 = **买 601899 紫金矿业 100 股** + 持有盐湖/融捷。体检脚本绿；明天 09:30–10:00 执行。
  - **新发现（已提上游 [#5](https://github.com/oldfunk/paper-trading/issues/5)）**：`asof` 取所有标的的 **max**，20 只里只有 3 只有 11-19 K 线，买入标的 601899 的末根是 11-18——决策实际用的是昨天收盘，计划却标记为今天。执行侧只有 30% 偏离闸，防不住"差一天"。

- **母侧子项目（:8081）AI 交易员断档三周，已恢复（`751bb7f`）**：用户观察"10 月底后没跑过计划和交易"，取证确认——`agent_plans` 最后一条 **10-26 一直 pending**、`op_log` 最后一条 **10-23 16:47**、`fills` 停在 10-08；nec crontab 里只剩独立版 :8080 的任务。**根因**：母侧运行时配置只存在于 crontab，10-23 后一次重写把三条任务全丢了，面板仍 200 所以完全静默。
  - 修复：`scripts/install_mother_agent_cron.sh` 把三条任务（当时）写进仓库（幂等安装 + `--check`），已在 nec 安装并实测"删一条→check 报缺→install 补回→check 通过"；后扩为 7 条（raw/NAV/指数兜底）。
  - 路径/口径：CWD=`paper_trading/`、母 `.venv`、`--scheme mother --pool-from screening --pool-limit 15`；`calendar sync` 已跑（母库日历覆盖到 2026-12-31）；LLM 连通性实测（`llm models` 与一次 `llm ask` 均 ok）。
  - **回流上游**：同一套经验整理成通用版 `deploy/install-instance-cron.sh` + `docs/second-instance.md`，已提 [paper-trading#4](https://github.com/oldfunk/paper-trading/pull/4)（只加部署/文档、不改运行时；用假 crontab 验证了 check→install→check→幂等）。
  - **已观察到**：11-19 16:36 生成 plan #15（见上）；明日 09:30–10:00 执行（买入会被新闸门拒绝）。验收命令见 `docs/architecture.md` §9.7。

- **母侧纸盘两个窗口已用隔离库端到端预演（2026-11-19 凌晨）**：生产账本 `sqlite .backup` 到 `/tmp/pt-sim`，直接调用 `AgentTrader.tick` 注入时刻，不碰生产：
  - 计划窗口（模拟 11-19 16:45，`force` 越过"定稿到今天"检查）：**LLM 真实调用**，plan **#15** 落库、`plan_date=2026-11-20`、`asof=2026-11-18`，约 2 分钟。
  - 执行窗口（造 11-19 pending 计划，模拟 09:35）：`BUY 100 000792 @21.590` 成交，佣金 **5.00**（地板）、过户费 0.0216、印花税 0；持仓 400→500、**可用仍 400**（T+1）；现金 78955.79→76791.77。
  - 结论：计划/执行链路的代码路径已验证；真实 cron 的两个窗口仍需到点复核（用下面的体检命令）。
- **新增 `scripts/check_paper_agent.py`（一次性体检，不是守护进程）**：cron 三条是否齐全 + 收盘窗口后有没有下一交易日计划 + 开盘窗口后今天的计划是否 `done`；休市日只查 cron。只读账本、不调 LLM、不下单。实测：实际时刻/09:35 绿；`--now 10:30` 红（"今天没有任何计划"）、`--now 18:50` 红（"没有 2026-11-20 的计划"）——正好是本次停摆的形状。
- **`audit_no_data` 按任务语义归类（`ccbde24`，main）**：生产库 3209 条 no_data 里 **3193 条 unattributed** 全部是"有行情也有财务"，按形态永远分不出来。改为看 `backfill_progress.task`：
  - `price_depth` + 有行情 → **`no_early_history`**（2911 条）：早段窗口取不到更早行情（上市晚于目标起点/源无早段），限流会记 partial 重试。
  - 财务三任务（`em_deep_gap`/`em_full_gap`/`interest_coverage_backfill`）+ 有行情有财务 → **`financial_partial`**（282 条）：目标字段上游不提供。
  - 未登记任务仍 `unattributed` → **exit 1 不变**（fail-closed）。
  - 验证：真实库 **unattributed 0 / rc=0**（3209 = 2911 + 282 + 10 delisted + 6 ambiguous）；单测 29 passed；当批 gate 母 **1502 passed**（基线 1495→1502；当前基线见 `scripts/gate-baseline*.txt`：母 1522 / vendor 996）。
- **muse 分支审查（`origin/muse/stock-dashboard-fixes`，2 commit，均未合）**：
  - `fe4bfbd`（加"有行情缺财务"桶）**不改**：真实库 **0 命中**，退出码仍 1；它引用的"192 只"是 `coverage_gaps()` 里批10-c 的跨库缺口数（今天为 0），不是 no_data 计数。
  - `58ac76d`（`TradingBridge` CWD 错位拒绝建空库）**逻辑有效**（实测旧代码静默建 61KB 空库、新代码报错不落盘、正确 CWD 与全新安装不受影响），但改的是 vendored `paper_trading/`，按协议只能走上游 issue + tag；当前 :8081 用绝对路径、:8080 CWD 正确、cron 均 `cd` 在先，无现网暴露。
  - 附带实证：配置读失败时 `TradingBridge` **静默回退默认参数**（cash 100000 → 1000000），比空库更危险，待上游评估。
  - **收尾**：两条发现转上游 issue [paper-trading#3](https://github.com/oldfunk/paper-trading/issues/3)（含实测输出与提案补丁）；审查分支 `muse/stock-dashboard-fixes` 已删除，代码 0 行合入。

- **门禁加固（`5ef42f8`，已在 main 与 nec 双树）**：`scripts/gate.sh` 装上 `pytest-timeout` 后，母/vendor 套件都带 `--timeout=180`（`GATE_TEST_TIMEOUT` 可调），**挂起会报出用例名**而不是只报"卡在 96%"；插件缺失自动降级为整批 600s 兜底并提示。`pyproject.toml` 新增 `[project.optional-dependencies].dev`（pytest / xdist / timeout）记录测试期依赖，**不进运行时**。生产 venv 已装 pytest-timeout 2.4.0（pytest 9.2.0 不变）。
  - 验证：挂起样例 `--timeout=2` → 2.04s 失败并点名用例；`/home/nec/sd-verify` @ `5ef42f8` 全量 gate rc=0：母 **1495 passed / 369.34s**、vendor **886 passed / 13 skipped / 154.07s**，合计 523s。
  - 教训（写进脚本注释）：11-17 那次"超时"无法归因，本次改动把归因成本从"重跑整批"降到"看一行失败信息"。

- **v2.2.0 已发布**：在 v2.1.0 基础上按小版本号进位（tag `v2.2.0` + GitHub Release）。内容 = 子项目 vendor v0.9.0 合流 + 母侧子项目面板可用/可下单的端到端验证。
- **母侧子项目（:8081 合并树）可用与下单验证（隔离库 + 线上写路径）**：
  - 面板根页与全部读接口 200（`/api/status`/`engine`/`positions`/`cond`/`schemes`/`quotes`）。
  - 线上 :8081 实际挂条件单 → `armed=1` → 撤销 → `cancelled`，无口令写操作 **403**（口令门禁生效）。
  - 隔离库（复制 `data.db`/`paper_account.db`，不动生产账本）跑 CLI 真实成交：买 100 股 000792 @20.01 成交（佣金 5.00 地板、过户费 0.02、印花税 0）；持仓 400→500，**可用仍 400**（T+1 冻结生效）；同日卖 500 被风控拒（`Insufficient available volume`），卖 400 成交；面板 `/api/status` 同步反映现金 78955.79→76949.77。
  - 结论：母项目自己的子项目部分（面板读写、条件单、真实撮合/T+1/费用）可正常使用和下单。

- **v2.1.0 已发布**：annotated tag `v2.1.0` + GitHub Release（Latest），main=`e9b39f2`。发版物：版本号单一来源 + 页脚显示 + 数字抽检修复 + vendor v0.9.0。
- **15:30 首跑验证通过（新参数首跑）**：`run_log` id=865 `completed`、`analyzed_count=20`；20 条分析 15:47–16:33 全部 `glm-4.5-flash`、0 失败（串行 1 并发，单只约 2–3 分钟，上游仍拥堵）。数字抽检新口径下偏离 **10 处 / 20 只 = 0.5 处/只**（旧抽检器约 1.0–2.0）。kline：活跃池 23/23、全市场轮换补 600/600（400s）。
- **子项目 vendored v0.8.0 → v0.9.0（`subtree pull --squash`，零冲突）**：53 文件 +5789/−87，无依赖/schema 变更；vendor 用例 **886 passed / 0 failed**（此前 3 个既存失败已由上游修好，`gate-baseline-vendor.txt` 772→886）。:8081（母侧合并树面板）已按新代码重启验证。
- **AI 模型**：glm-4.5-flash（→4.7-flash）。设置：max_tokens **98304**（API 上限，131072 被拒）、**thinking 显式开启**、json_mode 开、并发 1、rpm_limit 40。数字抽检器已修（41% 误报）。
- **部署纪律**：nec 的 `git pull` 必须核对 `git log -1`（曾因本地 scp 改动静默失败，部分部署未生效）；推送只从本地发起。
- **qfq 重锚产线首验通过（批20，11-13 提前实测，不等周六）**：dry-run（锚点 11-11、目标 60、多锚 24）→ 真跑 60 只全部重锚（0 partial、写 3600 行、191s）。**验收全过**：多锚票数 **24 → 0**；进度表 60 只 covered=2026-11-11；抽样 002582 窗口内 scale 一致（台阶消除）；区间收益率 10-29→10-30 = **9.96%** 与真实一致（修前虚高 1.68pp）。
- **深层周刷新产线首跑 + EM 段判据修复（今日，`858679c`）**：ic 段完成（4,747 done / 27,995 行）；EM 段 27 只全部 no_data、写 0 行——真根因：EM 段判据"ic 或 fcf 任一缺"，而 ic 对非金融股恒空（批19 第三层根因连带）→ 每周重复白拉。**修复**：`EM_WEEKLY_FIELDS=("fcf",)`，周六 EM 段只对 fcf 负责，ic 归 ic 段（mainfin）。**EM 路径本身实证生效**：27 只 fcf 26/26 已填、09-30 fcf 覆盖 115→216；覆盖率低（~25%）是处理慢（40 只/周），不是失效。**待生产重启生效**（改完时在 15:30–19:00 禁重启窗口内）。
- **批21（研究页）在途**（Qoder，Issue #9 派工帖 `6846953457`）：路由+模板（实验列表/详情）、分域桶显示 n、新旧 splits 兼容、ci_rule/敏感性展示；纯展示层，`src/research/` 不动，基线 `origin/main@2c5168e`。
- **批18-a 前置阻断已解除**（裁定 2 `2c5168e` 修复后），待评估/派工。
- **Qoder 连带跟进项两个**：kline 新鲜度杠杆（daily_close 定期合并进 kline_daily）、`mark_backfill_done(covered_report_date=None)` 回落年报日的语义碰撞。
- **分析写入方已恢复**（2026-11-16 修复）：本地 AI 分析自动触发已恢复（调度器 + `.env` 加载）；11-17 首跑 20/20。
- **生产状态（11-17 复核）**：三服务（:9527/:8081/:8080）全 200、近 24h 零 ERROR、流水线每交易日 completed；ic 覆盖率 41.4%（62,483/151,038 行）。

## 下一步方向（按此顺序，一次一步，每步带生产证据）

> **开发路线见 `docs/roadmap.md`「2026-11-24 起」与 `docs/value-project-roadmap.md`（Q0–Q5）**；P0 详细工序见 `docs/remediation-20261121.md`。

1. **12-21（周一）交易窗口**：plan **#39 pending**（12-21，15 个动作全 hold、`conditions=[]`）、freshness 1.0、持仓 002215 100 / 002648 100。本轮两项修复已部署（`9fefcb5`/`35fa230`，gate 1723/1295，preflight 实测 PASS）；开盘前只读核对 08:20 preflight PASS、09:30 tick 0 成交预期、16:00 AI 批次自选池 000504/002582/600418 是否恢复、17:45 新计划与条件单、Q0。`agent.local.yaml` 仍仅 `rebalance_enabled=false`。
2. **纸盘计划质量（paper-trading#21，P1）**：plan #36 在母 BUY/区间内以“已用买入额度”清仓 002215，次日 #37 回补（费用 15.38、往返净约 -8.35）；plan #35 同样臆测额度；#38/#39 在 v0.12.49 后仍有“今日已买入/T+1”日期混淆。需子项目加卖侧纪律（母 BUY/HOLD 无 stop/target/AVOID/论点破坏时拒绝常规清仓）+ 摘要额度断言校验 + 日期上下文；并确认 `universe_limit=15` 是否漏 rank18/20 BUY（002128/600398）。
3. **H-003/H-004 研究（暂缓，Q2 12-26 到期）**：H-003 初步止于 12-13（评分不预测 20/60 日超额、中性后 H1/H2 方向翻转、80-90 档 -5.5pp、PIT 审计剔除跳变后结论不变）；下一步 H-004b（80-90 价值陷阱/拥挤）、PIT 总回报/全市场对照，120/250 日等 2027 年。无研究备忘录不改 S-BASE-v1 阈值/仓位。
4. **AI #15 已关闭**：12-04 补跑完成；后续按 12-07 正常批次观察，不再单独补跑。
5. **Q0 稳定验收（已完成 2026-12-05）**：`scripts/q0_acceptance.py` 首次 FAIL 仅 cron 漂移，重装后 **PASS**；A2 三日 freshness 1.0/0.8667/0.8、F1 五日内 4 ok + 11-30 degraded（历史）、B1 三端口/服务通过。剩 12-07 开市预检与 12-08 计划。
6. **Q1 数据可信（已完成 2026-12-07）**：见 `docs/q1-acceptance-20261207.md`。A2 1.0/1.0/0.8667、daily_close 建表以来 **99.66%**、财务 5527/5527、BJ 行业 320/321、B3 PASS；13 无 K 线 + 4 stale 全在 17 只 allowlist，2026-10 已登记不重建。G1 PASS，Q2（12/08 起）可进入。
7. **Q2 分析与研究（12/08–12/26）**：基线见 `docs/q2-research-status-20261207.md`。R5 `/research` 五块页已上线；H-002 supported、E-H002b inconclusive、H-001 分档非单调未定论；**两条 drift_alert 已于 12-07 复核关闭**（新增 11-30→12-04 归因：超额 +2.63%，滚动 2 期均值 +0.60% ≥ 0；已平仓胜率 50% ≥ 30%）；F5 需人工标注。**R6 当前 blocked（4/4 实验快照校验失败）**：当前 snapshot 只是 manifest、非不可变副本；策略见 `docs/research-snapshot-policy.md`，历史实验不补假数据。
8. **Q3 纸盘纪律（12/15–01/09）**：C0 dry-run、执行质量、风险预算、B1 收官；仍不接真实账户。
9. **Q4 产品收尾（12/22–01/23）**：日报/周报/巡检/备份、v2.3/v2.4。
10. **Q5 接管设计（2027-01 起）**：门槛与评估方法已写入 `docs/takeover-gate-design-20261207.md`；当前明确“未达到门槛”，不接真实账户、不实现真实下单。
11. **批21 验收 / 批18-a 派工 / Qoder 两个连带项**（与主线无冲突时做）。
12. **候选池设计（12-08 起，先 A 后 B）**：见 `docs/candidate-pool-design-review-20261207.md`。第 1 步漏斗台账（prefilter/gate_pass/selected/reserve）+ 多策略 union 收口；第 2 步 `analysis_date` 按 run_id 修正 + 首页当前/历史分区；第 3 步再评估 `analysis_limit=30`（12-07 基线：20 只约 44 分钟/70.6 万 tokens，40 只约翻倍）。

## 已知隐患

- **002215 条件单 #2 状态残留（2026-12-13 复核；已解决）**：`conditional_orders` 有效期 2026-12-10 已过，v0.12.46 部署后已由子项目 `expire_due` 标 `expired`（12-13），不再常亮 armed；无风险。
- **F1 20:55 刷新已改为保留旧稿（2026-12-03 修复，2026-12-04 首次线上验证）**：12-03 旧逻辑把回退稿覆盖 AI 正文；修复后刷新失败只记 `news_review_run=degraded`。12-04 16:29 首跑 `llm_empty`，回退稿 2808 字（asof 12-03）；20:55 刷新仍空，20:57 日志“保留当日已有笔记”，`ai_journal.updated_at` 仍是 16:29——防覆盖生效；12-05 用 Nemotron 重新生成 12-04 笔记：run=ok，1593 字、7/7、3 引用、0 建议、asof 12-04、`paper:bridge`；`check_news_review`/eval 通过，fallback 已替换。
- **子项目 basis 白名单拦住合法买入（2026-12-02/03 实录，paper-trading#12，已修）**：v0.12.10 增加 `ai_trade_strategy.* -> screening.ai_trade_strategy.*` 归一化；v0.12.15 已 vendor 到 :8081，12-04 plan #28 成交 **002215 100@6.69**；issue #12 等子项目关闭。
- **12-04 AI 补跑完成（mother #15 已关闭）**：`screening_result` 20/20 策略、`ai_failed=0`；`pipeline_progress` 20/0；`run_log.analyzed_count=20`；`stock_analysis_history` 12-05 20/20；模型 NIM Nemotron。根因 `max_tokens=6000`（reasoning 吃满、content=0）→ 16000→**98304**；4 只数字抽检 1-2 处偏离（002709/920156/601872/002192），保留未阻断；`ai_analysis_log` 12-04 仅 9 条，token 统计少 11 条。
- **纸盘 LLM 退避 30 分钟 + 错峰（2026-12-04/05，hotfix + paper-trading#13）**：v0.12.15 `AI_BACKOFF_MINUTES=30`；母侧 hotfix `int(os.getenv("PAPER_AI_BACKOFF_MINUTES","30"))`，三条 tick cron（09:30 / 17:45 / 18-20）设 30 分钟；纸盘计划窗口改为 17:45–20:30。21:17 force 仍 1302；plan #29 未生成。下次 vendor tag 会覆盖 hotfix，issue #13 跟踪可配置退避。
- **模型调用频率分析（2026-12-04 实测）**：母 12-03 42 POST / 13 429，12-04 102 POST / 98 429（96%）；纸盘 12-04 28 次 plan（25 失败）vs 12-03 6 次。`rpm_limit=40` 没打满；问题是 20 次/只重试 + 原 5 分钟 cron + 同 key 跨进程并发。已改纸盘 17:45–20:30 + 30 分钟退避；母侧 **max_retries=5 + 连续 3 只熔断已做**（12-04 20/20）。
- **12-07 计划缺口已补（#29，2026-12-05）**：12-04 晚计划生成被 NIM 429/1302 打断，12-05 10:10 用 `agent run --plan-only --force` 补生成 12-07 计划（pending，asof 12-04，卖 000848 200）。周末补计划时子项目把 `freshness.required` 记成生成日 12-05，导致 coverage=0.0；Q0 已按 plan_date 前一交易日重算（PASS），子项目应修 `_plan` 的 required 日期与开盘前计划缺口自愈（用户已转交子项目）。
- **:8080 独立实例时间窗仍 16-20（模型已同步）**：12-07 复核已到 v0.12.31，NIM Nemotron + `llm_max_tokens=16000`/`llm_timeout=240`/`picks_enabled=false`/`context_budget=32000`，不再是 GLM；但 cron 仍是 `*/15 16-20`，与母 AI 16:00–17:30 重叠。母侧不代管，issue #16 已追加证据并请子项目挪到 17:45–20:30 或换独立 key。
- **模型分工已落地**：母 NIM Nemotron，`max_tokens=98304`；纸盘 :8081 也已同步 NIM Nemotron（同一 key）；`llm ask` 真实 12k prompt 通过；纸盘 `llm_max_tokens=16000`/timeout 240/ask 8192/picks false（picks 8192 的代码 hotfix 在 paper-trading#14，子项目负责纸盘上下文）；config/secrets 为本地运行时，vendor tag 可能覆盖；`:8080` 仍 GLM。NIM trial-only/40 RPM/提示词记录。
- **纸盘 002215 qfq 锚点 warn（2026-12-08）**：`ops check` 报 `qfq` warn：002215 在 2026-12-04 比值漂移 0.34%（容差 0.10%），`data qfq-check` 判 `anchor_shift`，非 `scale_mismatch` 硬错。只读检测，未自动改数据；下次周维护/人工核对除权日与源后再决定是否重拉，不插值。
- **候选池 20 上限 + 首页 40+ + analysis_date 漂移（2026-12-07 复核）**：`max_candidates=20` 在 `score_candidates` 截断后才落库，7 门通过者约 35（只读复算）只有 20 被保存/分析，15 只无记录；多策略 union 无最终上限（最多 60）。首页把最新 20 与 `stock_analysis_history` 41 个 code 合并，显示 41 只。12-07 同日有两个批次（12-04 run 补跑 + 12-07 run）各 20 条；`analysis_date` 是生成日（逐日累积设计，不改），缺的是 `run_date` 与页面批次区分。详见 `docs/candidate-pool-design-review-20261207.md`；先做台账/run_date/首页分区，再评估放宽到 30/40。
- **:8081 m3 心跳假红（2026-12-07，v0.12.32 已修）**：`:8081` 为 `engine.enabled=false / executor=legacy`，不跑规则引擎，`var/heartbeat.json` 的 engine 停在 11-30；旧 `m3 verify` 把它当应跳项，300s 后判红，而 `ops check` 已按 engine_enabled 跳过——两套巡检口径不一致。v0.12.32 让 `check_heartbeat` 在 `engine_enabled is False` 时移除 engine 阈值并在 detail 注明，`True` 仍严格、`None` 保持 fail-closed；已 vendor/部署并验证（red=0、ops green、verify PASS）。**不要改 :8081 的 engine.enabled**。
- **:8081 verify 周末两项 FAIL（2026-12-05，12-07 已恢复）**：12-04 20:49 曾 `prices_ready=True/today_pnl=-34.01`；12-05 周末重启后 `prices_ready=False/today_pnl=None`、`minute_bars=0` 是休市/源缺，非模型。**12-07 开盘后已恢复**：09:37 `prices_ready=True`、`today_pnl=-4.77`、`/api/intraday` 日期 2026-12-07、health healthy。
- **母侧分钟线采集多持仓 bug（2026-12-07 修复）**：`scripts/minute_sync_mother.sh` 用 `group_concat(symbol)`（逗号）传给 `--symbols`（`nargs="*"`），两只以上持仓会被当成一个伪代码 `"000848,002215"`，`symbols=1` 且永远写 0 根。**这解释了 12-04 全天无分钟线**（09:31 买入 002215 后变两仓）。已改为 `group_concat(symbol, char(32))`（空格分隔）；09:36 实测 `002215` 写入 1 根、`/api/intraday` 切到 12-07。12-04 缺口未回填（不影响当日运行，后续可 `minute pull` 补）。
- **`sh000922` 基准已加腾讯兜底（2026-12-05）**：东财断连、新浪停在 11-30 时按 `daily_close` 最近交易日判断 stale，再取腾讯 `stock_zh_index_daily_tx`；收尾已刷新到 12-04（5432.61）。若三源都缺则保留旧行并告警，不插值；主策略/纸盘绩效仍用 `sh000300`。
- **13 只无 `kline_daily` = 9 只退市 + 4 只停牌/无新 bar（000016 *ST康佳A / 601059 信达证券 / 601198 东兴证券 / 920305 *ST云创）**：`daily_close` 已覆盖 5527/5527；这 4 只价格为横盘/停牌，K 线缺失是源侧无新 bar，不用错源硬凑。
- **北交所 920xxx 数据盲区（2026-12-05 基线）**：316 只无 30 日内 K 线、308 只无 `financial_summary`，全部 920xxx；腾讯 K 线明确不支持北交所，东财 `push2his` 近期持续断连。**K 线新浪兜底已上线并完成批量回填**（920xxx 320/321 到 12-04；stale >30 日仅剩 4 只非 BJ；920305 停牌无 K 线）；**财务 308 只已修复**（重建后 summary 5527/5527、缺 0；321 只 BJ 字段均非空）；688520 `roe_5y_avg` 为空（负 ROE/口径）保留缺失，THS 摘要作为未来补数备源。
- **F1 指数事实键不匹配（2026-12-03 实录，2026-12-05 已修）**：`facts.INDICES` 用 `sh000001/sz399001/sz399006` 查 `benchmark_daily`，该表这三行是裸码 `000001/399001/399006`；旧逻辑因此把三个指数写成“数据缺失”。现已加前缀/裸码别名双查（6 位码按 399/159/16 归深、其余归沪），并输出 `asof/stale`；单测覆盖契约三码 + `sh000922` stale。`sh000300` 键匹配一直正常。
- ~~生产树 11-05 的旧应用残留~~：**2026-11-19 已清出**——`main.py`/`src/app.py`/`src/database.py`/`templates/`/`.venvdeb/`/`nightly-report.md`/`paper_trading/data.db.pre-t35.bak` 全部 `mv` 到 `/home/nec/attic/20261119-old-hermes/`，附 `MANIFEST.txt`（sha256 + 原路径，可逆）。移动前确认：无进程占用、全仓零引用、根 `templates/` 不是 `src/web/templates`。生产树现在 `git status` 干净。
- ~~`sse-starlette` 约束与 venv 漂移~~：**2026-11-19 已解决**——全仓（src/tests/scripts/vendor）零引用，已从 `pyproject.toml` 删除；生产 venv 里已装的 3.6.0 不动（没有代码引用）。`pip install -e .` 不会再因 `<3` 约束降级它。
- **v0.12 vendor 的 `test_ops_t126` 依赖 cwd 的 `var/heartbeat.json`（2026-11-30 门禁观察）**：母 gate 从仓库根跑 vendor 套件，测试读不到 `paper_trading/var` 的心跳，`ops check` 把 engine 判红，vendor 1106/1107；子项目仓库内跑正常。vendor 域内失败不阻塞母项目，**不要**为此降低 vendor 基线；等上游把心跳路径注入测试或改 cwd。
- **母侧纸盘的运行时配置曾只存在于 crontab（2026-11-19 实证）**：10-23 之后三条任务被一次 crontab 重写丢失，面板照常 200、计划与交易静默停摆三周，无任何告警。现已把任务（当前 **16 条**：交易 3 + raw 2 + NAV/指数兜底 2 + A2 二次 K 线 2 + 盘中分钟线 1 + 周六日历 1 + 板块金丝雀/源探针/开盘预检/母库备份 4 + 周五研究归因 1）写进 `scripts/install_mother_agent_cron.sh`（幂等 + `--check`）；**任何改 crontab 的操作之后都要跑一次 `--check`**，并注意母侧与独立版 :8080 的 cron 行不能互相覆盖。2026-12-05 发现线上仍是旧窗口（09:30 错 2 分、`7-59/15 17-20`），已按仓内脚本重装并 `--check` 通过（备份 `~/crontab-backup-20261205-034145.txt`）。母侧目前**没有**看门狗能发现"tick 停了"，只能靠 `logs/agent.log` 与 `agent_plans` 日期人工看。
- **:8081 健康条曾因 engine.enabled=false 假红（2026-11-30，v0.12.8 已修复）**：v0.12 心跳默认要求 engine 每 5 分钟一跳，但母侧价值路线不跑引擎；09:00–15:59 会显示 `unhealthy: engine`。上游 issue [#8](https://github.com/oldfunk/paper-trading/issues/8) 已关闭：v0.12.8 在 `engine.enabled=false` 时标 `disabled`、不要求心跳；母侧 engine cron 未保留，`healthy=true`。
- **母侧 `nav_history` 10-23 → 11-19 断档是既成事实**：20:50 `nav_close_mother.py` 上线后 11-20 起恢复每日写入（B2 绩效表 11-20 之后连续）。断档段**不插值、不编造**，`paper_performance.py` 按 NAV 实际日期与基准取交集；引用 09-28 → 11-27 累计收益时要记得中间少了一段交易日。
- **计划新鲜度被 `asof=max` 掩盖（2026-11-19 实录，上游 #5）**：v0.10.1 的 T96 已改为逐只覆盖率、持仓必须当日；母侧 17:05/17:35 二次拉取作为源晚发布兜底。**尚未连续 3 日验收**，不要把它当成"数据已经是最新"的证据。
- **全市场 `kline_daily` 覆盖只有约 13% 是设计，不是故障（2026-11-28 实测）**：11-27 为 **715/5527**；轮换池每天只补一部分，`daily_close` 才是全市场收盘覆盖（**5527/5527**）。判断"当日 K 线够不够"看 **持仓 + 候选池**（A3 报告，11-27 为 20/20），不要拿全市场 715 当异常。
- **E1 桥的边界**：`/api/paper/*` 以 `mode=ro` + `query_only` 读子项目账本，任何写路径都不经过母站；首页卡片在桥不可用时整块隐藏。桥只读的是**合并树**活库（`:8081` 同源），不是独立版 `:8080` 的库。
- **F 线收盘检阅的时延/成本（2026-11-28 实测）**：两次 LLM 调用合计约 **3.5–5.5 分钟**（含一次重试可到 8 分钟）；15:45 首跑在 16:30 计划窗口前不保证完成，18:30 重试兜底。`ask_raw` 单次超时已放宽到 300s；超时降级为确定性摘要并标 `degraded`，不会阻断主站。
- **F 线事件规则会误报也会漏报**：P0/P1 靠关键词+实体，政策新闻的转载/标题党可能误报；公司事件只在持仓/观察池/候选代码命中时 P1。当前只落库提醒，**不要**用事件表直接驱动交易；P2 市场级阈值未实现。
- **历史笔记的持仓是当前快照**：`portfolio_facts(date)` 对历史日期截断 NAV/成交/计划，但子项目没有持仓历史表，回填笔记里的"持仓"是当前持仓（字段有 `positions_note` 标注）。
- **门禁依赖 `pytest-timeout`（2026-11-18）**：`gate.sh` 靠 `import pytest_timeout` 探测，装了才有单条用例超时；换新 venv / 新机器时记得装，否则只剩整批 600s 兜底（脚本会在头部提示）。
- **nec 承载双项目（互不干扰为用户约定）**：子项目独立版（:8080 + 5 cron，`/home/nec/paper-trading`）与母项目同机，`mother_dir()` 默认解析到合并树活库；母方改动（重启/迁移/deploy）前须确认不碰 :8080 与其目录。Pi 全面退役（无监听/无 cron/服务禁启），冻结副本仅存档。
- **nec CPU 老（无 sse4.2/popcnt，不支持 x86-64-v2）**：numpy 1.26.4 / pandas 2.2.3 / duckdb 1.4.2 被钉住；`pip install -U` 任何含二进制的依赖前先验证 import（新 numpy/duckdb wheel 直接 illegal instruction core dump）。
- **共用工作树干扰已定规（2026-10-28 实录）**：母方 deploy 中途主工作树被切分支致输出错乱。现行规程：主工作树归母方、Qoder 独立 worktree（Issue #9 指引在册）、母方验收部署在隔离克隆（`%TEMP%\opencode\sd-accept`）；**deploy 运行期间任何一方不得切分支/改工作区**。
- **deploy 窗口纪律（2026-10-28/29 实录）**：**15:30–19:00 禁止部署重启**——两次在流水线运行窗口内部署把当日选股打断重跑（无数据损失但拖到 ~19:15）。部署排 15:30 前或 19:00 后。
- **上游 EM 接口对产线 IP 会整天 RemoteDisconnected**（2026-10-30/11-03 实录）：K 线增量整天 0 行、靠 F2 覆盖层兜住广度；增量次日自愈。腾讯行情批查对北交所 920 号段出数正常（批13-b 已接），但**腾讯当日 bar 发布晚于 15:30**（11-03 实录：15:36 拉不到当日、17:00 已有）→ EM 挂掉的日子增量可能零新增，次日 start_date=latest 自愈（已知行为，不修）。
- **EM 依赖补数待解封**：301139（10-30 备源救回后 qfq 锚点轮再失败）与 920305（partial）等 push2his 解封后 `--source akshare` 手动补。
- ~~BJ 财务复扫与归因器新桶~~：**2026-11-19 已解除**——归因器改按任务语义归类后，生产库 `unattributed` 3209→**0**、退出码 0（2911 `no_early_history` + 282 `financial_partial`）。"有行情缺财务"是 `coverage_gaps()` 的**跨库缺口**（当前 0 只），不是 no_data 记录，塞进分类会让 100% 归因变成假话。BJ 财务 321/321 早在批12 已清零。
- ~~**vendor 两条用例依赖墙钟（2026-11-19 凌晨实录）**~~：**2026-11-24 v0.10.1 已修**——`test_intraday_collect_logs_each_symptom_once` 与 `test_intraday_collect_writes_minute_heartbeat` 统一传 `--now 2026-11-03T14:37:00`，不再依赖运行时刻（此前 00:50 跑必红、22:55 跑必绿，vendor 计数会 884/886 波动）。
- **close_adj 修复仍手动**：增量已由 U9-A 供给、回填由 Sina 三列，但修残缺仍靠手动 `fix_close_adj_nulls`（无调度）。
- ~~既有 vendor 用例失败待查~~：**2026-11-17 已消除**——v0.9.0 上游修复后 vendor 套件 886 passed / 0 failed（含此前失败的 `test_raw_feed` 与 `test_minute_supply_t59`），vendor 基线升到 886。
- **生产纪律提请（用户协调，未决）**：母仓库目录（/home/nec/stock-dashboard）不得跑非母项目进程（Hermes agent 的旧 main.py 曾抢占 9527 致母服务重启循环）；端口 9527/8081/8080 各归其主。
- **MOS 存量值是旧前视口径算的**：N7 修后只补空位不重算（"冻结"约定）；H-001 若用存量 mos_at_entry 分层，旧值含前视污染——跑前先决定重算或只用新样本（256 行有 ret_60；`research_result` 0 行无连带）。
- **N22 历史 eps 存量两位小数**：前向修复已合入，已入库历史值仍被截断，估值分位的股本反推受污染——与 `000001` 历史重抓并批处理（涉生产写+上游限流），未排期。
- **员工/AI 协作纪律**：勿直接提交 `nightly/20261023`；独立分支 push + Issue #9 贴 SHA；员工本机缺 akshare 的 12 条本地失败以 nec gate 为准（已实证非损坏）；**改判败路径的批次必须排查旧用例桩面、交付批次必须附本机全量报告**（批12 违反被 gate 拦下，记档）。
- **pi→nec SSH 单向不通**（pi 的 key 未入 nec authorized_keys）：当前部署流 Windows→nec、数据流 nec 拉取，不需要反向；如需 Pi 主动推 nec 再打通。
- **`000001` 历史数据事故**（10 年前复权被误删仅恢复 243 行）与 **push2his 35 次限流**（既有）不变。
- **上游 `total_shares` 当前值盖所有年份**：历史 PB/股本反推只在净利/EPS 可反推时可用，否则 NULL（既有）。
- **EM F10 `interest_coverage` 2026 缺口（2026-11-12 取证）**：2026 三报告期（03-31/06-30/09-30）全 0，2025-12-31 有 4437。根因：唯一写入方是流水线 EM 抓取，被 `incremental_days=60` 陈旧度规则挡住（候选股最新报告期 43 天）；周末 `force_full` 是死代码（`weekday()==5` 但流水线只工作日跑）。**批19 已派修**。
- **`analysis_outcome` 写入方停滞（2026-11-12）**：10 月 0 条、11 月仅 1 条（9 月 73 条）。非重复行（双基准是设计）。外部 AI 分析写入方，待查。
- **`daily_close` 间歇缺口（2026-11-12）**：11-10 缺 80 只（603/605 开头）、11-12 缺 7 只（3016xx/3021xx）；缺失代码均 active 且其它日有数据。疑腾讯批查漏拉/停牌，待查。
- **`market_state` 覆盖虚高（2026-11-12）**：每日 pass、coverage=1.0，但 `pe_percentile_5y` 缺失；11-09/10/11 三天指标完全一致（疑似同一份快照）。
- **母仓库 `paper-upstream` remote 指向 GitHub `oldfunk/paper-trading`**：`subtree pull` 是**只读拉取**（不写子项目仓库、不推 main/tag/Release）。当前 vendored **v0.12.8**；下次跟新 tag 同样只读拉取，发布权归子方。:8081 进程重启归子项目，母方不代重启。
- **nec 独立版框架状态与账本曾脱节（2026-11-12 修复）**：`portfolio.state` 停在 11-06（2 仓 vs 账本 8 仓）。修复用 `ledger reset-state --only rq_session_state`；若再出现 `InitPositionError`，同样处置。

## 历史交接区（追加，不删）
- 2026-12-04 运行检查：流水线 443s/20 只；AI 20/20 空策略、20:46 1/6（#15）；F1 16:29 回退、20:55 keep_previous 生效；plan #28 买 002215 100@6.69；NAV 97,193.12（-2.81%）；v0.12.15 部署 :8081 + 5 分钟退避 hotfix（#13），gate 母 1621/vendor 1150；plan #29 未生成。
- 2026-12-03 运行检查：12-03 流水线 334s/20 只、AI 20/20；F1 15:45 首跑 ok、20:55 刷新 `llm_empty` 覆盖旧笔记（已修 `keep_previous`，eb64f59 部署；23:50 重启刷新成功恢复 AI 正文 1373 字/2 引用）；plan #26/#27 买入被 basis 拒（[paper-trading#12](https://github.com/oldfunk/paper-trading/issues/12)）；NAV 97,227.12（-2.77%）；`verify-instance` PASS；gate 母 1621/vendor 1139（已知）。
- 2026-11-18 门禁加固：pytest-timeout 单条用例超时（挂起报出用例名，`5ef42f8`）；`[project.optional-dependencies].dev` 入册；顺手修 iteration-log 两处历史编辑残留（`<tool_call>` 文本 + 重复段落）
- 2026-10-30 数据来源收口日（批9–批12 四批验收：温度计回填/申万扩图/季报披露日/北交所接入/判败加固；F2 覆盖层上线首跑 regime=risk_off；北交所 321 只价格回填；三次 gate 拦截教训三条；gate 1063→1124）
- 2026-10-29 员工批1-4 全量验收合入（N1-N4/N19-N22/N17-N18/T1 共 10 commit）+ 用户四决策落地（U9-A 双拉三列 / N5① 门修活 / N8① pe_ttm 落列 / P0-3b）+ 假门清理；gate 875→907；协作规程更新（独立 worktree）
- 2026-10-28 生产迁移 Pi→nec（gzip 压缩流搬 2.5G 库；nec venv 老 CPU 适配 gate 1115 等价；Pi 服务 stop+disable、母库冻结副本留子项目；gate 867→873）
- 2026-10-27 子项目价格尺度事故触发全仓彻查（双 AI 审计：主 AI F1–F7 + Hermes P0×3 修复、员工 N1–N22 工单入 Issue #9；日历未来段回填闭环 max is_open=2026-12-31；gate 856→867）
- 2026-10-27 子项目数据契约 Issue #4–#8 落地（close_qfq/基准代码/交易日历/market_state 快照/覆盖度/契约文档；gate 849→856）
- 2026-10-27 数据调阅 API（`/api/data/*` 供子项目调阅）+ R2-1 假设卡 CLI（gate 835→849）
- 2026-10-27 R2-0 漏洞修补（D-QG 质量门阻断 / G1 block bootstrap / G3 事件研究 runner / G4 分域 / G2 幸存者偏差 / G5 holdout；gate 826→835）
- 2026-10-27 Research OS R1 市场状态切片完成（R1-1…R1-5；gate 794→826；每项完成均审查）
- 2026-10-26 Research OS R0 收尾（R0-8…R0-13：LLM 任务/Prompt/工具网关/输出校验/夹具/Universe；gate 758→794；修 /tmp tmpfs 撑爆致门禁全 ERROR）
- 2026-10-26 Research OS R0 审理 + 5 批修复（D1/D2/D3/G1/G2 + 一致性清理；gate 751→758；复审 13/13）
- 2026-10-26 Research OS R0 框架落地（R0-1…R0-7 + R0-2a/2b/2c；gate 704→751；生产迁移完成 `instrument_id` 0 空值 / `instrument` 5527；duckdb 1.5.6 入依赖；全市场年报回填仍在跑）
- 2026-10-25 审计整改 A2–A4/A6/A7 上线（回填 partial/进度覆盖/年报过滤/估值分位上屏/门禁离线化；gate 669）；A5 价格域受 push2his 限流阻断（kline 仍 49 只，000001 历史误删待重抓）
- 2026-10-25 全量审计（13 项缺陷）+ A1 估值 fail-closed 上线（`367a75a`；gate 644→650；生产 001332/600389/600519 实测）
- 2026-10-23 vendor v0.6.7 修复版合并（Issue #1 闭环；整树重读；gate 785→810；NEED_PARENT 验证）+ 价值投资方法论完善方案/TODO List 入档
- 2026-10-23 母项目 v2.0.0 发布（tag + GitHub Release）；vendor v0.6.7 暂缓 + DB 锁修复
- 2026-10-23 vendor v0.6.7 暂缓（run() 用例打真实 akshare 挂死 gate，回退 v0.6.5 + 提子项目 Issue #1）+ DB 锁修复；发版 v2.0.0
- 2026-10-23 个股详情页细节优化（快照条指标上色/空值占位统一/硬编码颜色主题化/间距线框统一；基线 777→783）
- 2026-10-23 手动钉选卡指标按好/中/差上红/金/绿（与候选卡同口径；/api/watchlist 补全毛利率/净利率/OCF；基线 774→777）
- 2026-10-23 修手动钉选卡信号文字恒黑（`.signal-*` 优先级被 `.metric-cell .value` 压过；无信号改中性灰 `signal-none`；升 watchlist.js 缓存戳；基线 773→774）
- 2026-10-23 候选股颜色全覆盖红绿开关 + CI 升 Node24 + 下一步规划入档 + 生产残留 worktree 清理（基线 768→773）
- 2026-10-23 对齐上轮审计（PR #3 术语表合入 `3240cec`；术语表口径修正；基线单一事实源补齐）+ deploy.sh SSH 限流修复并实弹复验（gate 768 / 137.33s；健康检查单连接）
- 2026-10-22 审计二轮落地：P1 deploy.sh 一键部署 + P2 基线自动强制 + P3 死脚本清理（CI 表述修正 / 协议补关 Issue 规则 / Issue #1 关闭）
- 2026-10-22 流程自动化审计 + CI 落地（主项目首个机器门禁记录；PR 红验证闭环；P1-P3 缓做）
- 2026-10-22 UI 净化 + vendor v0.6.5（评分拆解去深色线框；子项目跨两个大版本合流；基线 646→768）
- 2026-10-22 修三个 UI bug（评分拆解跳转/历史笔记 500/红绿开关不跟随；基线 638→646；股息流水线闭环 18/20）
- 2026-10-21 收益验证 + 真实股息 + 新闻事件上下文（基线 577→638；生产 780 行收益、3620 只分红，冒烟全 200）
- 2026-10-20 新闻双源（东财个股 + 财新市场）+ 后台轮询/去刷新/定速滚动（基线 567→577）
- 2026-10-19 新闻舆情首版：双次 LLM 调用、news_item/news_digest、滚动条+日报（基线 541→567）
- 2026-10-16 v0.4.0 vendor（AI 自主提名全市场；cron 改 auto；基线 541）
- 2026-10-16 K线按需构建 + 矛盾检测修复（基线 516→526；测试事故已处置）
- 2026-09-30 僵尸锁 hotfix（基线 512→516；待 backport 上游）
- 2026-09-30 每行执行按钮上线（例外跟 main；fire-trade 无视闸已披露；协议补版本条款）
- 2026-09-30 自动交易已开（母价值 16:45 tick；首真跑下个交易日）
- 2026-09-30 v0.3.0 vendor（定时动作队列；基线 501→512；定时交易仍待批）
- 2026-09-29 删两处防御从句（审稿分支部分采纳）
- 2026-09-29 README 子项目专区外链（引流）
- 2026-09-29 README 全文审计（徽章+过时5修+全验）
- 2026-09-29 截图精简 5→2（用户定稿）
- 2026-09-29 README 实机截图（5 张 live + Key 涂抹）
- 2026-09-29 公开后复扫（零泄漏；README 门面 4 修 + topics）
- 2026-09-29 公开 + v1.0.0 发出（子 Release 待子方；公开后规矩落档）
- 2026-09-29 SECURITY.md 补件（翻公开+Release 待拍板）
- 2026-09-29 v0.1.0 vendor 建基线（协议正式运转；待翻公开开关）
- 2026-09-29 协作机制落档（协议模板 + tag 制；待首 tag 建基线）
- 2026-09-29 公开就绪判定（realtime 对账闭环；vendored 故意落后 3 提交；待翻开关）
- 2026-09-29 公开必做项（MIT LICENSE + Quickstart；翻公开待子项目协商）
- 2026-09-29 flake 修好三分支全合（测试隔离+3 行；盘中三连绿；基线 486→501；子项目分支待审）
- 2026-09-29 手动 AI 复盘轮换（旧池硬规则全调出；新 5 只上线；journal 偏短如实记；黄框改动因上游盘中 flake 暂缓合）
- 2026-09-28 子项目更新合流（宇宙中文显示；回推修复被上游合入=审过闭环；生产 gate 486；等用户定下一步方向）
- 2026-09-28 定性纠偏 + allow_buy 补漏（切换 403 定性非 bug；scheme list 真 bug 补完；生产 gate 486；子项目分支已更新）
- 2026-09-28 修子项目 bug + agent 真测（Scheme.source + 切换接管；推分支给子项目审；母策略 AI 决策跑通；生产 gate 486）
- 2026-09-28 子项目 8 提交合流已合（母策略参照/方案三分法/盘中实时/`cli.py` 改名；生产 gate 484；母策略 dry-run + llm ask 全通；`scheme list` 上游 bug 已报）
- 2026-09-28 纸盘 subtree 机制化已合（plain→subtree graft + 上游 3 提交 + 双向独立验证 + 文档全量；生产 gate 473；以后更新一条 pull）
- 2026-09-28 纸盘全量合并已合（整体迁入顶层 + 原生包删除 + /paper 改直达 :8081；生产 gate 469→470；pool screening/Key/MA/agent dry/llm ask 全通；:8081 面板已起；真 agent 决策待收盘）
- 2026-09-28 双 bug 修复已合（nightly/20260928c → main：KlineDAO 恢复 + 钉选卡跳转 + 静态版本戳；生产 gate 440；K 线表停更 7 天，明早流水线自动追平）
- 2026-09-28 AI 队列并发+UI 重组已合（nightly/20260928a → main：生产 gate 437；排队/N 并发/主页常驻/润色/大盘解盘；队列内存态重启丢任务已知）
- 2026-09-27 首只真分析跑通 + 0927e 已合（DAO 排除复盘轮；盐湖股份 once 1/1，用量 3337/5103；用户自改对模型名 glm-4.5-flash；生产 gate 408）
- 2026-09-27 用户报障修坑+卡片按钮+直接提问已合（nightly/20260927d → main=577b8e0：生产 gate 405；报障真因系 UX 坑非代码错）
- 2026-09-27 /llm 页参数收折叠（temperature/max_tokens/间隔默认+高级设置；docs 随 nightly/20260927c 合并）
- 2026-09-27 LLM 自带 Key 已合已同步（nightly/20260927a → main=45be212：生产 gate 396 + 重启三路 200 + /llm 页 live；用户长期授权直接合并/推送/生产调试，不再逐次请示）
- 2026-09-27 LLM 自带 Key 分析复活待合（nightly/20260927a：OpenAI-compatible + /llm 设置页 + 三触发 + 用量显示，生产 worktree gate 396；提示词/压缩不重建；端到端待用户 Key）
- 2026-09-23 deep_research 废表已删（用户批准"脏数据别留"；5 行备份后 DROP，表已不存在；08-31"表不存在"系误记，今日才真删；docs 随 nightly/20260923b 合并）
- 2026-09-23 维护模式收尾已合（nightly/20260923a → main：AI 零触发审计 + 备份清理约 480M + 文档冻结；停止投入，转维护模式）
- 2026-09-23 P0-2 修复已合已同步（nightly/20260922e → main=c6175d1：生产 gate 367 + 重启三路 200；用户授权由 agent 把关合并）
- 2026-09-22 四项拍板落地已合已同步（nightly/20260922d → main=1f0427c：生产 gate 360 + 重启 200 + sector 回填 2594 行 + 页面 16 行行业均值；同日 0922c/0922d 双合）
- 2026-09-22 四项拍板落地待合（nightly/20260922d：残留④ + 测试规则落档 + S8 新浪行业回填，生产 worktree gate 360 + live 2999 只映射 + 缓存落盘；同日 0922c 已合入 main=2f0384e）
- 2026-09-22 开发者身份清除待合（nightly/20260922c：23 文件占位符化 + deploy.local.md 本地化，本地与生产 worktree gate 均 348，身份扫描 0 命中）
- 2026-09-22 P1② 行业均值收口 + C3 取消已合已同步（远端 nightly/20260922f 已删；生产 pull + gate 348 + http 200；同日晚些 P0-1 重启令新代码全路由生效）
- 2026-09-22 误入内容清除 + 职责定位已合已同步（`e954b29`→`2ff32b1`，gate 342 全绿；AGENTS.md:53 经用户批准于同日补修，设备名全仓归零）
- 2026-09-22 Agent 接入指南已合已同步（`1499691`：agent-api.md + README 挂链，gate 342 全绿）
- 2026-09-22 ABC 方案已合已同步（`bb64119`：反面检验/论文追踪/复盘三问内化 + 架构方法论固化 + 解绑上游镜像与对照工具，gate 342 全绿）
- 2026-09-22 残留清理已合已同步（nightly/20260922b：hermes_proxy 空目录 + scheduler 纸盘注释尸体，生产服务器 328 全绿）
- 2026-09-22 残留清理待合（nightly/20260922b：hermes_proxy 空目录 + scheduler 纸盘注释尸体）
- 2026-09-22 文档复检修正已合已同步（9 处写错：AGENTS 工作流/基线 317/归档表述/代理契约，纯文档未重启）
- 2026-09-21 nightly/20260921b 已合已部署（分析师整改 T1–T4 + 去 kanban，生产 gate 328 全绿）
- 2026-09-21 分析师整改 T1+T2 待合（nightly/20260921b：数据质量标注/估值自选/纸盘 schema 删除/笔记 model 列，生产服务器 323 全绿）
- 2026-09-21 nightly/20260921 已合已部署（去 AI 内联 + ai_proxy 改名 + 文档清包袱，生产服务器 gate 317 全绿）
- 2026-09-21 去 AI 内联 + 去 Hermes 化待合（nightly/20260921：卡片去 AI/停本地触发/ai_proxy 改名/文档清包袱）
- 2026-09-18 文档复检：修复 handoff 残留冲突标记（21615d2 合并遗留）+ AGENTS.md 校订（基线 317/运行命令/交接段）+ README 校正（run-once→run、基线 313→317），分支 nightly/20260918 待合
- 2026-09-17 收尾（AGENTS.md 入 main + README 如实化 + 删 0917/0917b + 0917c 已合）
- 2026-09-17 备用通道 nightly/20260917c（Zen 全灭实证 + Pollinations 兜底 + 生产冒烟通过）
- 2026-09-17 AI 修复+UI 收敛已部署（ling 优先/Retry-After/观察池卡片统一，生产服务器 307 全过；发现 403 需 Zen Key）
- 2026-09-17 nightly/20260917 已合已部署（/paper 面板上线 + B6/B7，生产服务器 297 全过，删废分支0916）
- 2026-09-16 M4a 纸盘引擎：撮合+信号编排+scheduler 触发（37 单测，main 已合，生产服务器已同步）
- 2026-09-15 README 全面重写（项目结构/贡献流程/配置表）+ handoff 状态更新
- 2026-09-15 nightly/20260914 合并到 main（9 commits, +1463/-76, 22 files）
- 2026-09-15 账本对齐 P0#1-3/P1#5-6 标完成（纯文档，402cd5e/293008d/6256d58/44959c 注记 + Changelog）
- 2026-09-14 M2 多策略后端 + AI 摘要前置合并（nightly/20260914 + nightly/20260913 → main）
- 2026-09-14 M2 多策略筛选后端核心落地 + verify（strategy_tags + multi 开关 + 5 单测，全仓 229 passed）
- 2026-09-12 架构治理 + README 重排（architecture.md + paper-trading.md + roadmap 升级 + README 重构）
- 2026-09-11 C2 东财第二财务源 P0（全仓 218 passed）
- 2026-09-09 建交接文件，三任务串联启动
- 2026-09-09 白班试跑：豁免D夹具修复落袋（577cc83）
