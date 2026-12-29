# Stock Dashboard — 班次交接 (Handoff)

> 账本索引 `docs/iteration-log.md` + 最新月账本（`docs/iteration-log/2026-12.md`）是真相源；
> 本文件是下一班开工速览（≤100 行）。历史交接原文见 `docs/handoff-archive-2026.md`。
> 每班收尾重写本文件三段（最后状态/下一步/已知隐患），历史追加到 archive。

## 最后状态（2026-12-29 停工维护：Q0 指数误报修复；纸盘 T216 修复对账；此前 2026-12-20 H-006 细节优化+测试）

- **维护（2026-12-29）**：盘后核查两项目运行正常（近 5 交易日流水线全 completed；纸盘双实例 ops/m3 无红、NAV :8080 96,172.80 / :8081 97,202.95）。母侧修复 Q0 傍晚跑必假红的 F1 事实指数检查（`index_gaps` 分级：滞后未刷新 WARN、无数据才 FAIL）+4 测试，生产 gate 母 **1757** / vendor **1329**；子项目 T216 修复 `rq_intents` 建表 + `.gitignore` 密钥备份模式（其 CI 转绿、:8080 已 pull），母仓 vendor 仍 v0.12.53 待下次按 tag 合入；本轮母侧无 src 运行时改动、不重启，生产 main 同步于 19:00 窗口后补跑复核。

- **细节优化（2026-12-20）**：`h006_pit_panel` `bar_coverage_250d` 改 O(1) 等价计数；`research_action` reopen 清空 `completed_at`；H-006 证据状态按 verdict 映射；+2 测试（母 **1753**）；生产同步/重启/健康检查完成。

- **H-006 Phase1/P2（2026-12-19）**：新增 `scripts/h006_pit_panel.py`/`scripts/h006_pit_study.py` + 测试；生产不可变快照 **`data/snapshots/h006-pit-20261219.db`**（17.53MB，sha256 `655e2509b7a2f2f0...`，**39,781 行 / 10 个 6 月 cohort 2016-2025 / 2,375→5,351 只/年**；年报按 `notice_date<=asof` PIT、市值用 `kline_daily.shares` 当日历史股本、前瞻收益按交易日历 fail-closed；`market_cap 99.99% / ep 100% / bp 99.99% / roe 99.59% / ocf_ni 84.40% / ret_250d 92.57% / fwd_ret_250 98.96%`）。文献库 §4.1 已记录 3A（Liu/Stambaugh/Yuan 2019、De Bondt & Thaler 1985、Amihud 2002）+1C（2024 退市规则）公开摘要/规则要点；`docs/h-006-a-share-potential.md` 冻结预注册 v1 并写入首轮结果：**H-006a 小盘(剔微盘)−大盘 250d +2.88%（CI95 [-4.85%,+11.58%]，两半 -5.59%/+11.35%，size_rank 回归 +0.0302 跨0）**；**H-006b 深回撤−浅回撤 +1.98%（CI 跨0，两半翻转；质量完好子组深回撤 -3.88%）**；**H-006c 小盘内质量价值多空 +2.74%（CI 跨0，两半翻转）**；15/30bp 成本与 entry limit-like 1.3%-3.3% 已计，**三项全部 inconclusive、adopt_allowed=false、不进入 Phase3、不改 S-BASE-v1**。证据 `EV-H006-P2`；动作 `ACT-H006-P12/P13` 已 done，**open：`ACT-H006-P2`（补退市价格/状态、PIT 行业/ST、小盘基准后复跑）、`ACT-H004-PIT`**。
- **研究证据总账 + yjbb 修复（2026-12-19）**：`research_evidence`/`research_action` 表 + `scripts/research_ledger.py`（`sync/show/next/done`）+ `/api/data/research/evidence|actions` + `/research` 第 6 节；证据 `EV-H006-P0/EV-H003/EV-H004B/EV-H006-P2` 均保存脚本原始 JSON。修复 `_find_latest_yjbb_date` 升序先返回 `20260331`（动态降序候选 +3 回归）；生产实测 **20260930**，周一 15:30 起筛选使用最新已披露报告期（不改阈值/评分/卖出）；`stock-dashboard#21` 已关闭。
- **子项目 v0.12.53（当前生产 v0.12.53/tag `3e1d0e2`，基线 1329）**：L1 optimize 默认 rqalpha + 未知值 fail-closed；L2 rqalpha `POST_SETTLEMENT` 账户快照对账后投影账本（现金/持仓/可卖/T+1、含费成本元数据）；:8080 GO / :8081 verify PASS / m3 daily-check red=0/warn=2 周末 / ops red=[]/warn=[] / health healthy；周一 12-21 首日观察 rq tick 快照投影账本/NAV。详情见 `docs/iteration-log/2026-12.md`。
- **周度运行/preflight/纸盘**：12-14→18 5/5 completed、daily_close 5527/5527、Q0 PASS（仅 12-16 AI 19/20 WARN）；TopN AI 99/100、自选池 8/20（Decimal 已修）；纸盘 NAV 97,264.97、现金 93,981.97、持仓 002215 100/002648 100（仓位 3.4%）、plan #39（12-21）pending 全 hold；`paper-trading#21` 已由子项目 v0.12.51 修（母侧只读观察）。
- **门禁**：母 **1757** / vendor **1329**（2026-12-29 生产临时 worktree gate 实测，基线 1753→1757 含 Q0 4 用例；vendor 仍 v0.12.53/tag `3e1d0e2` 记录值，T216 待按 tag vendor 后升级）；生产同步后 Q0 复跑确认；三端口 200。

> v0.12.50/51/52/49/47 与 H-003/H-004b 历史详情见 `docs/iteration-log/2026-12.md` 与 `docs/handoff-archive-2026.md`（只读，不整本加载）。

## 下一步方向（按此顺序，一次一步，每步带生产证据）

1. **子项目 T216/T217/T218 合并与 vendor（2026-12-29 新增，待相应项目会话执行）**：`paper-trading` 已推 main 的 T216（`ba1ecc4`）/T217（`161115b`）待按 tag 干净 vendor 入母仓；T218 在分支 `fix/ai-guidance-20261229`（`5b73361`，未合并）——子项目会话合并发版后母侧再 vendor + 升基线 + :8081 部署核对。母仓 vendored 现仍 v0.12.53。
2. **12-21（周一）交易窗口**：plan #39（12-21）pending 全 hold；08:20 preflight PASS、09:30 计划执行/H006 不改；:8081 已切 rqalpha + L2 快照投影，核对 rq tick 日志/账本/NAV；16:00 AI 自选池 000504/002582/600418 验证；17:45 新计划/Q0。
3. **`ACT-H006-P2`（H-006 下一步，母侧只读研究）**：先补**退市样本**（当前 `instrument.delist_date` 0；Tencent 对部分近年退市有行情、SH 老退市为空，需找全量 PIT 源并补财务/股本）、**PIT 行业/历史 ST**、**小盘基准**（中证500/1000/2000）后按已冻结预注册复跑；补不齐则保持“不足以支持”，不进入 Phase3、不改 S-BASE-v1/不碰 :8081。
4. **`ACT-H004-PIT`（H-003/H-004b）**：PIT 总回报、全市场对照与样本外复核；120/250 日窗口需 2027；同样受退市样本缺失约束，结论不得越过现有“评分非收益预测”。
5. **上下文/仓库纪律**：本文件保持精简（≤100 行）+ 月度账本；必读总量 ≤120KB 受 `scripts/check_context_budget.py` 约束；prunable worktree 清理，3 个旧分支各自独有提交保留；提交前 `precommit_check.py`。

> 路线与 Q0–Q5 见 `docs/value-project-roadmap.md`；旧步骤见 archive §2。

## 已知隐患

- **H-006 数据缺口（未解决）**：快照 active-only（`delisted_codes_in_db=0`，survivorship_bias=1）；行业/ST 是当前快照非 PIT；仅 10 个年度 cohort、250d 重叠/宏观冲击、样本功效低；3 项主假设首轮均 inconclusive → **不得 adopt/不得改策略/不得接真实账户**；下一班仅按 `ACT-H006-P2` 补数据复跑。
- **纸盘执行异常已由子项目 v0.12.51 修复（paper-trading#21；母侧只读）**：plan #36 卖侧、#38/#39 日期混淆、15 vs 20 池由子项目修；母侧只读合规审计/观察，不改 vendored、不代调策略。
- **上下文负载**：handoff 已精简、iteration-log 按月拆分；`scripts/check_context_budget.py` 检查必读≤120KB/handoff≤100 行；不要在小文件里重新堆历史长文。
- **2026-10 分析缺口**：不重建、不插补；不进绩效样本。
- **K 线/行业覆盖**：活跃 5527；13 只无 K 线在 allowlist（9 退市 + 4 停牌/无新 bar）；5 只 >30 日 stale；`sector_null=6`；kline 2026-11 起大量 shares 为空（本快照 2025 cohort 不受影响，未来新 cohort 需注意）。
- **deploy 窗口/运维**：交易日 15:30–19:00 禁止部署/重启；改 routes/模板/采集需重启 `stock-dashboard.service` 并 verify；nec 双项目互不干扰、CPU 老、依赖已钉住，主工作树归母方。
- **AI 自选池**：Decimal 崩溃修复需周一 16:00 批次实测 000504/002582/600418；纸盘条件单 #2 已 expired。

> 其余历史隐患见 `docs/handoff-archive-2026.md` §3。

## 历史交接区（追加，不删）

> 原历史交接区已迁至 `docs/handoff-archive-2026.md` §4；今后历史交接直接追加到该文件，避免 handoff 膨胀。
