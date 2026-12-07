# 候选池与分析池设计复核（2026-12-07）

> 触发：用户发现“分析池仍是 20 只，但程序/页面里出现 40 只以上，且没有排除算法与数据库记录”。
> 结论：**需要迭代，但不是简单把 20 改成 40**。当前有 3 个独立问题叠在一起：
> ① 20 是硬截断、截断前不落库；② 页面把“当日候选”和“历史分析”合并，显示成 40+；
> ③ 12-07 同日有两个批次（12-04 run 的补跑 + 12-07 run）各 20 条，`analysis_date` 按“生成日”都记 12-07；日期本身符合“逐日累积”设计，但缺少 run_date/批次区分，页面把它们当成同一天 40 条。

## 1. 现状链路

```text
全市场 5527
  └─ 初筛 pre_filter_stocks（PE 3~20、PB<=3.5、市值 30~50000 亿、价格>=0.5、排除 ST）
       └─ 12-07 生产日志：Candidates 820（with ROE 819）
            └─ 7 门硬规则 + 5 维评分（ROE/PE/成长/负债/毛利）
                 └─ 按 score 降序，截断 [:max_candidates]
                      └─ 12-07 生产日志：通过评分 20 只（这里是截断后的数，不是 7 门通过数）
                           └─ 写 screening_result 20 行
                                └─ AI 分析这 20 行（analyze_batch_parallel）
                                     └─ 首页 = 最新 20 + 历史分析过的股票（并集）
```

关键代码/配置：

| 位置 | 作用 |
|---|---|
| `config/config.yaml:28` | `max_candidates: 20`（硬上限） |
| `src/screener/value_screener.py:562-564` | `_max_n()` 读取 `max_candidates`；**2026-12-08 修复前只读顶层，`screener.max_candidates` 实际未生效、永远走代码默认 20** |
| `src/screener/value_screener.py:622-631` | 单策略：7 门通过 → 评分 → 排序 → `[:max_n]` |
| `src/screener/value_screener.py:633-666` | 多策略：每个策略池各自截 20，返回 union |
| `src/screener/value_screener.py:688-703` | 多策略 union **没有再次截断**，然后直接 `save_batch` |
| `src/scheduler.py:965-998` | AI 只分析 `screening_result` 里已保存的行（当前 20） |
| `src/web/routes.py:371-392` | 首页把最新 20 与 `stock_analysis_history` 历史股票合并 |
| `src/models/database.py:1203-1217` | `analysis_date` 用**生成当天** `now[:10]`（逐日累积设计），但没有单独的 run_date |

## 2. 证据（2026-12-07）

### 2.1 当日真实漏斗

生产 `journalctl` / `run_log`：

```text
2026-12-07 15:36:32  Candidates: 820, with ROE data: 819
2026-12-07 15:36:32  [筛选] 候选 820 只 → 通过评分 20 只
2026-12-07 15:36:32  Selected: 20 stocks
```

`run_log`：`20261207_153013 completed`、`screened_count=20`、`total_stocks=5527`。
`screening_result` 12-07：20 行，score 69.7~97.2，`reason` 20/20 非空。

只读复算（用 `stock_snapshot` + `financial_summary` 重跑 7 门，**不是当日 live 快照**，仅用于量级判断）：

```text
snapshot_rows 5527
prefilter 1113
gate_pass 35
```

即：7 门通过约 **35 只**，实际只保存/分析 **20 只**，约 **15 只通过 7 门但被静默丢弃**。精确数需要在 `run_screener` 里记 funnel；复算与生产 live 的 820 有差异（快照/实时字段不同），不把它当权威数字。

### 2.2 为什么页面会显示 40+

`stock_analysis_history`：

```text
distinct codes = 41
rows = 938（2026-07-08 ~ 2026-12-07）
2026-12-07  analysis_date = 2026-12-07  run_id=20261204_153017  20 条（10:34-11:00）
2026-12-07  analysis_date = 2026-12-07  run_id=20261207_153013  20 条（16:09-16:44）
```

首页逻辑是“最新 `screening_result` 20 只 + 历史分析过但不在最新结果里的股票”（`routes.py:371-392`）。
当前 `41` 个历史 code，不在最新 20 里的有 `21` 个，所以首页并集 **41 只**。
用户看到的“40 多只”主要是这个**并集**，不是当天真的分析了 40 只。

### 2.3 同日两个批次，缺少 run_date 区分

`20261204_153017` 的 AI 补跑发生在 **2026-12-07 10:34-11:00**，`analysis_date` 写 **2026-12-07**；`20261207_153013` 的正常批次在 16:09-16:44，也写 **2026-12-07**：

```text
analysis_date=2026-12-07  run_id=20261204_153017  20 条（补跑 12-04 候选）
analysis_date=2026-12-07  run_id=20261207_153013  20 条（当日候选）
```

`analysis_date` 用生成当天 `now[:10]` 是 **“逐日累积可追溯”的原始设计**（`3def84c`），改它会把“哪天生成的分析”改错。真正的问题是：
- 表里没有独立的 `run_date`，页面无法区分“12-04 的候选在 12-07 补分析”和“12-07 的候选”；
- 同日 40 条被首页当成一个池，看起来像一天分析了 40 只；
- `analysis_outcome` 按生成日取 T+1 入场，补跑批次从 12-07 起算——这是“生成日”语义下的自然结果，不应在不确认口径前改成 run 日期。

**结论：保留 `analysis_date` 语义；新增/展示 `run_date`（或 `run_id` 对应的批次日期），让页面能区分批次。**

## 3. 问题清单

### P0（必须先修，不改上限也要做）

1. **截断前不落库**：`score_candidates` 先 `[:max_n]`，`run_screener` 只保存截断结果。7 门通过但排在 21+ 的股票没有任何记录，无法回答“为什么没分析它”。
2. **`screened_count` 语义是“保存数”不是“通过数”**：`run_log.screened_count=20`、日志“通过评分 20 只”都会让人以为只有 20 只通过 7 门。
3. **多策略 union 无最终上限**：`multi_strategy=True` 时每个策略池各 20，union 最多 60，`save_batch` 前不截断；AI 会把 union 全部分析。这与单策略的 20 不一致，也是“40+”的一个潜在来源。
4. **缺少 run_date/批次口径**：`analysis_date` 是生成日（设计如此），但同日补跑 12-04 批次与 12-07 批次混在一起，页面无法区分；不是把日期改回 run 日期，而是补 run_date/批次字段并在展示层区分。
5. **首页混排当前候选与历史分析**：没有“当前批次/历史”分区或过期标记，用户无法判断 41 只里哪些是今天选的、哪些是历史。

### P1（选择策略与失败兜底）

6. **20 是硬编码默认值**：`max_candidates` 同时承担“保存上限”和“AI 分析上限”，没有区分 `persist_limit` / `analysis_limit`。
7. **没有 reserve/backfill**：12-07 AI 19/20，`600211` 失败；排 21+ 的通过者不会被补上，也没有“失败后补位”的记录。
8. **只有 score 排序，没有分散/流动性约束**：如果放宽到 30-40，可能出现行业/风格过度集中；当前没有 sector 上限、成交额/流动性下限、单票权重约束。
9. **AI 预算未量化**：12-07 两个批次合计 39 次调用、约 70.6 万 tokens；单批 20 只约 26-35 分钟。40 只约翻倍，可能压到 17:45 纸盘计划窗口并触发 NIM 限流；12-07 已把并发放到 4/间隔 1s/不限 RPM，下一批实测后再定。

### P2（展示与研究）

10. **UI/API 默认 limit**：`/api/screening` 默认 20、新闻池 `limit=20`、K 线活跃池 `Top25`；放宽后要同步分页与预算。
11. **历史保留策略**：`stock_analysis_history` 938 行、41 个 code，没有“只保留最近 N 个交易日/每 code 最新 K 条”的清理策略。
12. **研究快照**：候选池/排名没有按 run 落不可变副本，R6 无法从旧 run 重放“当时为什么选这 20 只”。

## 4. 方案对比

| 方案 | 做法 | 成本/风险 | 结论 |
|---|---|---|---|
| A. 保 20 + 台账 + 补位 | 全部 7 门通过者落库（rank/selected/reason），AI 仍分析 20；失败从 21+ 补位 | 低；不改 AI 预算 | **先做** |
| B. 直接放宽到 30/40 | 改 `max_candidates` | AI 时间/ tokens 约翻倍；仍无台账；限流风险 | 不建议单独做 |
| C. 分层分析 | Top20 深度分析；21-40 只做轻量评分/摘要；按需深度分析 | 中；需要新 prompt/队列 | 可作为 B 的替代 |
| D. 多策略 union 收口 | union 后按统一 `analysis_limit` 截断或按策略配额 | 低；修一致性 | **P0 一起做** |
| E. 首页分区 | “当前候选 20”与“历史分析”分 tab；过期标记 | 低；纯展示 | **P0 一起做** |

## 5. 推荐迭代顺序

### 第 1 步：可观测 + 台账（不改 AI 预算）

- 新增 `screening_candidate`（或扩 `screening_result`）记录每个 run 的：
  `run_id, code, name, score, rank, prefilter_pass, gate_pass, gate_reasons, excluded_stage, excluded_reason, selected_for_ai, ai_status`；
- `score_candidates` 不再直接丢弃 21+：返回/保存全量 7 门通过者，`selected_for_ai` 标记前 N；
- `run_log`/`pipeline_progress` 增加 `prefilter_count`、`gate_pass_count`、`selected_count`；
- 多策略 union 在 `save_batch` 前统一按 `analysis_limit` 截断（或按策略配额）。
- 验收：任一天可回答“5527 → 初筛 X → 7 门 Y → 分析 20 → 失败 Z → 补位 W”，且每个 7 门通过者都有记录。

### 第 2 步：批次口径与首页分区

- 保留 `analysis_date` = 生成日（不改成 run 日期；`3def84c` 的“逐日累积”设计）；
- 在历史记录/查询里补 `run_date`（从 `run_id` 前缀派生）或直接在页面显示 `run_id`，区分“12-04 候选在 12-07 补分析”和“12-07 候选”；
- 首页把“当前候选”和“历史分析”分开，历史默认折叠/按日期过滤，不再混成一个 41 只的池；
- 验收：12-07 页面能分别显示“当日 run 20 条”与“补跑批次 20 条”；首页默认只展示当前 20。

### 第 3 步：放宽分析池（可选，先测量再决定）

- 配置拆成 `persist_limit`（台账，默认全量 7 门通过）与 `analysis_limit`（AI，默认 20）；
- 先试 `analysis_limit=30`，记录耗时/tokens/失败率；若 30 能在 17:30 前完成且失败率不升，再评估 40；
- 加 sector 上限（例如同行业最多 3 只）与流动性下限；失败自动从 reserve 补位；
- 验收：AI 在 17:30 前完成、无 429 风暴、失败有补位、行业集中度可控。

## 6. 明确不做

- 不为了“凑 40 只”放宽 7 门阈值；不删除已通过的硬规则；
- 不把历史分析股票重新标成“当日候选”；
- 不在没有 token/时间预算的情况下直接改 `max_candidates=40`；
- 不伪造 12-04 的缺失分析记录。

## 7. 待用户决策

1. AI 分析预算：先维持 20（推荐），还是直接试 30？
2. 行业分散：是否加“同行业最多 N 只”的硬约束？
3. 历史分析保留：全部保留、按 code 保留最新 K 条，还是只保留最近 N 个交易日？

## 8. 落地进度（2026-12-08）

- **第 1 步已落地**：`screening_result` 新增 `rank / selected_for_ai / excluded_stage / excluded_reason`；`run_screener` 用 `score_candidates(return_all=True)` 把全部 7 门通过者落库，TopN 标记 `selected_for_ai=1`，其余 `excluded_stage=top_n` 并写可读原因；返回给编排层/AI 的仍是 TopN。
- `get_latest_results` / `get_results_for_run` 默认 `selected_only=True`，AI/首页仍只看到 TopN；审计用 `selected_only=False` 可取全量。
- **顺带修复**：`_max_n()` 之前只读 `cfg['max_candidates']`，而 config.yaml 在 `screener.max_candidates`，导致配置一直没生效、永远 20；现已读嵌套段并加回归。
- 多策略 union 也走同一台账：union 全量落库，按统一 TopN 标记 selected。
- 待做：漏斗报告脚本/页面、`run_date`/首页当前与历史分区、`prefilter_count` 落库（当前只有日志）。
