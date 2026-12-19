# 文档地图（先读这一页）

> 创建：2026-11-19 · 目的：这个仓有 30+ 份文档，真相源、规程、历史报告混在一起。
> **判断一条信息是否可信，先看它属于哪一类**：真相源随代码维护；快照/报告只在当天成立。

## 0. 当前方向（2026-12-20 更新，先读这四行）

- 母项目 gate **1753** / vendor **1329**（含 12-19 preflight/Decimal + 迭代2 上下文预算/纸盘合规/H-004b + H-006 Phase 0 3 用例 + 研究证据总账/动作闭环/yjbb 最新期修复 10 用例 + H-006 Phase1 PIT 面板/Phase2 首轮 4 用例 + 细节优化 2 用例；vendor v0.12.53 子项目 L1 optimize 默认 rqalpha + L2 账本 rqalpha 账户快照投影（`POST_SETTLEMENT` 快照为现金/持仓/可卖/T+1 权威来源，含费成本元数据保留），承接 v0.12.52 verify 轻量底座判断、v0.12.51 Issue #21 + 全池 raw cron）；Q0/Q1 **已完成**，Q2 进行中（12/26 到期）；纸盘 NAV **97,264.97**、现金 93,981.97、持仓 2 只（仓位 3.4%）；生产 `:8081` 已 vendor 子项目 **v0.12.53**（executor=rqalpha + 本实例 rq tick cron + 全池 raw cron + pool-limit 20；verify PASS、m3 daily-check red=0/warn=2 周末、ops red=[]/warn=[]、health healthy）；周一 12-21 首日观察快照投影 rq tick 账本/NAV 核对；Q3 纸盘纪律 12/15 已开始；周报见 `docs/weekly-report-20261219.md`。
- 当前优先级：**P0 周一验证已部署的 preflight/Decimal 修复与 plan #39；P1 母侧只做 Q3 纸盘纪律的只读观察/周度审计与报告（paper-trading#21 已由子项目 v0.12.51 修复，母侧不代调 :8081）；P2 H-006 A 股小盘/非龙头/错杀研究（Phase 0 漏斗精确复现；Phase1 完成 PIT 快照 `h006-pit-20261219` 39,781 行/10 cohort + 3A+1C 文献与预注册；Phase2 首轮 H-006a/b/c 250d +2.88%/+1.98%/+2.74%，CI 全跨0、两半翻转，三项 **inconclusive**，不改 S-BASE-v1；证据总账 `/research` 第6节 + `scripts/research_ledger.py`；open 动作 `ACT-H006-P2` 补退市/PIT行业/ST/小盘基准复跑、`ACT-H004-PIT`）与 H-003/H-004（H-004b 初步：80-90 档控制后仍 -7.6pp/-19.7pp；下一步 PIT 总回报/全市场/样本外，120/250 等 2027）**；上下文/仓库 #18 已收口；R6 blocked。
- 交易频率不另设规则：母策略出信号、AI 遵循；新闻不进交易，政策/重大事件只进复核清单。**真实账户接管是终局，但不在本轮开工。**
- 子项目：**只跟 tag**；`:8081` 的策略/代码/测试/发版归子项目，按母项目策略与分析报告做价值投资适配；母侧只维护 vendor tag、只读桥契约、verify/health 接口，不代调策略。

## 1. 真相源（与代码同步维护，冲突时以这里为准）

| 文件 | 回答什么问题 |
|---|---|
| `architecture.md` | 系统长什么样：流水线步骤、模块边界、48 张表、数据源注册表、子项目契约与运行契约（§9.7） |
| `iteration-log.md` | 月账本索引：链接最新/历史月账本与阅读预算；开工读索引 + 最新月账本 |
| `iteration-log/2026-12.md` | 2026-12 月度变更记录（当前月，追加当日条目；历史月份同目录） |
| `handoff.md` | 下一班速览：最后状态 / 下一步 / 已知隐患（每班重写三段，≤100 行） |
| `handoff-archive-2026.md` | 历史交接/旧基线/旧隐患原文归档（只追加，不再整本加载） |
| `roadmap.md` | 往哪走：M1–M6、价值方法论 Phase、P1/P2 的完成与冻结状态 |
| `value-project-roadmap.md` | **模拟盘阶段收尾路线（Q0–Q5）**：完成定义、数据/研究/纸盘/产品任务、需要用户拍板的四项；不包含真实账户接管 |

## 2. 规程与契约（改动前后都要遵守）

| 文件 | 回答什么问题 |
|---|---|
| `subproject-protocol.md` | 与 paper-trading 的单向 tag 流、bug 分诊、vendor 门禁、hotfix 例外 |
| `development-workflow.md` | 开发期怎么验证：生产 worktree gate / 合成环境 / 发布才走 deploy |
| `strategy-research-protocol.md` | 投资策略迭代前置调研：证据分级、研究备忘录模板、A 股适配、评审规则 |
| `repo-hygiene.md` | 提交卫生：什么进远端、什么留本地；已提交内容审计与整理原则 |
| `agent-api.md` | 外部程序怎么调这个系统（只读数据 API + 触发） |
| `value-investing-methodology.md` | 价值投资方法论的完整方案（P0-1…P0-10 的目标/数据源/验收） |
| `tasklist.md` | 上述方案的进度勾选（含 Research OS 的 R0–R6 状态） |
| `scheduled-tasks.md` | 母亲自运维的参考设计（巡检/周复盘/月分析）；**参考而非已安装** |

## 2.5 进行中的工序

| 文件 | 回答什么问题 |
|---|---|
| `remediation-20261121.md` | **修复工序**：A 账本/数据正确性 → B 纸盘可度量运行 → C 盘中纪律 → D 研究闭环与接管门槛；含验收、回滚、节奏与"明确不做" |

## 3. 设计文档（方案本身，随实现演进）

| 文件 | 回答什么问题 |
|---|---|
| `paper-bridge.md` | **子项目↔母项目只读桥**：为什么同机 SQLite 直连、契约 v1（账户/持仓/计划/成交/NAV/分钟线）、实例路径与失败降级、E0–E4 落地 |
| `close-review-design.md` | **收盘检阅与投资笔记融合（v2）**：AI 自主发布（无人工闸）、新闻不进交易、纸盘只读转接口、周频交易、盘中仅 P0/P1 重大事件；F0–F2 与验收 |
| `research-os.md` | 研究 OS 的分层与判据链设计（预注册 → CI → Bonferroni → 敏感性） |
| `strategy-s-base-v1.md` | **S-BASE-v1 价值策略规格（草案）**：原则→规则、买入/卖出、仓位、AI 输出契约、验收 |
| `investment-research-library.md` | 投资研究资料库：价值/质量/应计/A 股因子/书籍/行业来源与证据分级 |
| `value-strategy-research-plan-20261212.md` | 价值策略规格、龙头偏好/H-003 研究、原则→规则→证据映射与加速路线（2026-12-12） |
| `h-006-a-share-potential.md` | H-006 A 股小盘/非龙头/错杀研究计划：A 股制度适配、预注册假设/kill criteria、PIT 数据要求、Phase 0–4 系统步骤与进度账本（2026-12-19） |
| `research-os-tasklist.md` | 研究 OS 任务清单；**未勾选 ≠ 未实现**，勾选前按验收命令复核 |
| `ai-model-glm47-flash.md` | 当前模型通道的参数与实测（thinking / json_mode / max_tokens） |
| `strategies-dry-run.md` | 策略 dry-run 的记录（历史，结论以 iteration-log 为准） |
| `paper-trading.md` | M4a 自研虚拟盘的历史选型（**已废**，现行是 M6 全量合并） |

## 4. 专题报告与取证（快照，结论只在报告当天成立）

| 文件 | 主题 |
|---|---|
| `no-data-inventory.md` | no_data 归因清单（10-30 快照 + 11-19 复核节） |
| `field-coverage.md` | 字段覆盖率（10-30 快照） |
| `automation-audit.md` | 自动化链路审计（10-26） |
| `candidate-pool-design-review-20261207.md` | 候选池/分析池 20 上限、漏斗台账、首页 40+ 并集与 `analysis_date` 漂移的设计复核（2026-12-07 快照） |
| `weekend-report-20261212.md` | 12-08→12-11 运行状况、AI 失败/超时、纸盘、Q0、备份与下一步开发方向（2026-12-12 周末） |
| `weekly-report-20261219.md` | 12-14→12-18 周度运行：AI 自选池 Decimal、纸盘 plan #36、preflight 假 FAIL、Q0、v0.12.49 与下一迭代方向（2026-12-19） |
| `h-003-preliminary-20261213.md` | H-003/H-004 初步：高分是否等于龙头/更好收益；2571 条候选、R6-lite 快照、评分负相关；行业/市值/日期中性后方向不稳定（H1 -0.31pp、H2 +1.17pp）；复权审计无普通日前视，剔除跳变后结论不变；分桶后 80-90 档 -5.5pp、>=90 不差，非单调（2026-12-13） |
| `h-004b-20261219.md` | H-004b 初步：80-90 档在 EP/BP/ROE/毛利/净利/负债/规模/行业/日期控制后仍约 -7.6pp（20 日）、-19.7pp（60 日），非估值质量代理；样本内初步线索（2026-12-19） |
| `h-006-phase0-20261219.md` | H-006 Phase 0 漏斗只读诊断：12-18 初筛 793→7 门 27（3.4%，27/27 复现）；输出前5行业 25.22%→51.85%；792/793 当前字段匹配 2026-03-31 而 financial_history 最新 2026-09-30（敏感性 27→125，仅诊断）；退市样本 0/PIT 缺口（2026-12-19） |
| `audit-review-paper-trading-v01245-20261213.md` | 子项目 v0.12.45→v0.12.47 审计复核：buy_zone/条件单/持有期五项 + 无空格 PE/PB 残余均已修复并 vendor；母侧独立 gate 1716/1291、verify PASS（2026-12-13） |
| `audit-20261026.md` / `audit-20261027-hermes.md` / `audit-20261103-hermes.md` / `audit-20261104-hermes.md` | 各轮代码/交付审计 |
| `u-review-20261103.md` | U 系列验收复核 |
| `em-deep-field-gap-20261112.md` | EM 深层字段缺口的取证 |
| `em-incremental-gate-20261105.md` | EM 增量省量闸 |
| `h001-riskoff-exposure-20261104.md` / `h2-fixes-20261105.md` / `r2-final-review-gaps-20261105.md` | 研究 OS 的假设复判与修复记录 |

**读法**：报告里的数字（覆盖率、行数、只数）是当天的；要今天的数就重跑对应脚本
（例如 `python scripts/audit_no_data.py`、`python scripts/report_field_coverage.py`），
不要引用报告表格当现状。

## 5. 维护规则

1. 新文档先想清楚它属于哪一类，并在本页登记；否则三个月后没人知道它是否还成立。
2. 快照类文档**只追加"复核"节**，不改历史结论；真相源类文档必须随代码同 commit 更新。
3. 同一信息只写一处：表结构写在 `architecture.md`，别再在报告里复制一份。
