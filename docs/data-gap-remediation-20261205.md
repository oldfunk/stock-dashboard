# 数据缺口修复方案（2026-12-05）

> 创建：2026-12-05 · 依据：Q1 基线、Q0 前缀检查、`ops_source_probe` 实测 · 原则：真实数据、fail-closed、不插值、不重建 2026-10。

## 1. 缺口清单

| 缺口 | 规模 | 影响 | 根因 | 可修复性 |
|---|---:|---|---|---|
| BJ `sector` NULL | 275 只 | 行业分散/提示词信息不足 | S8 只覆盖 74 只 BJ；申万 0 只；东财/雪球不可用 | **高**：CNInfo 公司概况有行业 |
| 非 BJ K 线 stale | 4 只 | 基本无交易影响 | 002717/301139/688121/688496 均 *ST/退市整理/停牌 | **高**：确认后进 allowlist |
| 920305 无 K 线 | 1 只 | 停牌票 | 停牌 | **高**：allowlist |
| 688520 `roe_5y_avg` 空 | 1 只 | 单票估值指标缺失 | 近 5 年 ROE 缺失/负权益，10 年 -207% | **中**：保留空值 + 说明 |
| 2026-10 分析缺口 | 整月 | 历史对比/回测断点 | 原始文本缺失，非 PIT | **不修复**：显式标注 |
| BJ K 线 `volume` NULL | 305 只 | 量价因子可能缺 | 新浪 volume 是股、东财是手，避免混单位 | **中**：先确认口径 |
| `backfill_progress` no_data | 2911 条 | 历史深度不足 | 上市晚/退市/源早段无数据 | **低**：分类，不追全量 |

## 2. 修复方案

### A. BJ 行业（P1，最高优先）
**实测**：`stock_profile_cninfo(symbol=...)` 对 920000/920001/920002/920005/920006/920007/920008/920010/920014/920016/920017/920018 共 12/12 返回“所属行业”（CSRC 大类，如“汽车制造业”）；920305 停牌返回空。S8 只覆盖 74 只 BJ，申万 0 只，东财/雪球当前不可用。

**推荐**：新增独立字段，不覆盖现有 `sector`：
- `sector_csrc`：CNInfo `所属行业`（CSRC 大类）；
- `sector_source`：`sina` / `sw` / `cninfo_csrc`；
- `sector_level`：`sina板块` / `sw一级` / `csrc大类`。

适配器 `fetch_cninfo_sector(code)` 只读 `stock_profile_cninfo`，失败/空返回 None；只对 `sector IS NULL` 的 BJ 回填，不覆盖已有 S8/SW 值。UI/AI 提示词显示“CSRC大类：汽车制造业”，明确粒度不同。

**备选**（不推荐先做）：
- 直接把 `sector` 写成 `CSRC:汽车制造业`：快，但污染现有行业分类；
- 手工 CSRC→申万映射：准确但维护成本高，等 275 只回填后再评估。

**验收**：≥95% 的 321 只 BJ 有 `sector_csrc`；抽 10 只人工核对；Q0 `sector_null_by_prefix['920']` 降到 <5%；不出现错误行业；单测覆盖成功/空/异常。

### B. 预期无 K 线 allowlist（P0，先做）
- 用 `stock_info_sh_delist` / `stock_info_sz_delist` + 名称 + `daily_close` 长期横盘确认 002717/301139/688121/688496/920305 的状态与原因。
- 新增 `expected_no_kline`（表或配置）：`code, reason, source, checked_at, until`；Q0/金丝雀把它从“stale/无 K 线”硬失败中排除，但仍在报告中列出。
- **不补假数据**；若未来恢复交易，allowlist 到期自动重新检查。
- 验收：13 只无 K 线 + 4 只 stale（共 17 只）全部有原因和证据；Q0 无假红；新增/恢复交易的票不会被永久排除。

### C. 688520 负 ROE（P2）
- 保留 `roe_5y_avg=NULL`，不插值；在 `financial_summary` 增加可解释字段或派生说明：`roe_5y_status='negative_equity_or_missing'`、`roe_10y_avg=-207.26`。
- 分析/面板显示“ROE 不可比（负权益/近 5 年缺失）”，不要显示 0 或空白。
- 验收：单测锁定“空值不转 0”；UI/提示词可读；估值计算遇到空值走 fail-closed。

### D. 2026-10 分析缺口（P2）
- 不重建（无原始文本、重建非 PIT）。
- `data_quality_report`/面板/月报明确写“2026-10 缺失（不可重建）”；月度环比、回测、归因计算排除该月，不用 0 代替。
- 验收：报告和 UI 均可见；新增测试防止“缺月被当 0”。

### E. BJ K 线成交量（P2，已完成口径确认）
- 2026-12-06 实测 `amount / volume ≈ close`（002843 15.76≈16.24），库内 `volume` 是**股**，不是手。
- 新浪 volume 同为股，`_fetch_kline_sina` 直接写入，不做 /100；新增单位契约测试。
- 回填 305 只 BJ 近期 K 线的 volume；抽 3 只与新浪原始值对照。
- 不把“股”写成“手”，不做跨口径混写。

### F. `backfill_progress` no_data（P3）
- 按前缀/上市日期/退市状态分类；`no_data` 不等于缺口，建立“预期无早段数据”清单，避免每次回填重复尝试。
- 不追求 100% 历史深度；B3 全市场复核以“可交易、可复现”为准。

## 3. 实施顺序

| 阶段 | 内容 | 产出 | 验收 |
|---|---|---|---|
| P0 | 确认 13 只无 K 线 + 4 只 stale 停牌/退市；建 allowlist；Q0/金丝雀接入 | 分类报告 + allowlist | Q0 无假红；17/17 有原因 |
| P1 | CNInfo 行业适配器 + `sector_csrc/source/level` + 回填 275 只 + UI/提示词 | 行业覆盖 ≥95% | 抽检 10/10；Q0 920 NULL <5% |
| P2 | 688520 说明 + 2026-10 标注 + 成交量口径 | 语义修复/文档 | 单测 + UI/报告 |
| P3 | B3 全市场复核、历史深度分类 | 复核报告 | 不误判源缺失为策略问题 |

## 4. 测试与门禁

- 新适配器/字段：单测（成功/空/异常/不覆盖已有 sector）。
- allowlist：单测（排除、到期、恢复交易）。
- Q0：前缀级 `sector_csrc` 覆盖、`expected_no_kline` 排除、`daily_close`/`financial` 保持 FAIL。
- 源探针：每周矩阵增加 `sector_cninfo` 样本；行业源变化告警。
- 金丝雀：每板块样本保持 PASS；新增 BJ 行业字段检查为 WARN。
- 全量 gate 基线只升不降；生产 worktree 跑 `scripts/gate.sh`。

## 5. 不做

- 不插值、不把“北交所”整体判为无行业/无数据。
- 不重建 2026-10 分析。
- 不把 CSRC 大类覆盖到已有 S8/SW `sector` 上。
- 不为了覆盖率把停牌/退市票硬凑 K 线。

## 6. 结构性修复原则（本次起强制）

- **改共享层，不改调用点**：市场/源决策集中在 `src/data_source_policy.py`，`fetch_kline_data`、测试、运维探针共用同一张链；不再在各函数里补 `if market == ...`。
- **类级根因**：修“单样本推全局”这一类，而不是只修 920xxx；修“候选池才重建”这一类，而不是只补 308 只。
- **契约测试**：每个修复必须有一个会在同类问题复发时失败的测试（正/反样本、跨市场、allowlist 到期）。
- **可观测**：每个缺口要么进 Q0/金丝雀硬门禁，要么进 allowlist/WARN，不允许只写日志。
- **临时补丁**：必须标记为债务、写到期/责任人；到期自动回到硬门禁，不能永久静默。
- **数据模型优先**：能通过字段/表表达的状态（`sector_source/level`、`expected_no_kline`、`roe_unavailable_reason`）不要用散落的 if 表达。

## 7. 执行结果（2026-12-06）

- **P0 完成**：`expected_no_kline` **17 只**（13 无 K 线 + 4 stale），有 reason/source/until；Q0/金丝雀接入，`stale_by_prefix={}`。
- **P1 完成**：CNInfo 行业回填 **274/275**（920305 停牌为空），BJ 覆盖 **320/321**；全市场 `sector_null` 280→**6**；不覆盖 S8/SW `sector`。
- **P2 完成**：688520 `roe_unavailable_reason` 已写“负权益/不可比”；2026-10 `known_data_gaps` 已登记；成交量实测为“股”，新浪 volume 直接写入，BJ 12-04 `volume` **320/320**。
- **P3 完成**：`b3_full_market_review.py --strict` **PASS**；`daily_close/financial` 各前缀 100%，K 线缺口全部在 allowlist 内。
- 运维：源探针/板块金丝雀/开盘前预检/cron 15 条持续跑；allowlist 到期自动复检。

## 8. 与子项目协作

子项目的 `release-gate` / `verify-instance` / `daily-check` / `ops check` 已经证明“明确预期状态 + 端到端验收 + allowlist”有效。母项目可直接复用这套模式，但数据源探针/行业适配器属于母项目侧，避免重复建设；如果子项目已有行业/数据覆盖适配器，按只读契约接入，不复制第二套口径。
