# iteration-log 序言与历史约定（2026-09 起）

> 从原 `docs/iteration-log.md` 拆出；月度变更记录见 `docs/iteration-log/YYYY-MM.md`，
> 索引见 `docs/iteration-log.md`。内容保留原文，不再作为当前事实源（当前以 `docs/handoff.md` 为准）。

# Stock Dashboard — 迭代进程账 (Iteration Ledger)

> 本文件是开发迭代 agent 的全局上下文源。每次迭代前先通读它了解历史与现状，迭代后追加条目。
> 维护者：开发 agent + 用户。零 emoji（允许 Unicode 排版 → ↑ ↓ ✓）。

## 项目定位
A股价值投资看板。生产实例跑在生产服务器的 systemd `stock-dashboard.service`，端口 9527，每日 15:30 选股 + 实时行情（部署目标见本地 `deploy.local.md`，不入库）。代码真相源 = GitHub `origin/main`，生产服务器从 origin 拉取部署。

**终极目标**：做一个自己用的 AI 自动盯盘投资工具，最终让 AI 接管投资决策。当前阶段以价值投资门规与结构化 AI 分析为核心，围绕它搭一个好用的网页面板。网页面板 UI 已基本定型，但要做到足够细致和直观还有距离。当前系统能做详尽的分析（筛选 + 结构化 AI 评估 + 估值 + 策略），但还做不到 AI 接管操作——这是终极目标，不是现在。

## 当前真实状态（2026-10-21 快照；2026-11-19 复核修正）

> 本节是 10-21 的现状快照，**最新状态以 `docs/handoff.md` 为准**；下面带「11-19 复核」的行是这次改过的。

- 项目定位：价值投资**数据面板**。生产服务器跑采集/筛选/展示；AI 分析用用户自带 Key（`/llm` 配置 + 队列执行），面板不再内联 AI 分析。
- 每日流水线：工作日 15:30 采集→筛选（5527 → 20 候选）→ K 线拉取，正常。**11-19 复核**：K 线为活跃池 + 全市场轮换；`market_state` 日频快照与 AI 分析后台触发均已接入（见 `architecture.md` §2）。
- AI 现状：本地 Zen/Pollinations 双通道 9/07 起相继不可用；自带 Key 分析已上线（`/llm` 配置 + 队列执行）。**11-19 复核**：模型固定 GLM-4.5-Flash（路由 4.7-Flash），11-17 首跑 20/20、数字抽检 0.5 处/只；周六复盘硬规则 + LLM 决议均已落地。
- 面板：首页三视图（候选总览默认/AI 观察池/钉选）；列表卡片只展示数据（指标/评分拆解/监控条件/笔记入口）；投资笔记（journal + 钉选股 notes）正常展示 AI 分析写回内容。
- 量化路线：**11-19 复核修正**——`src/paper/`（M4a 自研）已删除；`/paper` 路由**存在**（2026-09-29 起 M6 全量合并，指向 :8081 子项目面板，运行契约见 `architecture.md` §9.7）；策略 Tab 与 `/candidates` 独立页已删除（git 历史可查）。
- `deep_research` 表：已删除（2026-09-23 用户批准；5 行已备份生产 `data/backup/deep_research_backup_20260923.json`；全仓零代码引用）。
- 2026-10-21 专业化三件套：信号前向收益验证（`/outcomes`）、真实年报股息 + fail-closed 红利池、AI prompt 新闻事件上下文；周六 09:00 自动维护。
- 2026-10-22 UI 三修：候选卡评分拆解点击跳转（缺 stopPropagation）、历史笔记页 500（`journal_by_date` 未定义 `_news_dao`，数据未丢）、红绿开关详情页/信号页/K线不跟随（补 us CSS 覆盖 + localStorage 恢复 + K线取色随开关）。
- 2026-10-22 UI 净化 + vendor：评分拆解去深色线框（浅灰底区块 + 行线/总分线用浅灰变量）；子项目 vendored v0.4.0→v0.6.5（条件单/回测修正/AI 实时执行层/固定交易时段 runtime）。
- gate 基线：下限记录 `scripts/gate-baseline.txt`，gate.sh 自动强制（2026-10-22 起；按测试规则本机不跑 pytest）。CI（GitHub Actions `gate.yml`）自 2026-10-22 起对每次 main push 留机器测试记录，权威门禁仍是生产 gate。
- 数据缺口：82 只无 roic/fcf（多为东财无数据的小盘股，C2.5 永久兜底，非 bug）；`sector` 生产回填 2594/5527 行（S8 新浪 49 板块映射 2999 只，2026-09-22 live 实证；未收录新股保持 NULL，行业均值 WHERE 过滤不受污染）。
- 面板短板（P1）：评分透明化已落地；AI 笔记增强/时间线交互/详情页体验待做。

## 目标与发展框架（2026-09-04 设立）

六层架构，每层注明 Berkshire 对标：
1. 数据层（Tencent + AKShare）：对标 financial-data 双源规范；B1 在此层加验算闸
2. 验算层（新增）：B1 Decimal 精确验算 + 交叉验证，LLM 不得心算
3. 筛选层（7 门 + 豁免）：B4 对标 quality-screen A/B/C 豁免细化
4. 分析层（prompt + 模型池）：B2 强制结论三态 + 三档价格区间；深度短板的主战场
5. 纪律层（策略 + 持有）：B3 成长 α 纪律 + 多策略独立候选池；B5 论点漂移跟踪
6. 展示层（透明化）：P1③ 已完成，要新数据先有新数据（旧行 NULL 整块不渲染是设计）

里程碑：
- M1 分析可信（目标 9-14）：B1 + B2 上线，每个候选估值可验算、结论有三态
- M2 策略分化（目标 9-30）：B3 + B4 + 多策略接入流水线，三策略独立候选池
- M3 持有纪律（目标 10 月）：B5 + B6 + B7 + 钉选股监控条件提醒

## 自动迭代方向（2026-09-13 设立，09-12 更新）

> 开发只提交到 GitHub，生产从 origin 拉取部署。每次迭代前通读本文件 + `docs/architecture.md`。

### 已完成清单（2026-09-12 人工 + Hermes 合计）
- B1–B8：估值验算闸 / 三态结论 / 成长α / 豁免细化 / 论点漂移 / 状态机 / 周报模板 / total_shares 修复
- C1–C2.5：终值验算闸 / 东财第二财务源 / 东财补 roic/fcf
- P1③ 全子项：score_breakdown / score_detail 落库 / 候选卡五维拆解 / 详情页独立评分拆解
- P1②：历史笔记对比 / 矛盾信号检测
- 其他：model 列落库 / AI 失败可见 / Discord 通知 / 钉选股独立视图 / strategies.yaml 定义 / deep_research 清理
- P0#1-3 M2 多策略接入（2026-09-14/15 完成）：`402cd5e` 后端核心（strategy_tags 列 + 迁移守卫 + load_strategies + multi_strategy 开关 + 5 单测，已合入 main）+ `293e08d` 前置（strategy_tags 透传 + 首页策略 Tab + 3 回归测试，已合入 main）
- P1#5 分析摘要前置（2026-09-15 完成，`6256d58`，在 nightly/20260914 待合）：moat_type/mgmt_score/iv_range 透传 + 候选卡摘要块 + 4 回归测试
- P1#6 操作指引强化（2026-09-15 完成，`4495b9c`，在 nightly/20260914 待合）：交易 Tab trade-guide 一句话指引 + 5 用例渲染验证

### 当前未完成项（按优先级）

**P0 — M2 多策略接入（目标 9-30，已完成，剩 orchestrator 开关收尾见下一步）**
1. [x] **策略管线接入**（2026-09-14 完成，`402cd5e`，已合入 main）：`src/screener/value_screener.py` 新增 `load_strategies`（读 `config/strategies.yaml` 三策略阈值）+ 单股策略阈值检查 + `score_candidates`/`run_screener` 支持 `multi_strategy` 开关（默认关闭，单策略行为不变）；multi 模式按策略分组输出三独立候选池并持久化去重；单测 5 项。
2. [x] **策略标签**（2026-09-14 完成，`402cd5e` schema + 迁移守卫，已合入 main）：`screening_result` 新增 `strategy_tags`（TEXT，JSON array），记录命中策略（如 `["growth","dividend"]`）；`293e08d` 在 `_enrich_stocks` 透传为 `s['strategy_tags']`（NULL/非法值默认 `[]`）。
3. [x] **首页展示**（2026-09-15 完成，`293e08d`，已合入 main）：首页候选池策略 Tab（全部 / 成长 / 红利 / 反转），`_stock_list.html` 按 `strategy_tags` 纯前端过滤，旧数据默认全部分类可见；回归测试 3 例。
4. **注意**：`strategies.yaml` 中 growth 的 `alpha_criteria`（定价权/壁垒/增长质量三标准）和 `exit_triggers` 是 AI Berkshire 核心，但目前 AI 分析的 `investment_strategy` 已有类似字段。本次只做**阈值筛选**，不做 AI prompt 改动。

**P1 — 分析深度补强（已完成，M2 完成后落地）**
5. [x] **分析摘要前置**（2026-09-15 完成，`6256d58`，在 nightly/20260914 待合）：`_enrich_stocks()` 解析 `ai_analysis` JSON 提取 `moat_evaluation[0].type` / `management_score` / `intrinsic_value`，写入 `s['moat_type']` / `s['mgmt_score']` / `s['iv_range']`（NULL/异形行守卫为 None，有值才渲染）；候选卡新增摘要块；回归测试 4 例。注：2026-09-13 nightly 与 08-30 条目曾记一次前置，本次为合并冲突后存量丢失的重做，以本次为准。
6. [x] **操作指引强化**（2026-09-15 完成，`4495b9c`，在 nightly/20260914 待合）：交易 Tab 在 trade-grid 下方新增 trade-guide 动态行，按 `trade_parsed.signal`（大小写归一）生成一句话指引（BUY 含置信度/目标价/止损、HOLD、AVOID），无 trade_parsed 不显示；Jinja 五用例渲染验证 5/5。

**P2 — 可选（C3 或上游跟踪）**〔P2 仍冻结；其余 09-27/28 已恢复投入〕
7. ~~C3 AI 引用数字抽检~~（已取消，见 C3 注记）。
8. ~~上游跟踪~~（已取消：上游已解绑）。
9. ~~P2 体验优化 ⑤⑥⑦⑧~~（2026-09-23 停止投入，不再开发，roadmap 已归档）。

### 周六 live 验证（B6/B7）
- B6（监控池状态机）和 B7（周报模板）prompt 已就位，本周六复盘自动触发。
- 验证要点：watch 动作是否触发（基本面恶化 → watch + 观察项 + 期限）；journal 是否按新模板输出（池变动章节 / 逐股财报五句 / 小白标准）；coverage 校验是否记录缺失。
- 若验证通过：标记 B6/B7 为完成态。若不通过：根据实际输出修 prompt + 补单测。

### 迭代约束（开发必须遵守）
- 每次只做一件小而实的事，禁止改多个无关模块
- 全仓 pytest 零失败（下限见 `scripts/gate-baseline.txt`，只升不降）
- `collector/` `screener/` `analyzer/` 改动必须附单测
- 禁删 S1–S10 适配函数（除非替代 + 单测同到）
- 禁止 emoji（仅允许 → ↑ ↓ ✓）
- 提交到 nightly 分支，不直接 push main
- 生产服务器部署：合并后同步（pull + restart + 冒烟验证，长期授权直接合并）

## 分析能力方向（2026-09-04 用户定调）

原话归纳：现阶段把 AI 分析能力与 AI Berkshire 合并；未来让有分析能力的 AI 盯住算法筛出的少数股票；每次市场总结必须小白能懂、可基于历史记录写新分析、内容尽可能丰富且围着监控股展开、像财报一样全面；最终不丢任何股票信息，及时决定放弃或纳入。

量化执行策略：
1. 监控池定额：核心池 5~8 只 + 观察池 ≤5 只，总量 ≤12 只。多则浅，超额必须先出后进。
2. 股票状态机（每只必有态）：core（跟踪）/ watch（观察，注明观察项与期限）/ dropped（已放弃，必填原因 + 继任者或空缺说明）。状态变迁只走进出纪律，不许静默消失。
3. 进出纪律：调入必须写命中哪条触发条件；调出必须写原因（8 条否决线命中即时出，渐变恶化进观察期 2 周再议）；每次总结设"池变动"章节，无变动也要写一句"无变动及原因"。
4. 市场总结周报制（周六复盘，随 review 触发）：只出深度版（全覆盖，见 5）。每日短评已废弃，不做、不补。
5. 全覆盖门（程序校验）：深度版发布前校验池内每个 code 都在正文出现，缺一只打回；每只股段落结构固定：生意一句/财务一句/估值一句/风险一句/操作一句（财报式五句，细节用 Berkshire 七模块填充）。
6. 小白标准（三条硬性）：每节第一句必须是结论；术语必须括号白话注释；禁用未解释缩写。抽查不合格打回重写。
7. 历史连续性：每只股新分析必须引用 ≥1 条最近历史结论（注明 run_id 或 journal_date），并标注延续/修正/推翻；drift（B5）跟踪论点是否被证伪。

务实约束（防过度分析/过度迭代）：
- 丰富不等于注水：维度固定（上 4/5 条），不许自由发挥加章节；新维度须先进 backlog 排期。
- 频率与管线对齐：分析只跟周六复盘走，不另起高频任务；市场无大事时如实写"无大事"，不硬凑字数。
- 池子宁缺毋滥：不够格的宁可空着，不为凑数纳入；连续两周无池变动是正常态，不触发额外分析。
- 先深后广：单股写透优先于覆盖更多股；B5/B6/B7 做完前不许开新分析维度。

## 工程约定
- 零 emoji（允许 Unicode 排版 → ↑ ↓ ✓）。
- 每次迭代只做一件小而实的事，不求大改大动；禁止一次性改多个无关模块。
- 改动必须冒烟测试：`ssh <生产服务器> "cd <部署目录> && .venv/bin/python -c 'import 改动的模块'"` 确认无 import 错误；改动零 emoji（仅允许 → ↑ ↓ ✓）。
- **部署**：默认推 nightly 分支；长期授权直接合并后同步生产服务器（pull + restart + 冒烟验证）。
- 提交信息中文，写清「改了什么 + 为什么（想法）」。
- 改完：更新本账（勾掉 backlog 项、Changelog 追加）+ 推 Discord 简报。
- **git 工作流硬约定（防污染 main）**：每晚迭代在**当前 nightly 分支**上继续（开头 `git fetch origin && git rebase origin/main` 拉平上游，再 commit），commit 后 `git push origin HEAD`。**绝不在本地 `main` 上 commit**；合并走长期授权直接合并推送。push 后保持 HEAD 在 nightly 分支，勿切回 main（本地 main 由合并流程管理）。多日累积都落在同一个 nightly 分支，审计时一次性 `git log origin/main..HEAD --stat` 即可。

### 踩坑铁律（从真实事故提炼，每次迭代前必读）

1. **提交前想清楚，不重复提交同一文件**：README 在 4 个 commit 内被改了 3 次（`d0f8176` 新写 → `2d18db1` 全覆盖 → `b801d36` 去重），等于前两次白做。规则：对同一文件的修改如果间隔 < 3 个 commit，说明没想清楚，应该 `git commit --amend` 或等想清楚再提。
2. **handoff.md 只追加不删历史**：原文件有"历史交接区（追加，不删）"规则，但重写时整段消失。规则：重写 handoff.md 时，"历史交接区"段必须保留并追加新条目，不得删除已有历史。
3. **单一事实源，不重复维护**：README 数据源 S1–S7 完整表与 `architecture.md` §5 完全重复，两处维护改一处忘另一处必出错。规则：README 只放摘要 + 链接，完整内容只在一个文件里维护。
4. **里程碑日期必须与实际任务对齐**：roadmap.md 写 M1 目标 9-14，但 B1/B2 已于 9-05 完成，日期变成空壳误导。规则：里程碑完成后必须标注完成态或移除日期，不留"目标 XX 月"的空壳。
5. **共享 partial 的 CSS 必须写在 partial 里，不写在父页面**：`nightly/20260913` 为 AI 摘要区块写了 33 行 CSS，同时放在 `index.html` 和 `candidates.html` 两处（共 66 行重复）。合并后人工清理移到 `_stock_list.html`。规则：`_xxx.html` partial 是被多个页面 include 的，其专属样式必须写在 partial 内的 `<style>` 块中，不得写在父页面。新组件开发前先确认被几个页面 include，再决定 CSS 放置位置。
6. **分支合并前先检查共改文件**：`nightly/20260914` 和 `nightly/20260913` 同时改了 `_stock_list.html`，合并时 handoff.md 产生冲突。规则：启动新 nightly 前先 `git fetch origin && git log --oneline origin/main..origin/nightly/*` 检查是否有其他活跃分支在改同一批文件，有冲突风险时先协调合并顺序。

## 待办 backlog（细粒度，按优先级）
- [x] 评分体系透明化（2026-09-22 收口：行业均值参照四处补齐，roadmap P1② 一并关闭）
  - [x] 抽 `_score_breakdown()` 纯函数：把五维加权 + 一致性加分拆成可逐项解释的结构（透明化前置，不改阈值）
  - [x] `screening_result` 落库 `score_detail`（JSON）—— 后端半：schema + 迁移 + `score_candidates` 序列化写入（2026-08-22 完成）
  - [x] `screening_result.score_detail` 在 routes/模板消费展示（前端半，2026-08-23 完成）：routes 解析 `score_detail` 为 `score_detail_parsed`，`_stock_list.html` 新增「评分拆解」可折叠块（五维 raw/子分/权重/贡献 + 一致性加分 + 总分），index/candidates 双页 JS 切换 + CSS
  - [x] 详情页（stock_detail.html）评分卡片独立展开五大维度子分 + 加权公式（2026-08-24 完成，见 nightly #1）：routes 取最新 screening_result 行 score_detail 解析下发 + `ScreeningResultDAO.get_latest_for_code` + 详情页独立「综合评分拆解」段（五维进度条 + 一致性加分 + 总分），与候选卡共用同一份 score_detail
- [x] `stock_analysis_history` 补 `model` 列并落库（2026-08-23 完成）：schema + 迁移 `_add_column_if_not_exists` + DAO `save(..., model=None)` 签名 + `ai_analyzer._save_analysis` 传 `result.get('model')`；routes 取 `ai_parsed.model` 并下传模板，候选卡显示「模型: <model>」徽标
- [x] AI 分析失败可见（拆为后端落库 8-24 nightly #2 + 前端徽标 8-24 nightly #3）：
  - [x] 后端半：screening_result 新增 `ai_failed`(INTEGER) + `ai_failure_reason`(TEXT) + 迁移 + `mark_ai_failure()` + `update_ai_analysis` 成功清标记 + `_save_failure` 传原因（无 Key / 模型返回空·全部不可用）+ `AiAnalyzer._last_error`
  - [x] 前端半：routes 下发 `ai_failed`/`ai_failure_reason`；`_stock_list.html` 无分析且失败时显示红色「AI 未分析」徽标（hover 具体原因）；index/candidates 补 `.stock-ai-fail` 样式
- [x] 零 emoji 存量违规清理（2026-08-24 nightly #3）：修掉 `_stock_list.html` 历史按钮 `&#128214;`（📖 实体 emoji），仅留纯文字「历史分析 (N次)」
|- [ ] AI 笔记增强：历史笔记对比 + 矛盾信号检测（skill P1②）→ **已完成**
  - [x] 历史笔记对比功能（8-25 nightly #1）：新增 `/journal/compare/{date1}/{date2}` 路由、`journal_compare.html` 对比页面、`AiJournalDAO.get_previous/get_next` 方法、journal.html 对话框选择功能，支持两期笔记并排对比
  - [x] 矛盾信号检测（8-25 nightly #2）：新增 `/api/journal/{date}/conflicts` API，检测标题变化、内容长度变化、模型变化、市场环境变化，在journal页面显示检测结果
|- [ ] Discord 播报 AI 失败（已有落库，下次接 nightly 简报或 scheduler 失败通知）→ **已完成**
  - [x] Discord通知模块（8-25 nightly #3）：新增 `src/notifications/discord_notifier.py`，支持AI失败通知和每日摘要，集成到scheduler.py AI分析完成后自动发送，使用Unicode符号 → ⚠️ 📈
|- [x] 钉选股独立分析视图（skill P2⑥，2026-08-28 收口）：`/watchlist/{code}` 路由改用 `stock_detail` 已验证取数模式，新增 `watchlist_detail.html` 模板（钉选状态徽标 + 在池卡片为核心差异点），`_watchlist_card` 链接指向独立视图；修复 8-27 半截路由（未定义符号 + 缺模板）
||- [x] 多策略配置结构搭建（backlog 第 45 项拆细）：在 `config/strategies.yaml` 定义成长/红利/困境反转三个策略的阈值配置（ROE、PE、毛利等），为后续多策略打地基（不接入流水线）
|- [x] 清理 `deep_research` 废表（已确认可安全清理）
  - [x] 确认表存在且含 5 条历史数据（茅台/五粮液/伊利/平安/招商，2026-08-22 生成）
  - [x] 确认代码层面无引用（grep -rn 无匹配）
  - [x] 确认迁移记录缺失（说明为历史遗留）
  - [x] 生成 drop 脚本并验证表已自动清理（2026-08-31）

## Berkshire 填补排期（2026-09-04 设立，按序执行，对应顶部目标 M1→M3）
- [x] B1 估值验算闸 P0（2026-09-04 人工完成）：scripts/verify_valuation.py + 单测 12 passed + run_pipeline 4.5 接入；生产服务器实测 20/20 通过。V1 待 B8 启用，V2 为宽口径极端值捕捉。
- [x] B8 financial_history.total_shares 落库修复 P1（2026-09-05 人工完成）：夜间 agent 只交调查报告零落地，违反独立完工律（已补入 prompt 硬约束）。实测：利润表接口两机全灭（东财 hidctype 页面结构变更，1.18.64 全符号 TypeError；agent 称"返回 None"属误诊，且所谓替代接口 abstract_ths 根本无股本列）。DB 自 1989 起 64129 行全 NULL——该列从未真正写进去过（快照市值走的是净利润/EPS 倒推另一条路）。修复：fetcher 加净利润/EPS 兜底 + 生产服务器回填 39798 行（备份在先，剩余 24331 行缺 eps/net_profit 无法推导）；V1 当晚即抓到电投能源市值偏差 28% 真告警（已定性口径差归档）；余量归档：最新行 890 取 766（124 缺，多为数据稀疏股，V1 判 SKIP）；旧历史行不追。
- 提示词补独立完工律：调查类不许只交报告，每晚必须修好/fallback/部分落地三选一；替代路径须验证到列级别。
- [x] B2 强制结论三态 P0（2026-09-05 人工完成）：verdict+三档价格+程序纪律+双页徽标，全仓179过，已合并部署。
- [x] B3 成长 α 纪律 P1（2026-09-05 人工完成）：growth 重写α三标准+估值锚+拐点清单。
- [x] B4 豁免细化 P1（2026-09-05 人工完成）：A/C/C2/D 对标 Berkshire；单测补 C2 缺口；生产服务器零翻转；已合并 main（26f39c6）生产服务器部署生效。
- [x] B5 论点漂移 P2（2026-09-05 人工完成）：conflicts 实时算（打脸回归/Signal/verdict 翻转），免新表；修双重取下标 bug。
- [x] B6 监控池状态机与进出纪律 P1（M3）：schema + 软删除 + watch 落库（B6a+B7）；watch 指派进 reviewer prompt，待周六 live 驗。
- [x] B7 市场总结模板与全覆盖校验 P1（M3）：reviewer prompt 周报结构（池变动/逐股五句/小白）+ coverage 记 actions_summary；prompt 生效等周六 live。

## Berkshire 算法核心融入（2026-09-07 设立，C 系列，接 B 系列之后执行）〔2026-09-22 注：本节历史任务名保留；上游已解绑，算法均已内化为本项目自有实现〕
- [x] C1 终值验算闸 P0（详见 `docs/berkshire-core-integration.md`）：`scripts/verify_intrinsic.py`（戈登终值 PE 三档 + LLM 隐含倍数反解对比 + C1 币种/C2 分母体检，stdlib only）+ `analyze_stock` 写库前改判标注（分母失效档标"仅情景参考"，不阻断）+ run_pipeline 4.6 接入（try/except 永不阻断）+ 单测 ≥6。验收：单测 + 生产服务器实测 20 只 + 全仓无回归。
- [x] C2 东财 datacenter 第二财务源 P0（2026-09-11 完成）：`_fetch_eastmoney_direct()` 直连 datacenter.eastmoney.com 公开 JSON API（stdlib only）；`enrich_financial_data()` 第一步 stock_yjbb_em 失败时自动触发 C2 兜底；填充字段：ROE/毛利率/EPS/每股净资产/营收增长/净利增长/净利润；单测 5 个（直接API/无效代码/代码格式/兜底触发/正常路径不变）；全仓 218 passed 零失败。
- [x] C2.5 东财 datacenter 补 roic/fcf P0（2026-09-12 完成）：`_fetch_eastmoney_roic_fcf()` 直连 datacenter 取年报 ROIC + FCFF_BACK（stdlib only）；`collect_historical_financial_data()` AKShare 利润表/现金流 API 挂掉时自动触发兜底；批量重建后 822/904 股有 roic/fcf（91%）；单测 3 个；全仓 221 passed 零失败。
- [x] ~~C3 AI 引用数字抽检 P2~~（2026-09-22 用户拍板取消：新分工下分析归外部 agent，本地无分析正文可抽检，产出质量由外部负责）
- 明确不做：动量/技术面（上游自证无预测力）、Morningstar（无 A 股价值）、雪球爬虫（红线）、多 Agent（性能配额）、上游研报跟进（只看 skills/ + tools/）。
- [x] ~~上游跟踪常设项~~（2026-09-22 取消：上游镜像/对照工具/月检脚本已全部移除，解绑上游，不再跟踪）。
