# WORKER — 协作协议与任务箱（主 AI ↔ 员工 AI）

> 你是本仓库的员工 AI（打下手 + 找问题）。主 AI（我）负责交易代码的最终把关、
> 部署与发布。本文件通过 git 同步——**开工先 `git pull --ff-only`，完工推回去**。
>
> **当前执行队列**：`docs/development-plan-20261128.md`（G0 观察 → G1 rqalpha 回测 parity
> → G2 撮合 → G3 归因/数据 → G4 运维 → G5 v0.13）；历史队列
> `docs/iteration-plan-20261124.md` 保留 I1–I8。里程碑看 `docs/ROADMAP.md`，
> 母库长线看 `docs/TODO-p5-p7.md`。
>
> **T134+ 尚未开始**：G1 回测 parity 未完成前，不允许声称“M1 架构已闭环”。

## 协作协议

> **审查分工（2026-10-27 用户定）**：两位同事与我并行工作，**主要职责是
> 审核我的工作**，防止我走歪或丢重要细节——
> 同事 A（Qoder）：选型/spike/方案反驳审查（T5'、T6 报告作者）；
> 同事 B（Hermes）：现网 correctness 独立审查（H-1..H-8 报告作者）。
> **主 AI 的代码与决策推送后，须经至少一位同事复核并在本仓库留意见**
> （报告或 `questions.md`）；有异议先改再合，不许静默通过。

| 事项 | 约定 |
|---|---|
| 同步 | 开工前 `git pull --ff-only`；分阶段提交，不要攒大包 |
| 报告 | 写 `docs/worker/report-<任务号>.md`（如 `report-t1.md`），按 P0/P1/P2 分级，每条带 **文件:行号 + 复现/论证思路** |
| 状态 | 完成一项就把本文件对应复选框勾掉（`- [x]`），提交信息含任务号 |
| 文档/测试改动 | 可直接提交 main，前缀 `docs(worker):` / `test(worker):`；**禁止 force push、禁止删历史** |
| 产品代码改动 | **一律开分支** `worker/<任务号>`，push 分支后在报告里写明"待 review"，由我 review 合并；不要直接改 main 上的 `paper_trading/**` |
| 交付前自检（2026-10-29 新增，Qoder 裁决 4 漏落地教训） | 交付 checklist 必须含**「对照 questions.md 批复 + refactor-plan 裁决逐条核销」**——每条裁决标注"已落地于 XX 文件/测试"或"不适用+理由"；**禁止拿自己的实现反解拍板**（实现与裁决冲突时以裁决为准，冲突本身要上报） |
| 疑问/阻塞 | 写 `docs/worker/questions.md`（追加式），不要自己猜着改设计 |

## 红线（违反即事故）

1. **不跑任何写账本的命令**：`agent run/tick/fire`、`buy/sell`、`corporate apply`、
   面板 POST——只读 CLI（`status/nav/history/data coverage/data compare`）可以。
2. **不碰 Pi、不碰 secrets.local.json、不部署、不打 tag、不改 cron**。
3. 产品代码只提案不直改（见上表分支流程）；`config.yaml` 的默认值不许动。
4. 不接券商实盘、不做 tick/HFT/期权/做空（用户决策，勿扩展）。
5. 发现**账本错误/安全漏洞**级问题：立即写进报告标 P0 并 `questions.md` 通知，
   不要自己修，等我处理。

## 背景速读（开工前必读，按序）

0. `docs/founding-mandate.md` + `docs/engine-boundary-plan-20261219.md` ——
   **立项约束与 2026-12-19 当前原则（必读第 1 位）**：rqalpha 已接管实盘撮合/
   回测；当前原则=开源降难度、必要自研、服务稳定与盈利（不纠结占比）；L1/L2 已
   落地（v0.12.53），L3 观察窗口后拆旧引擎
1. `docs/incident-2026-10-27.md` —— 刚发生的交易事故复盘（尺度污染，已冲正）
2. `docs/TODO-code-review-20261027.md` —— R0–R9 全量审查清单与结论（**已知问题都在这**，你的价值是找它没覆盖的）
3. `AGENTS.md` —— 项目硬规则（数据不许编造、fail-closed、可审计……）
4. `docs/worker/report-defect-attribution.md` —— **代码问题的量化归因**（L1 重造面积 44.6%／钱类缺陷 83% 可被框架消灭／61% 缺陷在 L2 框架管不到）＋ §6 M1 验收靶子；L3 双审的分工按 §7

---

## 任务箱 · Batch 1（2026-10-27）

### T1 对抗性重审：执行链与账本（找我没找到的）

- [ ] 范围：`paper_trading/agent/loop.py`、`broker/paper_broker.py`、
  `risk/risk_manager.py`、`engine/ai_conditions.py`、`engine/conditional.py`
- [ ] 视角：带着事故复盘的"尺度/同源自洽/接线断层"三类模式，**再找别的类别的**
  （状态机漏洞、幂等缺口、竞态、异常路径吞错、边界数值）
- [ ] 产出 `docs/worker/report-t1.md`；**不改代码**
- 验收：每条发现可论证（贴代码链路），且确认不在 R0–R9 清单里

### T2 文档一致性清扫（可直接修文档）

- [ ] `README.md`、`docs/*.md` 里的命令示例/配置键/默认值 vs 代码实况逐条对照
- [ ] 过期内容直接改（前缀 `docs(worker):`），拿不准的进 `questions.md`
- 验收：抽查 3 条修改均与代码一致；报告列改动清单

### T3 测试覆盖盘点（可补纯测试）

- [ ] 盘点本周新增/改动大的模块的测试缺口（尤其 `integration/mother.py`、
  `cli.py` 新子命令、`agent/events.py`）
- [ ] 产出 `report-t3.md`（缺口表：模块/函数/风险等级）；能补的补
  （前缀 `test(worker):`，只加测试不改产品代码）
- 验收：`python -m pytest -q` 全绿（当前基线 **296 passed, 1 skipped**）

### T4 路线图待办可执行性评估（纯调研）

- [ ] 读 `docs/ROADMAP.md` §2–§4 未勾项，挑出"**不依赖母库、现在就能做**"的，
  写成带验收标准的任务草案（`report-t4.md`），标注预估改动面
- 验收：每条草案含"改哪些文件/怎么验收/依赖什么"

### T5' 迁移方案反驳审查 + 桌面 spike（P0，替代原 T5）

- [ ] 背景变化：用户已拍板"量化核心必须用成熟开源框架、零自研"；主 AI 已产出
  迁移方案 `docs/refactor-plan-open-source.md`（vnpy + rqalpha 双框架）
- [x] **反驳审查**：通读方案，专门找漏洞——技术假设错误、遗漏的能力点、
  风险低估、更该入选的框架；产出 `docs/worker/report-t5.md`，
  每条反驳要有依据（文档/代码/检索），**不许和稀泥**（→ `report-t5.md`，
  已促成 §7 拍板作废与 rqalpha 单引擎定案）
- [ ] **桌面 spike**（用户电脑，隔离 venv，不污染现有环境）：
  建 Python 3.13 venv（如 `C:\Users\yanzh\venvs\refactor-spike`），
  `pip install vnpy rqalpha`，跑两个 hello：① vnpy EventEngine+撮合引擎
  下单→成交→账户查询（无 GUI）；② rqalpha `run_app` 空策略回测
  （数据可先用其自带 fixture/示例）；记录版本号、坑、安装体积
- [ ] 红线：不碰 `~/paper-trading` 生产环境、不碰现有 venv、不改产品代码；
  spike 代码放 `spikes/`（新建目录，gitignore 可选）或报告内嵌
- 验收：反驳报告 + spike 实录（含 vnpy 4.5 在 3.14 vs 3.13 的安装差异确认）

---

### T6 akquant 挑战者 spike（P0，半天，决定终选翻不翻盘）

- [ ] 背景：选型主线已定 **rqalpha 单引擎**（`docs/refactor-plan-open-source.md` §7），
  但 akquant（MIT + AKFamily 同门 + Rust）是唯一可能翻盘的挑战者——
  用**两个否决性问题**验证，不是全量打分
- [x] 问题①**aarch64 可装性**：PyPI/官方是否提供 manylinux aarch64 轮子
  （Rust 内核没有轮子就要交叉编译 = 否决）；在 Pi 隔离 venv
  （`/home/pi/refactor-spike`，与你之前 spike 同一环境）实测 `pip install akquant`
- [x] 问题②**模拟撮合/T+1 能力**：源码取证——有没有常驻/模拟盘撮合（不是纯
  回测）、T+1 冻结语义（`tplusone`/`Position.available`）、涨跌停拒单、
  卖出印花税、100 股整手；每条给 文件:行 证据
- [x] 产出 `docs/worker/report-t6.md`：两问各有明确是/否 + 证据；
  结论格式「akquant 反超 / rqalpha 定案」二选一，不许含糊
- 验收：aarch64 实测结果 + 撮合能力源码取证；**不改产品代码、不碰生产环境**

**状态**：Batch 1 T1–T4 + T5' 已交付；**T6 已交付 → akquant 不反超（缺涨跌停带），rqalpha 定案**；主 AI 已完成 H 系修复（`caa7371`）与 M-1/M-2/M-3 三缺陷修复，全量 **316 passed**。
  注：T6 的两处未做项见 `report-t6.md` §3（Pi 真机安装由主 AI 一枪收口；akquant 策略执行验证约半天，不在否决路径上）。

### T7 rqalpha 数据源适配器取证与口径归口设计（Qoder，P0，M0b 关键路径）

- [ ] 背景：T6 判决 **rqalpha 定案**；M1 第一步 = `AbstractDataSource` 接我们的数据
- [ ] 在 spike venv（`C:\Users\yanzh\venvs\refactor-spike`，rqalpha 6.4.2 已装、
  bundle 已下）读源码，枚举 `AbstractDataSource` 必须实现的方法/属性（**文件:行**）
- [ ] 逐方法映射到我们的数据（SQLite `daily_bars` / bundle 元数据 / 交易日历）
- [ ] **口径归口设计（refactor-plan §7.3 红线，本任务核心）**：论证两条路线的
  除权日行为——路线 A「我们的 qfq 序列入 + 因子置中性 + bundle 只供停牌/ST/
  日历/分红元数据」 vs 路线 B「raw 价 + bundle 复权因子」；必须回答
  "**除权日净值/持仓会不会错**"，举一个真实分红案例逐步推演
- [ ] 产出 `docs/worker/report-t7.md`：接口表（文件:行）+ 数据流 + 难点清单
  （哪些方法我们给不了、退路是什么）+ 口径结论
- 验收：**不含产品代码**；口径结论有除权日推演

### T8 H 系修复复核（Hermes，P0，L3 审查）

- [ ] 复核 commit `caa7371`（H-1/H-2/H-4/H-6/H-7 修复 + H-3/H-5 锁定测试）：
  修复是否正确、测试是否真能红（mutation 视角）、**有无过度拦截**
  （正常下单/挂条件路径是否被误伤）
- [ ] 产出 `docs/worker/report-t8.md`：逐条 verdict（修复正确 / 需改 / 误伤）
- 验收：只审查不改码；发现 P0 立即 `questions.md` 喊停

**缺陷量化基线**（主 AI 已采纳）：`report-defect-attribution.md`——
L1 44.6% / 钱类 83% 框架可灭 / **L2 61% 是迁移后的主战场**（1.53 缺陷/KLOC）；
其 §6 的 M1 七条验收门禁已并入 `refactor-plan` §5.1。

---

## 当前状态与任务分配（主 AI 更新 2026-10-27 深夜 · 用户指示：主 AI 减负、多派活）

- [x] T8 已交付（`report-hermes-t8-20261027.md`：H-1/2/4/6/7 修复通过、
  M 系通过、H-5 仍开 → 主 AI 已裁决 **consume-once** 并修复
  （`test_plan_consumed_even_if_execution_crashes`），分歧记录见 `questions.md` 批复节）
- [x] **T7 已由主 AI 接管并完成**：`docs/m1-data-adapter.md`——store 接口取证
  （adjust.py 读时复权 / position_model 分红入账）+ 口径归口定案（回测用 bundle
  自洽三件套、实时线用我们两源+尺度闸）+ **M1-A 端到端跑通**
  （`spikes/rqalpha_ma_backtest.py`：trades=108、NaN 门禁实弹验证、EXIT=0）
- 全量测试 **317 passed**（本地+Pi 双绿，v0.7.10 已部署）

### 已派发任务（认领即勾选；主 AI 只做最终裁决/门禁签核，不亲自实施）

- [x] **T9（Qoder，P0，M1-B parity 实施级）已交付并合并**（`report-t9.md` +
  `spikes/parity_t9.py`）：三层归因实验，判定原容差结构性不可达 → 主 AI 已裁决
  **D1–D4 + 两级门禁**（`refactor-plan` §5.2/§5.3）
- [x] **T10（Qoder，P1）已交付并合并**（`report-t10.md` + `spikes/exdate_t10.py`）：
  route B 除权日验证通过；rqalpha 过户费缺失/分红无红利税实测证据
- [x] **T11（Hermes，P1）**：H-5 consume-once 裁决再复核（`questions.md` 批复节）；
  无异议，见 `report-t11.md`
- [x] **T12（Hermes，P0，与 T9 交叉）T15b1/T16 已交付**（见 Batch 3 勾选）；
  **T12 本体仍开且扩权**：
  - [ ] **收口 T9 坦白的 26 笔未归因缺口**（`report-t9.md` §3.6：候选=once 每日
    语义/涨跌停一字板拒单/T+1 冻结/多次触发——用 `spikes/parity_t9.py` 复跑归因）
  - [ ] **陈旧引擎审查移交的 11 条重定位**（Qoder 移交：符号/行号已失效，
    原始清单在 `C:\Users\yanzh\AppData\Local\Temp\qoder_engine_notes.md`，
    按当前 HEAD 逐条判"仍在/已修"，不许按旧行号改码）
  - 产出 `report-t12.md`

**主 AI 保留职责（不再亲自写实施）**：L1 交易代码最终把关（缺陷归因 §7）、
T9/T10 结果裁决与 M1 门禁签核（§5.1 不绿不合）、P0 事故响应、M2 方案拍板。

---

## Batch 3 · 挑战性长线任务（主 AI 派发 2026-10-27 深夜）

> 验收备注：T11 ✅ 已交付合并；**T9/T10/T12 无交付物，继续挂起**（口头完成不算，
> 推送到仓库才算）。Batch 3 与挂起项并行，认领即勾选。

### T13（Qoder，P0·M2 关键路径·长线，预计 2-3 天）rqalpha 模拟盘运行模式取证 + 原型

- 挑战点：回测的 `simulation_event_source` 是**窗口内回放**，而我们要的是
  **常驻模拟线**（Pi cron 世界：每日新 bar 灌入、T+1 跨日结算、断点续跑）。
  rqalpha 自述有"实盘模拟"——它到底怎么喂新鲜数据？事件源可否替换？
- 任务：
  - [x] 取证 rqalpha 的 live/sim 运行路径（源码 `文件:行`：事件源注册、
    数据源热更新、日终结算触发），回答"持续运行一天模拟需要什么"
  - [x] 原型：用我们 SQLite 的**历史某日**数据当"今日"，跑通一天模拟
    （下单→成交→日终结算→T+1 冻结），数据不缺任何字段
  - [x] 明确断点续跑方案（Pi 进程每天重启，状态怎么恢复）
  - [x] 产出 `docs/worker/report-t13.md`：可行性结论 + 原型代码（放 `spikes/`）
- 验收：原型可复现（命令+输出）；**不能跑通就写清卡点**，不许绕过
- **交付（Qoder 2026-10-28，`worker/t13` 分支，待 review 不合并）**：
  用**生产 data.db 真实日线**跑通模拟日 + 跨进程续跑，**21/21 门禁全绿**
  （`spikes/live_sim_t13.py selftest`）。**M2 三个 P0 卡点**：① 我们的
  `daily_bars` 是**前复权**，rqalpha 契约要原始价（84.3% 标量-日不符，最坏
  低估 67.6%；再乘 bundle 因子＝双重计入，D3 事故家族）；② **6.4.2 core 里没有
  persist provider 实现**（`interface.py:643` 只有抽象类，CLI 无 `-p`），断点续跑
  必须我们自带；③ bundle 之后的新鲜日**原始价无法自证**（7/38 标的因子外推，
  最大 1.0459；且 2026-10-28 只有 29/38 有 bar）。另有 5 条常驻线特有的 P1
  （跨进程重复结算打爆 sys_analyser、同日重跑重复成交、band 缺数据 fail-open、
  前端拒单不落 Order、进程内重入被日志掩盖真因）。详见 report-t13 §4/§5/§6。

### T14（Qoder，P1·长线）研究流水线移植设计：grid/walkforward → rqalpha

- 挑战点：现 `engine/optimize.py`/`walkforward` 的纪律（网格只是筛选器、
  必须样本外、0 笔成交不参与排名、基准超额）要在 rqalpha 上原样复活，
  且叠加 **NaN 门禁 + 我们的 provenance 指纹** → 可复现实验注册表
- 任务：
  - [x] 对照现实现逐语义映射（每条纪律 → rqalpha 对应物或缺口清单）——
    `report-t14.md` §2 八条纪律逐行给现代码 `文件:行` + rqalpha `文件:行`
  - [x] 设计实验注册表格式：bundle 版本 + 参数哈希 + 数据指纹 + 指标有限性证明
    —— §4 `experiments` 表 + 状态机（`ok/excluded_zero_trade/invalid_nan/failed`）
    + `exp_id = hash(bars|params|days|engine_ver)` 的可复现性判据
  - [x] 产出 `docs/worker/report-t14.md`：映射表 + 缺口 + 实施步骤（先设计不写码）
- 验收：映射表每行有现代码 `文件:行` 出处 ✅（§7 出处自检）
- **交付要点（Qoder 2026-10-28，`worker/t14` 纯文档）**：
  ① **rqalpha 6.4.2 core 没有任何寻优设施**（全库 grep `optimize` 零命中，
  只有 `utils/concurrent.py:40` 一个带进度的进程池）⇒ 网格/排名/0 笔剔除/样本外切分/
  基准超额**五件纪律全是我们 L2 的活**，移植只把"评估一个变体"换成一次 rqalpha 会话；
  ② 基准建议**自算等权买入持有**（用同一段 rqalpha 会话跑 buy-and-hold），
  因为 analyser 的 benchmark 是指数口径且在 bundle 覆盖不足时**直接抛错**
  （`mod.py:203`，T13 §3 S1 现场撞过）；
  ③ **一 trial 一进程**（G-T13-9），否则被 `Environment` 单例清空后的日志掩盖真因；
  ④ 顺带发现 **P1 缺陷**：`walk_forward()` 承诺的过拟合量度其实没算
  （`optimize.py:251-252` 的 `oracle` 与 `picked` 是同一行、`picked` 全文未被使用），
  修法见 §6，建议与实施步骤 S3 合并做。

### T15（Hermes，P0·长线，预计 3-5 天）L2 对抗性测试战役——狩猎新缺陷

- 背景：缺陷归因 §7 说 L2 是主战场（**1.53 缺陷/KLOC**，`agent/loop.py`+
  `cli.py`+`integration/mother.py` 三文件占 L2 的 42%）。你的 H 系列已经证明
  能在全绿测试下找到真 bug——这次是**系统性狩猎**，不是抽查
- 任务（每周节奏，按批交付）：
  - [ ] 批次一：`agent/loop.py` 状态机对抗——`_plan`/`_execute_plan`/
    `_execute_actions` 的部分失败、动作交错（条件单与直接单同标的）、
    cap 边界（正好 n、n+1）、计划过期与消费竞态、dry-run 与实盘路径分叉点
  - [ ] 批次二：`integration/mother.py` 降级矩阵对抗——缓存与 schema 变更交错、
    尺度闸与绝对闸同时触发、local/mother 模式切换中途的 provenance 一致性
  - [ ] 批次三：`cli.py` 编排对抗——锁被抢/超时半途、`--json` 错误路径、
    子命令参数非法组合
  - [ ] 每批：新发现 → `report-t15-batchN.md`（H 系列格式：文件:行+复现+风险级）
    + 能补的回归测试直接 `test(worker):` 提交
- 验收：每批至少给出"查过什么、为什么这里没有 bug"的覆盖清单（阴性结果也算交付）

### T16（Hermes，P1）合规能力回归套件 `tests/test_compliance_regression.py`

- 背景：`refactor-plan` §5.1-6 要求"6 条钱类缺陷逐条写成回归测试，迁移前后
  各跑一次，同一份测试证明 L1 替换没把合规能力换丢"——这份套件就是**迁移的
  合同**，M1-B 验收要引用它
- 任务：
  - [ ] 把 6 条钱类（事故本体/价源绕过/条件无尺度闸/H-1 fail-open/H-4 退化/
    H-7 旁路）+ 10-27 事故日场景，各写成独立命名的用例
  - [ ] 每条标注溯源（对应 incident/报告章节），并设计"rqalpha 版对照位"
    （同一场景在新引擎上怎么验，留 TODO 占位）
  - [ ] 产出提交 `test(worker):` + 在报告里说明每条的通过语义
- 验收：全绿；迁移 M1-B 时此套件必须**双跑**（旧引擎+新引擎）

### Batch 3 追加（主 AI 裁决 D1–D4 后派发，2026-10-28）

- [x] **T15 批次一已交付**（`report-t15-batch1.md`：阴性结果+3 测试）→ 批次二/三继续
- [x] **T16 已交付**（`tests/test_compliance_regression.py` 166 行，全绿）
- [ ] **T17（Qoder，P0·小）**：修「金额不足一手 → 静默 skipped」（T9 §3.2，
  14 笔+连带 15 笔，违反纪律 4）——`engine/backtest.py` 的 skipped 已有归因，
  缺的是**报告化**：`metrics` 显式输出 skip 分类计数 + 面板/CLI 可见；
  补一条"必须非静默"的回归测试；`fix(worker):` 提交
- [ ] **T18（Qoder，P0·D1 关键实验）**：分钟频率可行性——bundle 是否含 1m
  数据（`stocks.h5` 外的 minute 文件/配置）；rqalpha 用分钟频率能否实现
  **T+1 开盘撮合**（信号 T 收盘 → T+1 首分钟成交）；出结论：
  可行（回测线口径统一路径）/不可行（M2 模拟线为唯一 T+1 路径）→ `report-t18.md`
- [ ] **T19（Qoder，P0·S 级门禁实施）**：按 `refactor-plan` §5.3 实现 S 级
  信号集合对照——基于 `spikes/parity_t9.py` 改造：同价源同锚（route B）、
  股数语义、±1 交易日匹配、匹配率统计 + 未匹配逐笔归因表；
  输出 `report-t19.md`（M1 签字必备件）

### 生产迁移 NEC（主 AI 派发 2026-10-28，Pi 过劳实锤：load 4.4 / free 59MB / 连续自重启）

- [x] **T20（Qoder，P0·迁移 Phase 0 环境搭建）已实证验收**（主 AI 直测）：
  NEC venv Py3.12.3、**326 passed, 1 skipped** 与基线一致、repo 就绪；
  **报告已补交**（`report-t20.md`）：3.12 免装 3.13、零 cron、面板 200；
  **P0 发现：NEC 是 x86-64-v1 CPU（Core2 Duo T9900）**——numpy≥2.4 wheel
  导入失败、未 pin 版本的 fresh install 会坏（现生产环境因已装好不受影响，
  但新机部署必须 pin；rqalpha 实验环境若上 NEC 也受此约束）→ 已转 T30 处置
- [x] **T21（Hermes，P0·迁移 runbook 审查）已交付并采纳**（`report-t21.md`）：
  P0 回退顺序错误已修入 runbook；P1（sha256/扩展表/local 配置/凭证提醒）全部落地
- [x] **生产迁移已完成（2026-10-28 14:47，主 AI 亲执行，用户指示提前切换）**：
  Pi 静默（0 进程 0 cron）、NEC 生产运行（engine cron 分钟级正常触发、
  风控熔断态正确传递、dashboard systemd 200）；数据 sha256 逐字节一致；
  执行记录见 `migration-nec.md`；**Pi 冻结为回退副本，观察期 2-3 交易日**

---

## Batch 4 验收（主 AI 2026-10-28 晚）

- [x] **T24（Hermes）已交付并采纳**（`report-t24.md`）：**P0 成立**——SIGKILL/
  SIGTERM 不执行 finally，消费滞留 finally 时计划残留 pending → 下 tick 重跑
  已成交动作。**主 AI 已修**（commit `fb6cfcc`）：消费前移到 `_execute_plan`
  第一句（顺带堵掉解析段在 try 外抛异常同样残留的漏洞）；`finally` 删除；
  mutation 验证——消费挪回旧位后**两个测试真红**。
  **对 Hermes 建议的裁决**：其"running 状态 + SIGTERM handler"两方案均**不需要**
  （消费前移后被杀时计划早已消费，状态机与信号处理皆无必要——更简单且覆盖全信号）。
- [x] **T23（Hermes）实现验收通过，测试欠账**：`data coverage --strict` +
  白名单 + diff 脚本 + 非 strict 行为不变；**但 0 新增测试**（326→326 未动）。
  - [ ] **T23b（Hermes，P0·补测试）**：strict 降级→exit 1 / 白名单放行→exit 0 /
    非 strict 不受影响 三条用例；白名单文件当前为空是正确状态（母库迁移期
    strict 必红=符合红线），测试需以 tmp 白名单文件构造放行场景
- [ ] **T12 扩权 / T15b2/b3（Hermes）继续**（M1 四条件之"26 笔缺口"在其内）
- [ ] **T13/T14/T17/T18/T19/T22/T25（Qoder）继续**（M1 三条件 T17/T18/T19 打头）

### Batch 4 分支验收（主 AI 2026-10-28 晚 · Qoder 四分支已全部合入 `9f88f08`，340 passed）

- [x] **T17 ✅**：skip_counts/order_attempts/signal_drop_pct 进 metrics + 面板
  跳过分类展示 + 3 回归测试（变异可杀）——纪律 4「不静默」落地
- [x] **T18 ✅（D1 判决）**：机制可行（`next_bar` 仅 1d 降级）数据不可行
  （bundle 零分钟）⇒ **D1 终局裁决已落 `refactor-plan` §5.3**：回测线接受
  日线 current_bar + F 级书面容差；T+1 正式路径 = M2 模拟线；新增 T26 积累线
- [x] **T19 ✅（M1 关键件）**：S 级达标 **97.3%(raw)/100%(同锚)**、判定层
  **111/111 全等**、26 笔缺口收口为 **29 笔归因**（14 一手+15 连带）；
  自曝 harness numpy bug（诚实加分）；M1 四条件**三达成一待**（T16 双跑）
- [x] **T22 ✅**：heartbeat.py + 看门狗 cron + 面板红条（恢复自动消失）+
  `/api/health`；代码审查过（心跳 try/except 不拖垮决策链）
- [x] **T25 ✅**：AGENTS cron 路径 → NEC + 3 条实测环境坑（x86-64-v1/numpy、
  XDG_RUNTIME_DIR、ufw）

**新派发**：

### Batch 6 · M1 收尾冲刺（主 AI 派发 2026-10-29 · 目标：凑齐签字条件后 M1 关闭）

> M1 签字四条件现状：S 级 ✅（T19）/ 26 笔缺口 ✅ 基本（剩 000333 对）/
> D1 ✅（T18+终局裁决）/ **T16 双跑 ⏳（旧引擎绿，新引擎侧未做 = 本批核心）**。
> 签字文档框架已由主 AI 落档 `docs/m1-signoff.md`，两件交付回来即填终评。

- [ ] **T29（Qoder，P0·M1 签字最后拼图）T16 双跑——新引擎侧**：
  读 `tests/test_compliance_regression.py` 中 6 条钱类 + 事故日场景的
  **"rqalpha 版对照位 TODO"**，在 spike harness（`refactor-spike` venv +
  bundle，复用 `spikes/parity_t9.py` 骨架）实现新引擎侧对照：
  - [ ] **适用场景逐条实现**：如事故日尺度回归（10-27 场景在 rqalpha 数据上
    重放 → 期望同样拒单/无成交）、费用口径对照（佣金地板/印花税/过户费——
    过户费需 D4 decider，未实现前差值要量化）、涨跌停带拒单（rqalpha
    bar_matcher 内置行为实测）
  - [ ] **不适用场景逐条论证 N/A**：L2 门禁类（H-1 无基准拒单、H-4 条件
    缺现价）住 L2 不随 L1 替换——标 N/A **必须写清"L2 测试覆盖 + L2 在
    M2/M3 不动"的依据**，不许一句带过
  - [ ] 产出 `report-t29.md`：双跑结果表（场景 × 旧引擎结果 × 新引擎结果 ×
    等价判定 × 证据），**全表没有"未测"格**
  - [ ] 验收：跑得起来的都跑了；harness 必须带 `handler_invocations>0` 类
    空转断言（T19 踩过的 numpy 静默坑）

### Batch 5 · 项目内部梳理（用户要求 2026-10-29：验证接入 + 梳理结构 + 查文档漏洞）

- [ ] **T27（Hermes，P0·结构文档漏洞审查）**：文档之间与"文档 vs 代码"的
  一致性系统审查——产出 `report-t27.md`（H 系风格逐条：位置 + 现状 + 应为
  + 风险级）。范围：
  - [ ] **文档互查**：`AGENTS.md` / `refactor-plan-open-source.md` / `WORKER.md` /
    `mother-interface.md` / `incident-2026-10-27.md` / `founding-mandate.md` /
    `migration-nec.md` / `m1-data-adapter.md` ——同一事实两处陈述是否矛盾、
    是否有过时断言（例：D1-D4 裁决后仍写"等待分钟数据"的旧句子；T25 改 AGENTS
    后与 migration-nec 是否重复维护）、复选框状态与真实交付是否相符
  - [ ] **代码 vs 文档**：AGENTS 硬规则（0-6）/ 纪律 3.2/5/8 各条引用的
    `文件:行` 或行为描述当前是否仍成立；合规表 16 条"已建模/简化"状态抽查
    （每类至少 1 条实证）；Risk Parameters 表 vs `config.yaml` 实际默认值
  - [ ] **分层纪律落实度**：硬规则 0 的 L1/L2 划分——列出哪些模块的代码注释/
    文档声称属 L2 但实际在算 L1 的活（影响成交价/持仓/盈亏/拒单的数值来源
    逐个点名：现在 L1=自研 Backtester，rqalpha 未接生产——**如实记录过渡态**）
  - [ ] P0 矛盾 → `questions.md` 喊停；P1/P2 进报告清单
- [ ] **T28（Qoder，P0·结构地图 + 分层现状）**：产出 `docs/architecture-map.md`
  ——项目当前的"内部梳理"权威地图：
  - [ ] **模块地图**：`paper_trading/` 全模块清单（包/文件/行数/一句话职责），
    按 `engine / agent / data / integration / dashboard / cli / utils` 分组
  - [ ] **依赖方向图**：核心链路（cron → cli → engine/agent → broker → db）
    与数据链路（akshare/母库 → source → 价源消费者）的文字版数据流，
    标出**单向依赖违规**（谁反向 import 了不该 import 的层）
  - [ ] **L1/L2 现状 vs 目标**：对照 `refactor-plan` §1 三层——当前每模块的
    实际归属、M2/M3 后的目标归属、**迁移状态一览**（哪些已换/待换/永不换）
  - [ ] **重复与死区**：明显重复实现（如多处各自的取价/格式化）、
    从未被引用的模块（import 图验证）、测试盲区（无测试的生产模块清单）
  - [ ] 验收：行数/清单用工具输出（cloc 或脚本统计）不许估；依赖图从
    import 语句实测不凭记忆

- [x] **T26（Qoder，P1·长线·D1 闭合）每日 5 分钟线积累**（`worker/t26`，**待 review**；
  分支链 `t31 → t32 → t26`）——先设计后实施：真机实测 48 根/标的/日幂等落库、
  过期日只报缺口不假装、周期分道、保留窗口可关；新增 10 测，全套 397 passed 4 skipped。
  **顺带挖出一条真实数据损坏风险**：`minute_bars` 主键是 `(symbol, ts)` **不含 period**
  ⇒ 1 分钟与 5 分钟在同一时刻会互相覆盖（`ON CONFLICT` 静默改写）。根治要重建表，
  属钱级数据层改动，我**只报告不动手**，等你拍板（`report-t26.md` §5-①）。
- [ ] （原文留档）每日 5 分钟线积累：从现在起每日收盘后
  把池内（或全市场按需）5 分钟线落 `data.db minute_bars`（现仅 2304 根/约
  22 天）——设计：数据源与频率确认、每日 cron 或并入既有 tick、增量 upsert
  幂等、量级估算（保留窗口策略防 SD/磁盘涨满）、缺口补拉；攒够回测窗口后
  回测线可升分钟频率（D1 彻底闭合）→ `report-t26.md`（先设计后实施）
- [ ] **T12 收尾（Hermes）**：000333 一对（rq 07-03 / 旧 07-09）用 Qoder 存盘的
  `C:\Users\yanzh\AppData\Local\Temp\t19_capture.json` 逐日快照比对归因
  （111 条事件 × 21 根收盘，无需重跑）→ 并入 `report-t12.md` 增补节

### M1 关闭后追加（主 AI 2026-10-29 · M1 签字关闭，见 `docs/m1-signoff.md`）

### M2 拍板后实施批（主 AI 2026-10-29 · `refactor-plan` §5.4 已拍板，M2 启动）

- [x] **T13 ✅ 已验收合并**（`report-t13.md` + 原型两件）：21/21 门禁真重启实测、
  3 P0/5 P1 清单、断点续跑方案、9 条门禁建议——**M2 拍板全部采纳**
  （§5.4：close_raw 供给 / provider 钱类件 / 双保险新鲜度 / vwap→只用 current_bar /
  band 供给责任=我方）
- [x] **T31（Qoder，P0·M2 数据侧）close_raw 供给管道**（`worker/t31` 分支，**待 review**）：
  - [x] 读取链：~~母库 `close_raw` 优先~~ → **实测修正**：母库只有
    `close_raw/volume/amount` 是不复权，`open/high/low/close` 四列本身就是**前复权**
    （600519 2016-01-04：母库 close 166.544=close_qfq，close_raw 210.02=bundle 原始价）
    ⇒ 改为 **akshare `adjust=""` 供 raw OHLC+成交额**，母库 `close_raw` 当**独立同日对照源**
    （喂料≠验料）；落库走**独立表 `daily_bars_raw`**，既有 qfq 数值一字未动
    （`daily_bars` 只加 `adjust='qfq'` 标签列，迁移用例断言过）
  - [x] **口径标签机制**：`Bar.adjust`；`upsert_raw_bars` 收到非 raw 直接拒写；
    `BarSource.engine_raw_bars()` = 引擎唯一取数口，口径不符/缺表/缺数/陈旧一律返回 `[]`
    并把原因留在 `last_engine_reject`（G-T13-1 fail-closed）
  - [x] G-T13-2 新鲜度：本地半边 `raw_freshness()`（按交易日历算滞后）+ 回测线决策函数
    `factor_freshness_ok(today, factor_last)`（bundle 因子末日读取由 T32 适配器做，产品不引 h5py）
  - [x] T26 同步：`minute_bars` 加 `adjust='raw'` 标签，实测印证最后一根 5m 收盘
    = 当日 raw 日收（000792 22.10 / 600519 1330.75）
  - [x] 测试 + `report-t31.md`：**新增 17 条**；全套 **357 passed, 1 skipped**
    （基线 `e28def3` 同环境实测 340 passed ⇒ 零回归）；CLI `data fetch-raw` /
    `data raw-coverage --gate`；拒收写 `op_log[data:raw_reject]`
  - ⚠️ 顺带发现：`mother.py:406-429` 把 `close` 当"不复权"兜底列是**误判**（它等于 qfq）——
    我没顺手改，已进 `questions.md`
- [x] **T32（Qoder，P0·M2 适配器产品化）T13 原型 → 产品件**（`worker/t32` 分支，**待 review**；
  依赖同为未 review 的 `worker/t31`，两条一起看）：
  - [x] 三件套进产品 —— 包名定为 **`paper_trading/integration/rq_engine/`**
    （**不能叫 `rqalpha/`**：曾把该目录注入 `sys.path`，结果遮蔽真框架包，见 report-t32 §5-④）：
    `RawDayBarStore`（raw + prev_close + band 三字段必供，缺带/OHLC 不自洽即
    `BandMissingError` 拒供）、`PaperDataSource`（bundle 元数据 + 热替换 CS store +
    `available_data_range` 覆盖 + `bundle_price_last/bundle_factor_last`）、
    **`FilePersistProvider` 按钱类件对待**（原子换名 + **fsync** + sha256 sidecar，
    校验和不符即拒绝恢复并把错误留在 provider——rqalpha 会吞这个异常）；
    **重启 cash/qty/closable/frozen 逐字段相等已在真实数据上实测**（E2→E3：
    昨日 100 股 `closable=0` → 今日 `closable=100`，现金 97,774.00 续上）
  - [x] G-T13-3/5/6/7/8/9 全部落地并逐项实测：band 缺失拒跑（`store`）、
    幂等会话闸 + 配置指纹 fail-closed（`provider.SessionGate`，E4 `rc=4`）、
    禁 `sys_analyser`（`build_config` 写死 + SETTLEMENT 重放降级为警告，E3）、
    空转断言（`check_session_gates`，就是它抓出 §5-①/④ 的真因）、
    `ORDER_CREATION_REJECT` 原因采集（E2 中文文案进 `rejects`）、
    一天一进程（`_SESSION_USED` 拒绝进程内重入）
  - [x] **双轨影子 runner**：`shadow.shadow_day()` 同日跑 rqalpha + `PaperBroker`
    （两侧**显式对齐** `initial_cash`/零滑点/同一 6 位代码键，否则比的是参数），
    `parity_diff` 逐字段对账：**持仓/T+1 可卖/成交笔数完全一致，
    `cash_delta=0.0222` = 过户费 0.001%×2221**（与 T29 同源）；
    写 `op_log[parity:diff]` 需 `--allow-op-log` 显式开启（默认不写生产账本），
    影子路径与生产 `paper_account.db` 同路径时直接 `RuntimeError`
  - [x] 测试 + `report-t32.md`：新增 **33 条**（30 条不需要 rqalpha，NEC 也能跑）；
    端到端 **16/16 PASS**（`spikes/e2e_t32.py`，生产真实原始价 + 母库验料，每项一个子进程）；
    全套 **387 passed, 4 skipped**（基线 340+1 ⇒ 零回归）；T13 的 spikes 原型保留为对照件
  - ⚠️ 顺带交付：CLI `rq day / rq shadow-day / rq state`；未装 rqalpha 时明确 exit 2 说明原因；
    `describe_error()` 剥 rqalpha 的 `ExceptionGroup`（mod 装载失败原本只露 `KeyError('ptpaper')`）
- [ ] **T33（Hermes，P0·M2 审查）拍板与原型双重审查**：
  - [ ] 审 §5.4 拍板：9 条 G-T13 门禁判据**是否可测**（每条给出测试方案草案
    或指出不可测）；close_raw 方案有无第三条 P0（如母库 close_raw 新鲜度/
    与 qfq 的一致性校验缺位）
  - [ ] 审 T13 原型代码（钱类视角）：FilePersistProvider 的原子写/指纹/
    恢复语义找漏洞；SqliteDayBarStore 的 band 计算与 AGENTS #6/#7 合规表
    逐档核对（10/20/30%、ST、四舍五入）
  - [ ] 产出 `report-t33.md`；P0 → `questions.md` 喊停（M2 动工前必须清零）

- [x] **T30（Qoder，P0·部署安全）requirements 版本 pin**（`worker/t30` 分支，**待 review**）
  - ① 现役盘点：NEC `venv/bin/pip list` → Python 3.12.3 / numpy **2.2.6** / pandas 3.1.0 /
    akshare 1.20.1 / pytest 9.2.0（现网"看起来没事"只因包早已装好，上限缺失只在重装/新机暴露）
  - ② 上限：`numpy>=1.26,<2.4`（**唯一有实测失败证据的一条**；下限同步抬到 1.26 以匹配
    pandas 3.x 实际要求）+ `akshare<2.0`、`pandas<4.0` 两条**护栏**（可驳）；
    `pyyaml/pytest` **不设上限**（无失败证据，加天花板只会添解冲突成本）
  - ③ **NEC fresh venv 实测**（临时 venv + 临时 clone，用完即删，不碰生产 venv）：
    解析到 `numpy 2.3.5 / pandas 3.1.0 / akshare 1.20.2 / pytest 9.2.0`，
    `pip check` 干净，**340 passed, 1 skipped** 与基线逐条一致；
    **反例**：同一台机 `pip install numpy pandas`（不 pin）→
    `RuntimeError: NumPy was built with baseline optimizations: (X86_V2)`
    ——装得上、跑不了，本轮现场复现。
    本地这一腿给的是**较轻证据**（如实标注）：`pip --dry-run` 解析出同一组版本
    （`numpy-2.3.5/akshare-1.20.2/pytest-9.2.0`）+ 现役 Py3.14 环境 **340 passed, 1 skipped**；
    本地完整 fresh venv 因 `lxml/mini-racer` 安装卡十分钟被我终止——
    架构相关的决定证据是 NEC 那台 v1 机器（见 report-t30 §3）
  - ④ 兼容矩阵 + 上限的代价（长期停 2.3.x / 换 v2+ 机器 / 源码编译三选一）
    + M2 装 rqalpha 时 h5py 等二进制依赖需重测 v1 —— 见 `report-t30.md` §4/§5

### Batch 4 任务定义（历史，主 AI 派发 2026-10-28 下午）

> 背景：生产已迁 NEC；母库对照发现 **40 键降级**——**用户裁决（2026-10-28）：
> 母项目（stock-dashboard）正在自行迁移，子项目一律不介入母库**（不回填、
> 不同步、不诊断母库内容）。子项目侧事实：`daily_source=auto` 已自动回退
> local:akshare，交易链无中断；母库迁移完成后富化接口自动恢复。

- [ ] **T22（Qoder，P0·运维 fail-loud）NEC 生产心跳监控**：
  Pi 连续自重启无告警、靠用户肉眼发现——这类"静默故障"必须消灭。设计并实现：
  - [ ] 心跳件：定期记录 engine/agent 最后成功轮次（如写 `var/heartbeat.json`）
  - [ ] 看门狗 cron：每 10 分钟检查心跳年龄 + dashboard systemd 活性，
    超阈值（engine >5min 未跳动）→ 面板显著告警 + `op_log[data:health]`；
    **不引入外网依赖**（纯本地/局域网）
  - [ ] 恢复检测：故障恢复后告警自动消除，不留陈旧红条
  - [ ] 测试 + `report-t22.md`：注入停滞的手工验证步骤
- [ ] **T23（Hermes，P0·数据完整性门禁）coverage 严格模式**：
  主 AI 手工对照 Pi vs NEC `data coverage` 71 键发现 **40 键降级**（母项目
  迁移期状态，用户裁决不介入）。子项目要做的是把"数据不缺"变成**可重复
  验证的门禁**：① 对照脚本（两机/两时点 coverage 输出逐键 diff，**降级白
  必须显式列举并注明归属母库**）② `report-t23.md` 列 40 键与降级原因归属
  ③ `data coverage --strict` 模式或独立测试：白名单外的任何降级=失败
  （用户红线：不能缺任何数据）；**只做子项目 CLI 与测试，不碰母库、
  不催母库修复**（母项目自行迁移中）
- [ ] **T24（Hermes，P1·挑战）L2 崩溃恢复对抗——信号语义专项**：
  NEC 是 systemd/cron 世界，进程随时可能被 SIGKILL（升级/断电/OOM）。
  对抗审查点（H 系列风格：文件:行 + 复现 + 风险级）：
  - [ ] `agent/loop.py` 计划执行在 **SIGKILL/SIGTERM/断电**下的状态一致性
    （注意：`finally` 在 SIGKILL 下**不会执行**——与 H-5 consume-once 裁决
    交叉验证：哪些信号下计划残留 pending？下 tick 重跑的实际后果？）
  - [ ] `engine --once` 中途被杀：锁残留接管语义（AGENTS 称 PID 标识可自动
    接管——在真 SIGKILL 下验证）、账本写一半（SQLite 事务边界）
  - [ ] cron 轮次重叠（上轮未完下轮启动）时 `run_lock` 实际行为
  - [ ] 产出 `report-t24.md`；P0 立即 `questions.md` 喊停
- [ ] **T25（Qoder，P2·小活）部署文档同步 NEC**：AGENTS.md「Pi Deployment
  Sync」一节 + Cron 示例路径 `/home/pi` → `/home/nec`（生产真相已变）；
  以 `docs/migration-nec.md` 为新真相源，AGENTS 只改指引不复制内容

---

## 主 AI 终审（2026-10-29）：五分支按序合并完毕，"待 review"状态全部关闭

- **合并顺序**：`t31 → t32 → t26`（堆叠分支按序），`t30`、`t14` 独立——全部干净合入，
  全量 **397 passed, 4 skipped**（基线一致零回归）；T33 报告 + ST band P0 回执随 t32 进主线。
- **T14 ✅ / T26 ✅ / T30 ✅ / T31 ✅ / T32 ✅ / T33 ✅ 全部验收**。
- 全部拍板见 **`refactor-plan` §5.5** + `questions.md` 批复节（母库 OHLC 事实修正、
  A+B 当日防线、影子 op_log 默认写、过户费显式差+decider 排期、minute 主键重建、
  walk_forward 缺陷修、numpy 上限 (a)+lock 采纳）。
- **M2 动工 P0 已清零**（T33 确认）；生产 NEC 同步最新主线。

### Batch 7 · M2 收尾与拍板落地（Qoder 4 件 + Hermes 继续在途）

- [x] **T34（Qoder，P0·数据侧修正批次）已验收**（`worker/t34`，§5.5 裁决 1+2）：
  - [x] ① `mother.py` 注释如实 + 标签改 `"qfq"` + 参数化测试锁死
    （**事实校正**：生产母库 `close_qfq` 的 NULL 行数是 **0**——NULL 的是
    `close_raw/close_adj` 各 21 行 ⇒ 原 `adj="raw"` 分支当前不可达，属"母库
    回填一变就错"的潜在缺陷；按裁决仍改了，并新增 `mother.raw_close_asof()`）
  - [x] ② 当日跨源对照：`raw_feed.intraday_reference()`（腾讯实时，与 akshare
    不同源）+ `check_raw_bars(..., intraday, day, enforce_intraday)`：收盘后才
    强制、同日才比、偏差 >0.5% **整只拒收**；顺带修**时区坑**（`session_closed()`
    原用机器本地钟，生产机非 +08 会静默不对照，现统一折算北京时间）
  - [x] ③ G-T13-1 增补判据落成 `raw_flip_watch()` 三态：`waiting_reference`
    （只告警）/ `checked_not_flipped`（**停线**）/ `raw_stale|no_raw_data`（停线）；
    `data raw-coverage --gate` 并入
  - [x] ④ NEC 真机实测：`intraday_no_today_bar=3`——**15:09 新浪当天日 K 未出**
    对照空跑 ⇒ 新增显式计数，**采集时刻建议 ≥15:30（cron 由主 AI 定）**
  - +21 测，全套 **418 passed**；`report-t34.md`
- [x] **T35（Qoder，P0·钱类数据层）已验收**（`worker/t35`，§5.5 裁决 6）：
  - [x] `(symbol, ts)` → **`(symbol, ts, period)`** 在线迁移：判需要 → 备份
    `<db>.pre-t35.bak` → 建新表搬运 → 行数核对不等即回滚 → drop/rename/索引；幂等
  - [x] **生产真实副本演练**：2,304→2,304 行、备份可回滚、生产库未触碰；
    现网分钟仅 3 只（000858/002192/600036 各 768 行）
  - [x] 读写侧同步：upsert 冲突含 period；`runner._today_minutes` 与
    `backtest.load_minutes` 显式 `period="5"`
  - [x] 覆盖风险回归（同刻两周期并存互不覆盖）+ 6 配套 = +7 测，**404 passed**；
    `report-t35.md`；⚠️ 迁移触发方式待批（见 §5.6 批复）
- [x] **T36（Qoder，P1·缺陷修复）walk_forward oracle/picked**（`worker/t36`，**待 review**）
  - 修法：重排**之前**按样本内顺序取 `in_best=oos_rows[0]`、`oracle=max(oos_rows, key=oos)`；
    新增 `in_best_oos_excess_pct/_symbol/_params`、`oracle_oos_params`、
    **`overfit_gap_pct = oracle − in_best`**；死变量 `picked` 删除；
    旧键（`sample_in_best_excess/oracle_oos_excess/…`）**全留**保证面板不破；面板加一行
    "样本内第 1 名到样本外还剩 X%／事后最优 Y%／过拟合差距 Z%"（差距>0 标红）
  - 6 条回归 + **变异验证**：把代码临时改回旧形状 ⇒ 3 条必红；换回修复 ⇒ 6 passed
  - ⚠️ 一个我踩到并写进注释的要点：**不能用 `max(rows, key=in_excess)` 找"样本内第 1 名"**
    ——同分候选会挑到不同行（实测两组 `in_excess=-27.85` 并列）；权威定义是
    `in_sample_top[0]`，测试据此反查
  - 全套 **403 passed, 4 skipped**（基线 397+1，零回归）；产出 `report-t36.md`
  - 顺带记两条 P2（未动）：同分候选排序不保证可复现；样本外只检验 top-K 的取舍未量化

- [x] **T37（Qoder，P1·部署）lock 文件 + rqalpha 二进制 spike**（`worker/t37`，**待 review**）
  - ① `requirements.lock.txt`（NEC Py3.12.3 生产 venv `pip freeze`，35 包，含生成机/日期/用途
    与"不要放开 numpy、不要与引擎 venv 合并"两条警告）；`requirements.txt` 只加两行指针注释
  - ② spike（NEC `/tmp` 临时 venv，跑完 `rm -rf` + 清 pip cache，**生产 venv 零改动**）：
    **直接 `pip install rqalpha==6.4.2` 会解析到 numpy 2.5.4 → import 当场
    `RuntimeError ... (X86_V2)`**（第三次现场复现）；正确姿势是**先 `pip install 'numpy<2.4'`
    再装 rqalpha**，之后 numpy 2.3.5 + h5py 3.16.0 / scipy 1.18.1 / matplotlib 3.11.2(Agg)
    / statsmodels 0.15.0 / jsonpickle / logbook / pandas 3.1.0 / rqalpha 6.4.2 **全部 import 通过**，
    `run_func / BaseDataSource / SimulationMod / AbstractPersistProvider` 四入口可取，
    h5py 写读往返 OK，`rqalpha --help` 正常；venv 697 MB、安装 2m10s
  - 结论：引擎必须走**独立 venv**（`requirements-rqalpha.lock.txt` 已给），
    不与交易/面板进程混装；bundle 3.3 GB 下载未做（属部署决定，等主 AI 定放置位置）
- [ ] **Hermes 在途继续**：T15b2/b3、T27 ✅（已交付验收：P0 无阻塞）、T28

### Batch 8 · 影子期启动件（主 AI 派发 2026-10-29，批复见 questions.md）

- [x] **T38（Qoder，P0·裁决 4+5 联动）影子留痕 + 过户费 decider**（`worker/t38`，**待 review**）
  - [x] `--allow-op-log` → **默认写生产账本**：`cli.py:1362` 换成 `--no-op-log` 关闭旗，
    `cli.py:1846-1872` 默认调 `record_to`；`shadow.py:35` `OP_LOG_ACTIONS={parity:diff}`
    + `shadow.py:191-198` 白名单断言（6 个非法 action 实测全部 ValueError 且 broker 未被触达）
  - [x] **D4 过户费 decider**：新模块 `rq_engine/costs.py` —— `TransferFeeOverlay`
    **包住**框架已注册的股票 decider，把 0.001% 双向加进 `TransactionCost.other_fees`
    （框架现金扣减与资金校验都读 `.total`，`interface.py:745-752`）；只作用于 CS，
    装载挂 `POST_BEFORE_TRADING`（`ptpaper` priority=50 比 `sys_transaction_cost` 先
    start_up，`mod/__init__.py:68`，挂 start_up 根本看不到框架 decider）；
    后置门禁 `TransferFeeNotInstalled` 兜"没装上"（`runner.py:162-166`）。
    **验收信号达成**：22 万元单子两侧费用 **57.2 == 57.2、`fee_delta=0.0`、现金一致**
  - [x] "预期差逻辑收敛"：删 `FEE_TOLERANCE_RATIO`（相对 1%）→ `FEE_ABS_TOLERANCE=0.01`
    绝对容差；T32 旧用例前提被推翻，改写 + 新增（`tests/test_rqalpha_adapter.py:247-272`）
  - [x] T35 迁移留痕：`db_manager.py:20-29` 登记三类迁移 + `cli.py:1153-1166/1642`
    写 `op_log[data:migrate]`（取走即清空，重复调用不重复留痕）；
    顺带修 `daily_bars` 建表缺 `adjust` 列导致**每个新库都误报一次迁移**（`db_manager.py:120`）
  - [x] 测试 + `report-t38.md`：新增 23 条（18 条不需 rqalpha）+ 迁移留痕 3 条；
    e2e **16/16 PASS**（`spikes/e2e_t38.py`，含 S3 变异检查：overlay 装不上 →
    门禁停线 + `fee_delta=-2.2` + `cash_delta 2.2` 同时报）；
    全套 **461 passed/1 skipped**（有 rqalpha）与 **453 passed/9 skipped**（生产口径），
    基线 431/4 ⇒ 零回归
  - ⚠️ **交付时撞破我自己的 P1（T32 缺陷）**：产品化 `build_config` 从没带
    `sys_transaction_cost` ⇒ 引擎一直在用框架默认**佣金万八**（现网万 2.5）。
    T29/T32 没暴露是因为单子太小、两侧都撞 5 元最低佣金把差额盖住了
    （22 万元单差 121 元）。费率对齐留在 spikes 里没搬进产品件 = 我的疏漏，
    现按"费率进会话指纹"修复；副作用见 report-t38 §5.5（指纹变了，旧 state_dir 会判漂移）
- [x] **T39（Qoder，P0·M2 影子期启动）NEC 引擎环境落位**（`worker/t39`，**待 review**）
  - [x] NEC 独立引擎 venv `/home/nec/venvs/rq-engine`：按 lock **先 `numpy<2.4`（20s）
    再 rqalpha==6.4.2（182s）**，lock 收敛 2s ⇒ 41 包 / 700 MB / `pip check` 干净 /
    numpy 2.3.5 + pandas 3.1.0，x86-64-v1 上 h5py·scipy·matplotlib(Agg)·statsmodels·
    jsonpickle·logbook 全链 import 通过；现网交易 venv 仍无 rqalpha（未混装，实测 import 报
    ModuleNotFoundError）
  - [x] bundle 落位 `/home/nec/.rqalpha/bundle`：`rqalpha download-bundle`（202610 快照，
    16:59→17:02 约 3 min，3,537,975,667 B / 14 文件），**sha256 全表已记**
    （report-t39 §3，NEC 另存 `t39_bundle_sha256.txt`）；开发机 bundle 是同一份快照
    ⇒ 跨机对照无"两份数据不同"混淆因子。`check-bundle` 会提示"日线不完整"= 月度快照
    月中必然落后，行情由我们 `daily_bars_raw` 供，但 `ex_cum_factor` 同源 ⇒ 复权因子
    新鲜度仍是真约束（§4）
  - [x] `rq shadow-day` NEC 首跑（真实 2026-10-29 收盘原始价，5 s）：两侧现金
    **827,339.1198 == 827,339.1198**、费用 **44.8802 == 44.8802**、
    `cash_delta/fee_delta/fill_delta = 0`、`violations=[]`、2 成交 + 1 拒单（中文原因可读）、
    `evidence.cost.wrapped=["CS"] applied=8 added_total=6.90464`、gates ok；
    手算复核费用构成一致（佣金 21.47+21.68、过户费 0.8588+0.8674）。
    开发机同数据同场景复跑**逐字段相同**；`--no-op-log` 在 NEC 生效（op_log 0 行）
  - [x] `report-t39.md`（耗时/磁盘/首跑对账 + 逐条核销清单）；cron 只给草稿（§7），
    按派发"跑顺再提请"
  - ⚠️ **留痕没写现网账本**：`--account-db` 指到 scratch 库。理由是 `worker/t38` 未 review
    ＋红线不写账本，现网 `op_log` 至今 0 条 `parity:diff`；切换时机请拍板（§6-C）
  - 🔴 **两件阻塞影子期的发现（只报告不自修）**：
    ① 生产 `data.db.daily_bars_raw` = **0 行** ⇒ 派发说的"生产真数据"现在不成立，
    需另派"现网 raw 回填 + 每日采集"；
    ② raw 管道**参照窗口比采集窗口短**（采集 `days*2+10` 自然日 vs 母库 `LIMIT days` 交易日，
    `raw_feed.py:239-241` vs `mother.py:533-540`）⇒ scratch 实测 590 行只有 400 行验了料，
    其中 17 个未验料日是**母库明明有数据**的 8 月；而 `raw_flip_watch` 只看最后一次
    checked 距今几个交易日（`raw_feed.py:192-218`），`data raw-coverage --gate` 对此
    报 `violations=[]`（盲区）。细节与修法见 report-t39 §6-B
  - 另：现网母库其实可达（`/home/nec/stock-dashboard/data/db/stock_dashboard.db`），

---

## Batch 9 · 影子期正式运行（主 AI 派发 2026-10-29 深夜 · 批复见 questions.md）

> T38/T39 已验收合并（453+9skip 生产口径；NEC 引擎 venv 461+1）。三件拍板：
> 授权现网 raw 回填 / T39 §6-B 三缺陷派修 / 留痕现在切现网。
> **Qoder 四件连发：T41→T40→T42 有依赖顺序（先修管道再回填再挂 cron），T43 独立。**

- [x] **T41（Qoder，P0·先行）raw 管道加固**（`worker/t41`，**待 review**；T39 §6-B 三缺陷）
  - [x] 参照窗口对齐：新增 `raw_feed.fetch_window(days, today)` 作为采集/参照/审计
    **唯一的窗口定义**（顺带修掉默认 `fetch` 写死 `date.today()` 不看 `today` 参数的坑）；
    `mother.raw_close_map(..., since=)` 按日期下界取参照，老调用方 `days` 语义不变。
    **真机：同一库同一窗口 `checked 400 → 557`（590 行，拒收 0）**
  - [x] `raw_flip_watch` 逐日检查：`db.raw_date_flags()` 逐日台账 + 六态分类
    （`verified/today_pending/unflipped/waiting_reference/no_reference_available/audit_incomplete`，
    另有 `raw_stale/no_raw_data/reference_source_unavailable` 停线态）；
    CLI `raw-coverage` 新增 `audit` 块并进 `--gate`。
    **真机：T39 那份报 `violations=[]` 的库现在报 `unflipped_days=157`、10 只全停线**；
    新采的那份 `unflipped_days=0`、gate 绿（母库滞后的 23 天归 waiting 告警）
  - [x] `--no-mother-ref` 语义修正（选"真不读"而不是改名）：`raw_feed.reference_for()`
    是旗子→参照提供者的唯一映射，CLI 不再留 `reference=None`。
    **真机：带旗 `single_source=true`、`symbols_with_ref=0`、590 行全 `checked=0`，
    且闸口归因 `reference_source_unavailable` 停线**（不装没事）
  - [x] 回归测试 + `report-t41.md`：`tests/test_raw_pipeline_t41.py` 17 条，
    全套 **470 passed / 9 skipped**（基线 453/9 零回归）；
    `spikes/mutation_t41.py` 四条源码级变异（内层→外层/丢 since/旗失效/停线不生效）
    分别 1/1/2/3 条必红，还原后 55 条全绿
  - ⚠️ 真机跑出的**我自己引入的缺陷已当场修**：`flip_watch_with_mother` 误用
    `raw_close_map` 的外层 `{code:{date:row}}` ⇒ `ref_asof` 变成标的代码、
    `ds in have` 恒假，双向误判（漏报 unflipped + 7 只母库滞后标的被误停线）；
    已加形状回归用例锁死
  - ⚠️ 语义收紧是有意的：`--gate` 失败面变大（旧数据今天就该不合格）；
    母库不可达且窗口内一行都没验过 ⇒ 停线；T34 已验收的判据一条没放松（12 条全绿）
  - ➡️ 给 T40 的输入：现网 `daily_bars` = 27,951 行 / 38 只 / 2023-10-09…2026-10-29（每只 742 行），
    对齐深度约需 `--days 550`；`--days` 参数含义含糊（自然日换算），要不要加 `--start/--end`
    请主 AI 定。跨仓事实：同一轮里母库深市到 10-27、沪市只到 10-23（影子期会持续
    `waiting_reference` 告警，不停线）——若判定为母库同步问题需转 stock-dashboard 那条对话
- [x] **T40（Qoder，P0·依赖 T41）生产 raw 回填**（`worker/t40`，堆叠在 `worker/t41` 之上，
    **待 review 按序合并**；已授权行情库）
  - [x] 全池 38 只回填 `daily_bars_raw`：**0 行 → 28,339 行 / 2023-09-25…2026-10-29**，
    `checked=28,264`（**99.74%**）、**拒收 0**、口径标签全 `raw`；
    顺序是先探母库深度（10,548,954 行/5,193 只/2016-01-04…）→ **现网库副本干跑**
    （35 s 同参数）→ `data.db.pre-t40-20261029-181759.bak` 冷备 → 现网跑（44 s）
  - [x] **`data raw-coverage --gate` 全绿（退出码 0）**，`audit={audited:28339,
    verified:28264, unflipped_days:0, waiting_days:37, no_reference_days:0,
    incomplete_days:0, complete:true}`、`violations=[]`；
    `raw_flip_watch` 三态核对：37 行未验料**全部**是 `waiting_reference`
    （母库自己只更到 10-23/10-27，18 只在等），母库补上后必须由下一次 `fetch-raw` 翻转，
    否则逐日闸按 `checked_not_flipped` 停线（T41 设计）
  - [x] 回填后重跑 `rq shadow-day`（现网真数据，2 s）：买 000651/300750/600519 三笔
    （含创业板 20% 带）+ 卖 601318 无持仓被拒且原因可读 ⇒
    **两侧现金 743,559.3428 == 743,559.3428、费用 66.6572 == 66.6572、
    cash/fee/fill_delta 全 0、violations=[]**，`wrapped=["CS"]`；逐笔手算复核佣金+过户费一致
  - [x] 缺口与红线如实报告（report-t40 §2/§5/§6）：`daily_bars`(27,951、SUM(volume)/SUM(close)
    逐位不变) 与 `minute_bars`(2,304) **未被动过**；现网 `paper_account.db` 的
    `parity:diff`/`data:migrate` **仍是 0 行**（影子留痕写在 scratch，首个现网留痕归 T42）
  - ⚠️ 两点要你知道：①本次用的是 `worker/t41` 的管道（未 review）——main 的窗口缺陷
    会把"1/3 无从验料"固化进现网，所以按 T41→T40 顺序走；review 后若语义变动，
    重跑 `fetch-raw` 即可（幂等 upsert）。②`--days 560` 只是"覆盖 742 交易日"的倒推值，
    参数含义含糊，要不要加 `--start/--end` 等你定
  - 顺带发现（不在 T40 范围，未动）：`DataDBManager._connect()` 没设 `busy_timeout`，
    与 cron 并发写会直接 `SQLITE_BUSY` 报错而不是等
- [x] **T42（Qoder，P0·依赖 T40）~~影子期一周~~ → 切换前对账验证**（`worker/t42`，
    堆叠在 `worker/t40`→`worker/t41` 之上，**待 review 按序合并**；§5.6 节奏变更）
  - [x] **首个现网 `op_log[parity:diff]` 已落库**：id=327，
    `result={"cash_delta":0.0,"fee_delta":0.0,"fill_delta":0,
    "rqalpha_cash":743559.3428,"legacy_cash":743559.3428}`（写之前该库 parity 行数=0）；
    写前冷备 `paper_account.db.pre-t42-20261029-182221.bak`
  - [x] 全链三步 2026-10-29 实跑（采集 18:22 >15:35 → shadow-day 现网真数据 → `--gate`）：
    `cash/fee/fill_delta` 全 0、`violations=[]`、gate 退出码 0
    （`audit={audited:28339, verified:28264, unflipped:0, waiting:37, complete:true}`）；
    场景含创业板 20% 带（300750）与"无持仓卖出被拒且原因可读"；费用逐笔手算与两侧一致
  - [x] 账本红线核对（写现网账本必须留这一栏）：`account.cash` 71,922.004、
    持仓 5 只、`orders/fills/nav_history/agent_plans/conditional_orders` = 12/11/15/17/37
    **前后逐位不变**；`op_log` 325→327（只多 `data:raw_no_intraday_ref` + `parity:diff` 两行审计）；
    影子成交落在 `--shadow-dir`，与生产同路径直接 RuntimeError 的拒绝逻辑再次生效
  - [x] cron 草稿提请（report-t42 §5，15:40 三步，由主 AI 装）
  - ⚠️ **"切换就绪"我给成有条件**：这一跑照出一件 P1——**当日跨源对照（裁决 2 的 A 半边）
    在 ≥15:35 的采集时点上恒不成立**：`realtime.py:149-150` 非交易时段直接 return {}，
    `realtime.py:19/54` 的 180 秒新鲜度又丢掉腾讯收盘最后一笔（实测时间戳 16:14:45），
    而同刻 `fetch_batch` 能正常拿到 000651=37.58（与新浪收盘一致）⇒ 是我们自己的闸把防线关了；
    叠加 `source.py:76-104` 引擎取数口不查 `checked=1` ⇒ 当日 bar 无独立参照就被吃下。
    三个修法 (a) 盘后专用新鲜度 / (b) 采集挪盘中（不建议，新浪日K 15:35 才发）/
    (c) 当日那根必须 checked 才喂引擎（选它就得先做 (a)，否则每天该时段停摆）——
    **已进 questions.md 等拍板，我不自选**
  - ➡️ 待办：第二个验证日（10-30 15:40 后同一条链）由我跑或 §5 cron 装好后自动产出；
    另请一并定"影子期 cron 用 `stock_pool` 表 38 只还是 `config.yaml` 的 10 只"
- [x] **T45（Qoder，P0·M3 切换方案）切换 runbook**（`worker/t45`，堆叠在 t42/t40/t41 之上，
    **待 review 按序合并**；产出 `docs/migration-m3.md`，沿用 `migration-nec.md` 传统）
  - [x] 切换日流程四步全部写成可执行动作：§4 Phase 1 ①-⑤（含 `crontab` 先备份、
    归档后 `chmod 444` 只读保留一个版本周期、新开账 NAV 对齐归档最后一天、
    **④ 必须在 ① 之后**——顺序铁律引 `migration-nec.md:75-76` 原文"不可双活一秒"）
  - [x] 回退方案：§5.1 现状下的手工 6 步（明确**禁止跨账合并**：旧线 `avg_cost` 含费、
    rqalpha `avg_price` 不含费，合并必错）；§5.2 最小开关规格（关键坑：新键**必须**加进
    `engine/config.py:27-37` 的 `DEFAULTS` 白名单，否则 `config.py:59/64` 会静默丢弃）；
    §5.3 账本衔接边界 + 指纹副作用（换机/换路径/改 `trading.*` 都会让同日拒续跑）
  - [x] 逐条 cron/服务/路径清单：§3 共 19 行（cron 五条按 `AGENTS.md:53-70` 原文逐条标注
    停/保留/新增，另有面板 unit、两个 venv、bundle+sha、state 目录、三把锁、
    `engine.local.yaml`/`strategy.local.yaml`/`secrets.local.json` carry-over、
    logrotate 里**仍是 `/home/pi` 的过时路径**、tag 与合入顺序）
  - [x] `report-t45.md`（含逐条核销清单）；切换操作留给主 AI 亲执行（§7 是待填执行记录表）
  - 🔴 **runbook 第一节写的是"现在还不能切"——4 个缺口都有 file:line 证据**：
    G1 新线不写账本（`rq_engine/runner.py:216-218` 只出 evidence；`rq_engine/` 里唯一
    的 PaperBroker 用法是 `--shadow-dir` 对照，`shadow.py:48-54/72`）；
    G2 新线没有 NAV 记录器（`record_nav` 调用点全在旧线：`agent/loop.py:524/1171`、
    `cli.py:371/442`、`main.py:133`；`runner.py:90` 那句只是意图注释）⇒ 切换后面板净值当天断供；
    G3 **"config 开关一键切回"不存在**（全仓 `use_rqalpha|execution_backend|engine_backend|backend`
    零命中，`engine/config.py:27-37` 无该键；说法只在 `refactor-plan-open-source.md:97/320` 与 §5.6）；
    G4 归档/新开账工具不存在（只有 `deploy/incident-*.py:23-25`、`db_manager.py:75/105` 手工冷备，
    `nav:revision` 只在 `ROADMAP.md:120/214` 出现，代码无写入点）。
    ⇒ 需要主 AI 派实现任务，或把 M3 语义显式改成"影子期正式化"（与 `:98` 的
    "cron 切 rqalpha 常驻"文本对齐）
  - ⚠️ 另外两条要主 AI 在切换设计里显式决定：① `agent tick` **一条命令同时管**
    "开盘执行计划"(09:30-10:00) 与"收盘做计划"(16:30-18:30)（`agent/loop.py:684-690`）
    ⇒ 整条停掉会连带断掉 AI 计划链；② 新线"一天一进程"+`SessionGate` 与"每分钟一跳"
    排程冲突 ⇒ 建议 09:35/15:05 两轮、每轮独立 state、单独一把锁（`var/rq.lock`）
- [x] **T46（Qoder，P0·切换后检查体系）检查清单 + 验证工具**（`worker/t46`，
    堆叠在 t45/t42/t40/t41 之上，**待 review 按序合并**）
  - [x] `docs/m3-checklist.md`：第一小时 6 项 / 第一天 9 项 / 第一周 8 项，
    派发点名的八项全覆盖（T+1、费用三件套=佣金地板/印花税单边/过户费、NAV 收盘、
    条件单触发链、AI 计划执行链、审计留痕、面板数据一致、影子对账连续），
    另加切换日更要命的**双活检测**两项（含"ssh 回 Pi 查残留 cron"）
  - [x] 可自动化项做成命令：新模块 `paper_trading/utils/m3_verify.py`（10 项检查 +
    汇总 + 渲染）+ CLI `m3 verify`（人读 ✅❌⚠️⚪ / `--json` / `--money-only` /
    `--days` / `--today` / `--symbols` / `--heartbeat`）；人工项每条写"怎么跑/期望/红了怎么办"
  - [x] 每项标"红了怎么办"，**钱类项红⇒立即回退**：`money`/`on_red` 字段 +
    `rollback_required`；退出码 **0 绿 / 1 非钱类红 / 3 钱类红(=立即回退) / 2 工具自身失败**，
    cron 可分别告警；人读输出末行直接印「❗钱类项红 ⇒ 按 §5.6 底线立即回退
    （步骤见 docs/migration-m3.md §5.1）」
  - [x] 真实跑的证据（`spikes/smoke_m3_verify.py` 可重跑）：正常态 7 绿/2 警/0 红 exit 0；
    把佣金 18.79 改成 99.0 ⇒ `fees` 红 `{"commission":80.21}` **exit 3**；
    `--money-only` 正确只列 4 项钱类
  - [x] 测试 `tests/test_m3_verify_t46.py` **29 条**；`spikes/mutation_t46.py` 六个源码级变异
    实测分别 2/1/1/1/1/1 条必红，还原后 29 全绿；全套 **499 passed / 9 skipped**
    （main 基线 453/9 + T41 的 17 + 本任务 29，零回归）
  - ⚠️ **按派发"工具给 Hermes 审一遍再交付"**：我没有自审通过。给 Hermes 标了三个最该盯的点：
    ① `fees` 依赖 `fills.direction==-1` 判卖出；② `t_plus_one` 依赖 `positions.entry_day`
    （旧线才有这列 ⇒ 新线若不写这列，T+1 永远查不出问题，是 T45 §0 G1 的衍生缺口）；
    ③ `raw_gate` 母库不可用时给 warn 而非红，这个松紧是否合适请审
  - ⚠️ 诚实边界：工具**只读**（全 SELECT，无 INSERT/UPDATE/DDL），且它只回答
    "钱对不对/账齐不齐/线活着没"，**不重跑撮合**；清单 §5 专列了"工具不覆盖的"
    （首单归属锚点 `m3:switch` 还不存在、涨跌停无法在生产账本里验、除权日影响待因子到位）。
    另外 T45 §0 的 G1/G2 不关闭时，本工具上线第一天就会稳定红 `nav`/`audit_trail`——
    那不是工具的错，是它把缺口照出来了
- [ ] **T44（Hermes，P0·审查）T38/T39 钱类件复核**：TransferFeeOverlay
  （H 系视角：套层重复挂载/基金类遗漏/费率变更时会话指纹漂移的恢复语义）+
  T39 三发现的严重性复核（漏验窗口/盲区/--no-mother-ref 是否还有第四件）+
  T38 自撞破的佣金 P1 修复复核（万 2.5 是否真的进了会话指纹与撮合两侧）；
  产出 `report-t44.md`，P0 → questions.md

---

## Batch 10 · M3 直达硬前提（主 AI 派发 2026-10-29 深夜 · 批复见 questions.md）

> T40-T46 六件已验收合并（499 passed 9 skipped）。T45 亮出的四缺口 G1-G4
> 是"现在还不能切"的全部原因——**T47 补齐它们 = M3 硬前提**；T48 解执行模型。
> Qoder 三件 + 顺手一件 + T51；Hermes 审查件。

- [x] **T47（Qoder，P0·M3 硬前提）四缺口补齐**：`worker/t47`（堆叠在 `worker/t48`），
    runbook `migration-m3.md` G1-G4 ⇒ **待 review 不合 main**；全套 **568 passed / 9 skipped**
    （基线 515/9 ⇒ 新增 53 条钱类测试，零回归）
  - [x] **G1 新线写账本**：`PaperBroker.apply_external_fill()`（G1 原语：**不重判价/不加滑点/
    不重算费**，只做一致性守卫 + 复用旧线同一批落账原语 ⇒ `avg_cost` 含费、T+1 解冻日、
    `peak_price` 口径逐位一致）；`ledger.post_session()` 把成交/拒单/费用三分量落
    `orders/fills/t1_freeze/op_log[rq:fill|rq:reject]`；`mod_entry` 补出
    `commission/tax/other_fees` 三分量 ⇒ **缺任一分量整批拒绝落账**（不拿 `cost` 去猜拆分）；
    守卫失败**停批**（后面的笔不写）；biz_id 幂等判定用 `has_op_with()` 全表按 action 查，
    **不用最近 N 条窗口**（本仓已证面板问答会把目标行挤出窗口）。`shadow.py` 一字未改（对照用法保留）
  - [x] **G2 NAV 记录器**：`ledger.record_close_nav()` 业务日判重（复用 `has_operation()`，
    `date` 写进 **result** 以支持跨日补记）、**零成交也记**、幂等；金额调 `broker.get_nav()`
    不另写公式（测试断言与旧线逐位相同，含 `pnl` 对 `initial_cash`）；双轨期旧线已记
    `nav:close` 则新线**让位**（同业务日两行净值会让面板与 verify 双双失真）；持仓缺价 ⇒
    拒记 `price_missing` 而不是按 0 市值写
  - [x] **G3 回退开关**：`engine/config.py:33` `DEFAULTS["executor"]="legacy"`（**进了白名单**，
    测试直接验"yaml 写了不被吞"；变异⑧删这行 ⇒ 3 条必红）+ `session_fingerprint` 含
    `ledger`（变异⑩）+ `op_log[m3:switch]` 同日同值只记一行 + **守护进程启动校验**
    （`startup_guard`：未知值/`rqalpha` 却没装 ⇒ **exit 2 不降级**，真子进程退出码有测试）。
    演练=离线两向：`m3:switch` 双向留痕 + **键不存在 vs 键=legacy 六表逐位一致**（§5.2 回退回归）；
    **现网真跑一天的切换/回退需授权** → questions.md Q2
  - [x] **G4 归档/新开账工具**：`cli ledger archive --archive-dir DIR --yes [--allow-existing]`
    = sqlite `backup()` 冷备（不是 `cp`）→ `chmod 444` → **账本非空且无 `--allow-existing` 直接拒**
    （拒绝时源文件 SHA 不变，冷备已先落盘）→ `.pre-reopen-<stamp>` 现场副本 → 新开账对齐
    归档 `cash + 持仓 +`**未解冻 T+1**（不搬 `t1_freeze` 会让切换日买的票永远卖不掉，测试盯着
    解冻入口）→ `op_log[ledger:archive]`（含归档行数清点）。幂等可重入：同 `--stamp` 重跑
    `archive_reused=True` 且归档 mtime/字节不变；`-journal/-wal` 存在 ⇒ 有人在写，拒绝动手。
    另有 `cli ledger executor`（只读看当前底座 + 最近切换留痕）
  - [x] 顺手：`fetch-raw --start/--end`（裁决 3）：`sync_raw(start=, end=)` +
    `flip_watch_with_mother(start=, end=)`，采集/母库参照/逐日闸**三处仍同源**；
    新语义=区间终点早于真实今天时**不做盘中跨源**（历史日没有当天实时价可比），
    默认路径强制跨源那条**一字未松**（有测试对照）。⚠️ 我这次改名漏了两处引用 + 签名，
    既有回归网 **17 条立刻红**（report-t47 §2.3）
  - [x] `report-t47.md` + 裁决核销清单（§1 逐条对照派发原文与 §5.2 开关规格）；
    `spikes/mutation_t47.py` 14 个源码级变异 2/1/2/3/1/2/1/3/3/1/1/1/1/1 条必红、还原 88 全绿；
    `docs/migration-m3.md` 加 §0.1「T47 实现落点」（只标工具长什么样，**不宣布缺口已关闭**——
    关闭判据要 review + 现网演练）；三个决定点进 questions.md（Q1 双活防护归谁 /
    Q2 现网演练授权 / Q3 `m3 verify` 要不要长出新留痕项）
- [x] **T48（Qoder，P0·M3 执行模型方案）**：`worker/t48`（堆叠在 `worker/t50`），
    **只出方案不改码**，`docs/worker/report-t48.md` → 等主 AI 拍板后实施
  - [x] 三方案各自给全四项（止损延迟上界 / state·账本一致性风险 / 实施工作量 / 回退难度）：
    **①每分钟短窗口进程** 延迟≈1 分钟，但一致性风险**高**——同日再跑必然重复下单
    （T13 §4.7 实测：resume 只跳 `before_trading`，`handle_bar` 再执行一次；
    现网闸文案即照此写），要做成需新建日内共享状态 + 计划增量语义 + 幂等闸改写，
    且把 §4.4 的重复结算每天放大 240 倍；**②常驻长窗口（分钟线驱动）** 延迟同样≈1 分钟，
    状态只有一份、幂等天然成立，风险中等，**方向正确但前置是分钟线**
    （`minute_bars` 现在只有 5 分钟周期 / 2,304 行 / 无每日采集与新鲜度闸 ⇒ 今天跑不起来）；
    **③分层混合** 延迟不变、工作量最小、回退最易，但rqalpha 不当成交真相源
    ⇒ **不满足 M3 定义**，只适合当兜底/M2 延长线
  - [x] **开销用 NEC 实测而非估算**：单会话（38 只 × 3 年 raw，1 笔成交，费用 9.7708 与手算一致）
    **2.42 s / 峰值 RSS 171 MB**；其中 `import rqalpha` 固定 **0.83 s / 95 MB**；
    同日复用 state 被闸拒 **0.93 s / exit 4**；无共享状态连跑 5 次 ⇒ **每次成交 1000 股
    = 净买 5000 股**（重复成交风险的直接证据）；①每日机时外推 240×2.4 s ≈ 9.7 分钟
  - [x] **带 T13/T45 约束原文**：§0 逐字引 T13 §4.4（重复结算 + 指标致命）与 §4.7
    （一天一进程、`should_resume/should_run_init` 核心无实现）、
    G-T13-5/9 现网闸文案、以及主 AI "两轮否决"的原文理由
  - [x] 给出推荐顺序（拍板参考，不越权）：先做 **G1+G2（T47）**——它是 ①②③ 共同地基；
    ②的分钟线供数列为前置；①不推荐；③只作兜底
  - ✏️ 顺手修正一处**会伤人的过时建议**：`docs/migration-m3.md` §3 #8 原写
    "建议 09:35 一轮 + 15:05 一轮"——该方案已被裁决否决（丢盘中止损语义），
    照 runbook 执行的人会照着装；现改为指向 report-t48 并附实测约束
- [x] **T50（Qoder，P0·小）盘后防线修复**（`worker/t50`，**待 review**；裁决 1）
  - [x] (a) 盘后专用新鲜度：`realtime.py` 新增 `is_closing_snapshot()`
    （当天 + ts≥15:00 + 时龄 ≤`QUOTE_CLOSING_MAX_AGE=9h`，**跨日自动作废**）、
    `quote_usable(allow_closing=)`、`get_quotes(allow_closing=, now=)`；
    撮合/风控仍走 `quote_fresh` 180 秒，一字未改；`intraday_reference` 默认入口带上
    `allow_closing`。**真机（NEC 19:32 真实快照）：`intraday_checked 0→38`、
    `intraday_missing 38→0`，今日 38 行 checked=1 从 0→38，全库 28,264→28,302**
  - [x] (c) 当日无参照 bar 不喂引擎：`raw_feed.today_reference_state()` 三态 +
    **两道闸同装**——`source.engine_raw_bars`（文档承诺的口）与
    `RawDayBarStore.from_data_db`（**真正喂 rqalpha 的那条**）；被挡标的记
    `gate_rejected` 并进 evidence。**真机：抹掉 600036 当日参照 ⇒ store 只供 000651、
    框架以"没有市场数据"拒单、`gate_rejected={"600036":"today_bar_unchecked"}`、
    旧线照买 ⇒ `position_delta=-1000` 把"挡"显式照出来**
  - [x] 顺序 (a)→(c) 未反（先 (c) 会让每天 15:35–母库更新之间全线停摆）；(b) 未做（按裁决否决）
  - [x] 回归测试 + `report-t50.md`：新增 **15 条**（含 (a)→(c) 因果链、四种错形状快照、
    跨日作废、双路径 get_quotes 对照）；既有 `test_engine_raw_bars_returns_fresh_raw`
    按新语义补 `checked_dates`（它原验的正是"无参照也放行"）；
    `spikes/mutation_t50.py` 四个源码级变异 2/1/1/1 条必红、还原 54 全绿；
    全套 **515 passed / 9 skipped**（基线 499/9 零回归）
  - 🔴 **顺手撞破：`BarSource.engine_raw_bars` 这个"引擎唯一取数口"是纸面的**——
    全仓生产代码没人调它，真正的喂料是 `store.py:95 db.get_raw_bars` 直连
    ⇒ 只按派发文改 `source.py` 的话 (c) **完全不生效**。已两道闸都装并写明哪道才是真的
  - ⚠️ 行为变更（影子期/切换须知）：当日采集失败 ⇒ 那只标的**当天不下单**（以前会用未验证的价）；
    `require_today_reference` 已进会话指纹（换档需新 state，别用 `--force`）；
    现网 `data.db` 今日 38 行仍是 `checked=0`（我只写 scratch），
    **下一次授权采集或 15:40 cron 首跑前，新线对"今天"不下单**（by design）
  - ➡️ 两个待你定的小点：① 母库沪市近端滞后（18 只停在 10-23/10-27）是否转母项目；
    ② `m3 verify` 要不要新增一项读 `evidence.gate_rejected`（我不在 T50 里顺手扩已验收的 T46 面）
- [x] **T51（Qoder，P1·口径唯一）费率三真相源收敛**：`worker/t51`（堆叠在 `worker/t47`），
    **待 review 不合 main**；全套 **586 passed / 9 skipped / 1 failed**（基线 `worker/t47` 同时刻 567/9/1 ⇒ 净增 19 条零回归）
    ⚠️ 那 1 条红与本任务无关且在干净 t47 上同样复现：`test_mother_contract` 夹具写绝对日期
    `2026-10-26` + 判定用墙钟 ⇒ 机器过 10-30 午夜即翻红；机制与影响面见 questions.md 2026-10-30 条
  - [x] 三处费率数字 + 三处公式 + 三处"各自 new"收敛：**数值唯一**
    (`models/types.py:TradingConfig`)、**公式唯一**（新 `utils/fees.py:buy_cost/sell_cost`，
    broker/`FeeModel`/`m3_verify` 三路都调它）、**构造唯一**
    (`utils/config.py:trading_config_from_dicts`，**里面一个数字都不写**，未知键 warning 不静默)；
    `costs.py` 删掉四个现网费率常量（只留 `RQ_*` 框架基准率当除数），
    `stock_cost_mod_config/install_transfer_fee/transfer_fee_amount` 费率**必填**；
    `runner.build_config`+`shadow_day` 经 `as_fee_dict` ⇒ 不传/缺项 `ValueError`（旧行为是吃兜底数字）
  - [x] **撞破更严重的事实（派发说"可能"，实测是"一定"）**：`cli.py` 两处与
    `dashboard.py:906` 读 `load_config(...)["trading"]`——**该键不存在**（真键名 `trading_config`）
    ⇒ 回测/网格/面板一直在吃代码抄的兜底费率，改 `config.yaml` 完全不动且不报错。
    `spikes/e2e_t51.py` 端到端：同一笔成交只换费率档 ⇒ `total_fees` **5.08 → 50.23（×9.89）**，
    面板 `_fee_of` 同样跟随。⚠️ 今天 config 与旧兜底**数值相同** ⇒ 既往回测结论仍可比
    （`test_repo_config_yaml_agrees_with_code_default` 钉住该前提），但机制已变 → questions.md Q3
  - [x] **反射测试锁死**（`tests/test_fee_single_source_t51.py` 17 条）：AST 扫全树抓四种写法
    （赋值/形参默认/关键字调用/`.get(k, 数字)`，**大小写都抓**），公式扫描抓
    `max(...commission_rate...commission_min...)` 出现在 `utils/fees.py` 之外；
    两条扫描都带**正控制**（临时植入必须报 3+1 条）——没有正控制的反射测试是永远绿的空断言
  - [x] `spikes/mutation_t51.py`：十个"回退成旧写法"的变异 1/2/1/1/1/3/3/2/1/1 条必红、还原 68 全绿
  - [x] 契约变更与既有测试的理由逐条写进 `report-t51.md` §4 表（改了 4 个文件的 10 条断言：
    `test_fees_and_oplog_t38`/`test_postclose_defense_t50`/`test_rqalpha_adapter`/`test_ledger_gaps_t47`，
    两条旧测试验的正是"不传也有默认"这条被废除的行为，改为验"不传必报错"+ 新增 2 条）
  - 🔴 **纪律冲突请拍板**（questions.md Q1，非我的疏漏）：`m3 verify` 的 `fees` 项原本**独立重写**
    一遍公式，收敛后与 broker 共用 ⇒ 仍能查"库里费用与成交价量不符"，但查不出"公式本身错"；
    实测目前全仓只有 `test_fees_and_oplog_t38.py` 两处零散手算期望值，
    `test_compliance_regression.py` **一条费用断言都没有**。请选 (A) 补硬期望值锚点表 /
    (B) 保留独立实现 + 加一致性测试 / (C) 到此为止
- [ ] **T49（Hermes，P0·审查）**：审 T45 runbook（G1-G4 修法方向、回退 §5
  的账本衔接边界）+ T46 工具（它自点三盯点：`direction==-1` 判卖出对不对、
  `entry_day` 只有旧线写 ⇒ T+1 检查可能永远查不出的盲区、母库 warn 松紧）+
  T47 交付后的钱类件复核；P0 → questions.md

---

## Batch 11 · M3 执行模型终局（主 AI 派发 2026-10-30 · 批复见 questions.md）

- [x] **T52（Qoder，P0·执行模型终局）方案④取证：rqalpha 撮合器逐笔调用**：
    `worker/t52`（基于 main@901bee6，**待 review 不合 main**）；
    证据全在 `spikes/matcher_call_t52.py`（spike venv + bundle + 本地 raw fixture，
    **未改产品码、未写账本**）
  - [x] 接口分析（文件:行，**AST 机器导出**不手抄）：撮合一笔要 8 类在场状态
    （`data_proxy`/`price_board`/`trading_dt`/`calendar_dt`/`config`/`portfolio·account`/
    `event_bus`/**当前 bar**——`bar_matcher.py:30 env.get_bar` 由 BAR 事件注入）+
    38 处 `Environment.get_instance()`/`ExecutionContext.phase()` 硬依赖；
    `event_bus` 不可选：`portfolio/__init__.py:60` 的 `EVENT.TRADE` listener 就是
    持仓/现金更新的唯一入口 ⇒ "逐笔调用"与"起一个会话"的差只是跳几块 bootstrap
  - [x] **语义分工已定位**：涨跌停带在 matcher 内（`base.py:207-218`，市价单 REJECTED /
    限价单留单）、费用三分量在 matcher 内（`base.py:108-114` + 我们的 overlay）、
    **T+1 不在 matcher 内而在提交校验链**（`environment.py:207 can_submit_order` →
    sys_accounts validator）⇒ 绕过 api 就丢 T+1
  - [x] spike 实证四项全测（同一会话同一时点三路径对照）：涨停 ⇒ `REJECTED：已触及涨跌停价
    limit_up`；T+1 ⇒ api 路径 `ORDER_CREATION_REJECT：可平仓量为 0`，
    **裸调 matcher 却 FILLED 并把框架自己的 `closable` 写成 −100**（④否决的硬证据）；
    费用三分量逐笔手算相符（100 股@22.10 佣金 5.00 撞地板 / 过户 0.0221；卖出加印花 1.105）；
    撮合价 = bar 口径 ⇒ 三跳全部成交在 22.10 = **当日 close**（该日 OHLC 22.50/22.51/22.05/22.10）
  - [x] 判定：**不可行**（跨进程 fresh process：`Environment.get_instance()` 与
    `Order.__from_create__` 均 `EnvironmentNotInitialized`，假 env 喂 `match()` 第一步
    读 `order.position_effect` 就 `NotImplementedError`）⇒ 与主 AI 否决一致，本报告补量化理由；
    与派发不同处：**我用了产品码构造会话**（才测得到切换日真跑的那条路，含 T38 overlay/
    T50 闸/T47 落账），只读未改
  - [x] "若可行给架构草图"条件不成立 ⇒ 改交付**①改良在产品路径上的实测与前提清单**
    （`part_d` 三连跳）：意图幂等实测有效（不过滤 ⇒ 同日重复成交 100 股、持仓翻倍；
    过滤 ⇒ 零新增）；🔴 **R1 钱类**：resume 跳过 `POST_BEFORE_TRADING` ⇒ 续跑跳**不装过户费
    overlay**（`other_fees` 0.0221→0.0），`TransferFeeNotInstalled` 每跳红不会静默，
    切换日前必修（questions.md Q1）；🔴 **R2 口径**：1d 频率下成交价=当日收盘价 ⇒
    "每分钟一跳"实为**日 bar 重放**（10:00 的止损按 15:00 才知道的价格成交），与旧线盘中
    实时报价不同口径、与您否决"两轮"的理由相冲，需拍板 (a)/(b)/(c)（questions.md Q2）；
    R3 跨日第一跳 T+1 解冻待取证；R4 幂等键归一坑（plan 6 位码 vs `000792.XSHE`，
    我第一版就因此漏过滤）
  - [x] `report-t52.md`（§1 派发逐条核销、§2 依赖清单、§3 三路径表、§4 四风险、
    §5 跨进程证据、§6 ①改良最小架构草图、§7 未做清单）
- [x] **T53（Qoder，P1·小）测试日期敏感性根治**：`worker/t53`（基于 main@901bee6，
    **待 review 不合 main**）；全套 **594 passed / 9 skipped**（净增 7 条守卫，零回归）
  - [x] 病根定位：**基准日没作为参数传进去**——产品读墙钟、测试写死日期，
    真实日历推进必然分叉。monkeypatch 拦不住：`sources.block()` 是**函数内**
    `from datetime import date`（`sources.py:36`），`mother._stale()` 同理
    ⇒ 按 T41/T47/T50 已有约定补两个注入点：`sources.block(..., today=)`、
    `mother.daily_bars(..., today=)`，**默认行为不变**
    （`test_default_today_is_unchanged` 逐字段比对，剔除定义上依赖基准日的 `stale`）
  - [x] `test_mother_contract` fixture 动态化：`_weekday(offset)`（偏移后回退到最近
    **工作日**）给出 `D_LATEST/D_PREV/D_NEXT/D_SEQ`，母库 8 处日期簇 + 本地三日行情
    + 两处 `UPDATE ... trade_date=?` 参数绑定全部改相对；新鲜度断言改为
    显式 `today=D_LATEST`（可再断 `stale is False`，前提由测试钉住）
  - [x] 两把扫描工具：`spikes/date_flaky_scan_t53.py`（**AST 取代码字符串字面量**，
    注释/docstring 里的历史叙述不算——第一版逐行正则误报的教训；RISK-A/A′/B 分级 +
    `--json` 清单）与 `spikes/clock_shift_t53.py`（**把墙钟拨快 N 天真跑 pytest**，
    红名单才是清单；grep 只给候选）
  - [x] 拨钟实验：平拨 0 天有 3 条 harness 自身副作用（假 `date` 破坏 isinstance）；
    治前 +7 天 21 红（含 mother 那条）；治后 mother 那条**从红名单消失**，
    真实日历上（今天 2026-10-30 跑）全套 594 绿
  - [x] 清单 + 归因（report-t53 §4）：剩下的红分两类——**类 A 仪器误差**
    （fixture 用真钟、产品被拨假钟，真实推进不会坏：本件的 default-unchanged、
    T47 entry_day、T51 m3_verify）与**类 B 真会老化** 15 条
    （`test_agent` 7 / `test_engine_cond` 3 / `test_m1_correctness` 3 /
    `test_engine_switch` 1 / `test_runtime` 1，涉及 agent 计划日、条件单 expiry、
    持仓元数据/日预算、sync 窗口 4 个产品时钟读取点）
  - ⚠️ **类 B 我没在这件里一起改**：那 3 个文件是 Hermes/OpenCode 在途任务
    （T15b2/b3）正在动的范围，且切换日在本周末——不在切换前 48 小时改别人在途的
    测试与产品入口。建议派 T56 或本件续做，验收命令现成：
    `python spikes/clock_shift_t53.py 7` 的红名单应只剩类 A
  - [x] 守卫测试 7 条（`tests/test_date_hygiene_t53.py`）：注入语义、默认不变、
    **周末规则**（today+10 落周六那一类）、**stale 不许写死布尔**、
    扫描器**正控制**（植入"今天+3"必须被抓、故意历史日期不许误报）、
    "谁再写死近今天日期就立刻红"（±45 天白名单外零容忍）
  - [x] 三条请主 AI 定的（questions.md）：类 B 何时做／"新鲜度判定必须收
    today/now 参数，不许函数内 import 后直接读钟"要不要写进 AGENTS／
    拨钟 harness 的 3 条噪声要不要改成注入式插件
- [x] **T54（Qoder，P1·小）m3 verify 生产预跑**：`worker/t54`（基于 main@901bee6），
    **待 review 不合 main**；本地 **599 passed / 9 skipped**（基线 587 ⇒ 净增 12 条零回归）
  - [x] 跑法守住红线：bundle+scp 到 `/home/nec/tmp`，`clone --no-hardlinks` 出 scratch 树
    （**不碰生产 .git**）；现网两库用 sqlite backup 只读复制成副本，工具只吃副本；
    生产 venv（未装 rqalpha，工具不需要）；全套 **734 ms**
  - [x] 预跑基线就是问题：`绿 5 / 警 3 / 红 2 / ❗钱类项红 ⇒ 立即回退`、exit 3——
    而线根本没坏（engine 心跳 6 秒前刚跳）。**切换日第一小时清单正好在盘中跑**，
    不修就会在周六上午指挥操作者回退
  - [x] 照出并修掉 4 个工具缺陷（每个都配"过点必须仍红"的反向断言）：
    ① `check_nav` 盘中把"今天没 NAV 行"判钱类红 ⇒ 收盘窗口（crontab `*/5 16-18`）
    未过判 warn，`now` 可注入，过点/历史日照旧红；
    ② `check_parity_trace` 未到 15:40 影子时点就指控"cron 没跑" ⇒ 文案改"时点未到"，
    过点与 delta 非零仍按原判；
    ③ `check_heartbeat` 读不到文件报**假红**（`heartbeat.default_path()` 是相对路径，
    操作者从 `~`/scratch 跑就读不到；实测加 `--heartbeat` 立刻绿 engine=6s）⇒
    新增 `resolve_heartbeat_path()`：显式 ＞ cwd/var/ ＞ 仓库根/var/，都没有判 **skip**
    并列出试过的路径（"没证据"≠"线挂了"），detail 写出用的哪个文件；
    ④ 人读输出不写"池从哪来" ⇒ 头部加 `｜池 <pool_source>`（cwd 无 config.yaml 时
    "股票池为空"会被误读成"没什么要查的"）
  - [x] 修后现网复跑原文贴 `report-t54.md` §3：仓库根等价环境 **红 0 / exit 0**；
    上一交易日 2026-10-29 **8 绿 / 2 警 / 0 红**（NAV 恰 1 行自洽、parity delta 全零）；
    从 `$HOME` 跑也 **红 0**（两条 skip 讲清试过哪些路径）；`--money-only`/`--json` 均可用
  - [x] 工具只读性双证：`m3_verify.py` 409 行零写 SQL（grep INSERT/UPDATE/DELETE/DROP/CREATE 无命中）
    + 新增断言"跑完全套账户库字节不变"；报告里同时**如实说明** sha1 前后差不能当证据（现网 cron 每分钟在写）
  - 🔧 **顺带照出两件运维事实（不改，交主 AI）**：
    ① 影子 cron 未装（`crontab -l | grep -c shadow-day` = **0**），而 runbook §3 第 3 条
    要求影子期每天跑——10-29 那条 parity:diff 是手工跑的 ⇒ 切换日第一周"新线是否漂移"
    的唯一外部对照会断档；② 现网 engine cron 是 `* 9-15 * * 1-5`、`AGENT_DUE` 20:30 起才追问
    ⇒ 看板显示"agent 无记录"不等于没跑，切换日照读清单时要知道这一点
- [ ] **Hermes 在途**：T15b2/b3 继续；T52 交付后审其接口分析与语义清单

---

## Batch 12 · M3a 上线收口（主 AI 派发 2026-10-30 · 裁决见 §5.8）

- [ ] **T55（Qoder，P0·切换前必修）R1+R3**：
  - [ ] R1：过户费 overlay 安装点从 `POST_BEFORE_TRADING` 移到 mod `start()`
    （每进程必执行）+ `isinstance` 幂等 + 既有 `TransferFeeNotInstalled`
    门禁保留为兜底；回归：同日续跑跳成交 `other_fees` 非零
  - [ ] R3：跨日第一跳 T+1 解冻取证（两个不同日期的连续会话：昨日买、
    今日首跳解冻在哪步、会不会解两次）→ `report-t55.md`
  - [ ] `m3 verify` 新增两项：overlay 已装 / 续跑跳成交费用非零
- [ ] **T56（Qoder，P0·M3a 门禁实施）日终校核门禁**（§5.8 M3a 形态）：
  - [ ] 把 `rq shadow-day` 升级为**校核门禁**：日终会话重算当日账 →
    与生产账本逐字段对账 → 差异超阈（钱类绝对阈值，沿 T38 的 0.01 元级）
    ⇒ `op_log[parity:diff]` 红 + **停线标志文件**（engine/agent 下一跳
    检测到即拒跑并告警，fail-closed）+ 差异明细留痕
  - [ ] 影子/校核 cron 草稿提请（15:40 三步链：采集→校核→gate；由我装）
  - [ ] 测试 + `report-t56.md`；**注意 R1 未合前先别在生产跑续跑场景**
- [ ] **Hermes 在途**：T15b3；T55/T56 交付后审查（R1 修复的变异验证 +
  停线标志的 fail-closed 语义）

- [x] **T57（Qoder，接管修复）M3 切换三条 P0 + 供给/报警**（用户令「你直接开干，
    由你来接管，回头把做了什么提交就行」；审计报告 `audit-20261030-m3-cutover.md`）：
  - [x] P0-2 成交价按决策时点归因：`_SessionState.decide()` 门 + `submits` 归因表
        （现网 scratch 实测 14:30 的意图成交在 `14:30:00 / 45.04`＝当天 14:30 bar close）
  - [x] P0-3 逐笔认领：删 `mark_by_symbol` ⇒ `queue.resolve_outcomes()`
        （方向+量一对一、一条成交只认领一次、提交未成交⇒rejected+框架原因、
        落账失败⇒一条都不许多标；现网实测 `fills=1 executed=1 rejected=2`）
        —— 现网验收又照出两处残留（同跳去重冒充成交、一条意图多 bar 反复定局），已一并修
  - [x] P1 报警：`rq_tick` 心跳（分层，不进默认表）/ `minute_feed` / `intent_queue`
        （executed 无落账 ⇒ **钱类红**；部署后现网立即把切换日 3 条假账逐条点名，exit 3）
  - [x] P1 供给：`minute.completed_slots()` + `ensure_today_minutes()`（只落已收完的 bar；
        已齐不打接口）；`rq tick` 自证本跳供给；`minute sync --intraday` 可单装 cron
  - [x] P1 防双活：`rq tick` 底座非 rqalpha ⇒ exit 2 拒消费；AI 直接动作在 rqalpha
        底座下改投意图队列（底座读不出来⇒一条都不下）；现网三条路径实测
  - [x] 部署：NEC 工作树 `56ae3b1→b5e4378`（`worker/m3-takeover`，**main 未动**）；
        crontab 装 `40 15 data fetch-raw` + `50 15 minute sync`（备份
        `crontab.pre-m3-takeover-20261030-183811.bak`）；补齐 10-30 raw（38/38 checked）；
        **`paper_account.db` 一字节未动**（md5 前后同值）
  - [x] 测试：`tests/test_m3_takeover.py` 41 例（含假 `rqalpha.api` 桩跑真 `handle_bar`）；
        本地与现网各一遍 **647 passed / 9 skipped**；
        `spikes/mutation_m3_takeover.py` 13 条变异 13 条捕获
  - [x] 文档：`report-t57-m3-takeover.md` + `migration-m3.md §9`（更正"切换完成"三条
        不实说法）+ ROADMAP 新增更正行 + `questions.md` 剩余 5 件待拍板
  - [ ] 待主 AI：review 并合 main（现网正跑未合并分支）；切换日 3 条假账如何处置

---

## Batch 13 · 切换后第一日核验与数据供给（主 AI 派发 2026-11-03 · 用户授权分配）

> 周一（11-02）实况：新引擎 tick 每 5 分钟正常 idle，**零成交 = 账户熔断正确拦截**
> （回撤 35.23%）。核验发现 `peak_total_value=156,005`（10-27 旧账户遗留，
> 账户重置后成孤儿）→ **用户拍板：已重置为当前 100,189.96**（冷备份
> `peak-reset-backup-20261103.db`），熔断解除、engine 恢复（armed=9、quotes 在）。
> 新暴露三个数据供给缺口（引擎本身无故障）：

- [x] **T59（Qoder，P0·分钟供给）盘中采集链闭环**（`report-t59-minute-feed.md`）：
  - [x] 主 AI 已装盘中采集 cron（`6,21,36,51 9-15 * * 1-5` 脚本
    `deploy/m3_minute_intraday.sh`，每 15 分钟补当日分钟线）
  - [x] 验证：**两项都回绿**——11-03 12:49 现网 `m3 verify` = 绿 7 / 警 5 / **红 0**，
        `minute_feed`「今天 960 行 / 40 只；最新 11:30」、`heartbeat` minute=828s（应跳）；
        tick 日志每 5 分钟一跳且 `--json` 带 `minute_feed` 自证字段。
        **粒度结论：15 分钟够用，不加密**——钱类路径不依赖那条 cron（`rq tick` 本跳
        `ensure_today_minutes()` 自采，延迟 ≤ 一根 bar）；改 5 分钟只把新浪请求量翻三倍。
        但这条链上查出 **5 处缺陷**并全修（北交所分段错、午休假红、陈旧度按墙钟算、
        缺口留痕重复刷、bar 时间戳把未收完的一根落进库）
  - [x] `ensure_today_minutes()` 触发路径复核 + `--intraday` 时间戳语义：新增
        `completed_slots(period, now)`（**严格早于当前分钟**才落库，进行中的那根永不入库），
        会话侧 `RawMinuteBarStore` 只吃已收完的 bar；逐标返回 `{written, latest, missing, error}`
- [x] **T60（Qoder，P0·raw 日线）raw_gate 未翻转 5 只归因**（`report-t60-raw-gate.md`）：
  现网 `m3 verify` raw_gate 红：stale/未翻转 = `['000333','000651','000858',
  '600036','600276']`。归因：母库参照滞后？fetch-raw 覆盖缺口？T50 闸语义边界？
  **给结论 + 修复/白名单决策**（母库数据问题→转 stock-dashboard 对话；
  子项目闸语义→修+测试）
  - [x] **结论：三类都不是"5 只"**——派发里的 5 只是我自己 `stale[:5]` 截断造成的误读。
        实况是 ① **11-02 全池缺当日 raw**：15:40 采集早于数据源发布 T 日日线（昨天跑
        时实测 `intraday_no_today_bar=38`，今天 10:40 同源已能取到 11-02）；
        ② 新入池标的（000426/920156）在当天采集**之后**才进池，且 `added_at` 是 UTC
        （16:30 本地）；③ 北交所标的被市场前缀判错，分钟/实时/日线/盘口/涨跌停带
        **同时瞎**。"5 只"里一只 920156 属 ③，其余属 ①
  - [x] 修复（子项目侧，带测试）：`_market_prefix` 等 5 处市场判定收敛成
        `paper_trading/utils/markets.py` 单源（纪律 7）；`RawMinuteBarStore` 的当日带
        prev_close 必须是**上一交易日**，缺了就拒供并点名（旧带 44.50 vs 应 44.97 ⇒
        limit_up 48.95/49.47，每股 0.47 元错价可成交，现网库副本 A/B 实证）；
        cron 加 `40 8` 盘前 + `40 20` 盘后两班 fetch-raw；920156 补 126 行、000426 补 744 行
  - [x] 转母项目（不动母项目代码）：报告 §4 写了三条请求——母库 `tc_encode` 有同一个
        北交所前缀 bug、`close_raw` 发布时点晚于我们 15:40 的采集窗口、北交所标的在
        rqalpha bundle 里 **0 只**（28,063 instruments 无 `.BJ`，意图永不成交 ⇒ 现已
        `INSTRUMENT_UNAVAILABLE` 定局为 rejected 而不是静默挂着）
  - [x] 白名单决策：**不建白名单**——三类都是可修的供给/口径问题，不是标的本身不该交易；
        唯一需要决策的是"北交所进不进池"，那要等 bundle 有 `.BJ` 或由主 AI 决定排除
- [ ] **T61（Hermes，P1·工具语义）m3 verify 红绿语义审查**：今天 3 red 中
  `minute_feed`（盘中 0 行）与 `heartbeat(minute)`（应跳未跳）在**采集 cron
  装上前后**的语义是否合理；`raw_gate` 红时 on_red="回退"的判定在切换期
  是否过严。产出 `report-t61.md`（审查不改码，除非纯工具参数问题）
- [x] **T62（Qoder，P1·流程）状态清理工具**（`report-t62-reset-state.md`）：本次峰值遗留的通用防御——
  账户重置/账本迁移/新开账时必须清理的**状态字段清单**（`risk_state` 的
  peak/daily_baseline、`engine_state` 熔断态等）+ 实现 `cli ledger reset-state`
  （显式命令 + 留痕 op_log[ledger:reset-state]）+ 迁移流程文档补
  "重置后必清" checklist；测试锁定
  - [x] 清单 **14 项**落成代码单源 `paper_trading/ledger_state.py::TARGETS`
        （halt/ghost/throttle/report 四类，每项带 why+action）：peak、daily_baseline、
        未决意图、armed 条件单、`var/rq_state/<日>` 会话目录、fired、budget、cooldown、
        trigger-once、event 节流 + 4 项**只报不清**（逾期 T+1、意图/账本口径冲突、
        心跳、清单没见过的新键）。键的分布是现网副本实测出来的，不是猜的
  - [x] `cli ledger reset-state`：默认 dry-run、`--yes` + `--reason` 必填、
        `--keep/--only/--today/--state-root/--stamp`；留痕 `op_log[ledger:reset-state]`
        带**清理前原值**；钱类 7 表（account/positions/orders/fills/nav_history/
        t1_freeze/op_log）前后快照必须逐字相同，越界即回滚 + 会话目录改名回退；
        无态可清时不写第二份留痕；有红报时退出码 1
  - [x] 文档：`migration-m3.md` §10「重置后必清」表格**由清单渲染**，测试比对两边
        id 序列一致（纪律 7）；`m3-checklist.md` §5 补一条"账本重置不在 verify 射程里"
  - [x] `ledger archive` 现在报出自己清不掉的部分（会话目录不在库里，重开账本碰不到它，
        而 `intraday_resume` 会把它接进新账）⇒ 返回 `reset_state_pending` 并进留痕
  - [x] 测试锁定 26 例（周一孤儿峰值/孤儿基线的复现-解除、钱类越界回滚、幂等无第二份痕、
        只报项不许被 --only 混清、真 `cli.main()` 接线 4 例）；全量 **704 passed / 9 skipped**
  - [x] 现网库副本 5 轮试跑：清 59 项、钱类不动、留痕不多写；生产 md5
        `d3b85438950377dcc8806a0028317a26` 前后同值；**生产工作树未切分支、cron 未动**
  - [x] 顺手照出我自己两处 CLI 失真（dry-run TypeError、no-op 自称 dry-run），
        各补接线测试（`9e3ae70`/`147b396`）
  - [ ] 待主 AI 裁决（工具只报不清的两件）：002192 的 T+1 逾期未解冻（新线上没有
        解冻入口这件事本身要不要立项）、切换日 3 条意图与订单 #13 的口径冲突谁真谁假


## Batch 14 · AI 问答性能（主 AI 派发 2026-11-03 · 用户报"手动发消息超时"）

- [x] **T63（Qoder，P1·性能）llm_context 瘦身**（`report-t63-llm-context.md`）：现网 `llm_context()` = **97,285 字符（≈3 万 token）**——账户+持仓+**全池 38 只 × 5 天日线**（190 条 bar）+ 母库附加段。复杂问题模型要消化 97KB 才回话（修复后 timeout 120s 下仍需 **77 秒**）。目标：**问答典型响应 ≤20 秒**。
  - [x] 分级压缩设计（沿用 agent.context_budget 的分级思路）——**先测了体积在哪**：
        原始装配 253,677 字符里 `value_view.stock_cards` 占大头（股息史 26,850 /
        追踪 11,590 / 财务摘要 7,997 / 基本面 6,591 / AI 分析 4,361），
        `recent_closes` 14,677、`screening` 12,246、`news` 6,466；
        而旧压缩阶梯一级都没碰到它们 ⇒ 预算 8000/4000/2000/1000 输出**全是 97,910 字符**
        （裁到哪与预算无关，超预算 3.5 倍也不报告）。派发里的 97,285 是旧压缩**之后**的数
    - [x] 账户/持仓/**熔断态**=必带：熔断态此前**根本不在上下文里**（11-02 那次
          "为什么没交易"模型只能猜）⇒ 新增 `risk_control` 段（`RiskManager.describe()`
          只读版，不在问答路径锚定日亏基线）；provenance/account/positions/legend
          压到极限也不裁（测试钉住）
    - [x] 日线只带持仓 + 池内参考：`_HELD_CLOSES=5 / _POOL_CLOSES=1`，问答口径装配时就取 1 根
    - [x] 母库附加段截断：池内候选的股息史/追踪/论点**整段丢**、财务摘要收窄到 3 键、
          AI 分析截 160 字；持仓走 HELD 配额（股息 3 / 追踪 3 / 分析 400）；
          筛选 8 行 + 理由 100 字 + 去 score_detail；要闻 10 条 + 摘要 80 字；
          仍超预算再逐级丢 `pool_fundamentals→news→screening→pool_cards`，
          **压到地板就如实报 `within_budget=False`**（地板现网 5,549 估算 token）
  - [x] `llm_ask` 加 `symbols`/精简参数：`llm_ask(..., symbols=None, slim=True, max_tokens=None)`
        + CLI `--symbols/--full/--max-tokens` + 面板 body 同入口
  - [x] 请求体 token 量进日志：`op_log[llm:ask]` 的 params 加 `req_chars/req_tokens/req_max_tokens/slim/symbols`，
        result.context 落压缩元信息（前后体积/裁了什么/是否达标）；另加一行 logger.info。
        `report-t63.md` 体积/延迟对照见其 §4
  - [x] 测试锁定：`tests/test_context.py` 重写 12 例（"预算不同体积必须不同"、
        到地板稳定且不谎报、持仓 vs 池内分级、四段永不裁、压缩失败不许静默）；
        改旧用例的理由写在文件头——旧假数据把体积大头放在会被裁的字段上，与真实分布相反
  - 🔧 **必须回报的一条与派发假设不同的实测**：**响应时间不由上下文主导**。
        同一问题、同端点、同 120s 超时：请求体 99,668 字符/`max_tokens=4096` ⇒ **82.4s**；
        请求体 24,312 字符（3.5× 少）/`max_tokens=8192` ⇒ **74.9s**；
        同样上下文 `max_tokens=1200` ⇒ **28.3s**（真实输出都约 650 token、答案都 1000+ 字、
        `finish=stop` 未截断，`reasoning_content` 0 字排除"思考吃预算"）。
        ⇒ 该端点按 `max_tokens` **上限**预留解码。我把问答预算独立成 `ASK_MAX_TOKENS=1536`
        （实测 28.3~45.5s），**没为了凑 20 秒把上限压到 ~1000**——那会悄悄截断长答案，
        而 `finish_reason=length` 目前不告知用户。要真正到 ≤20s：先加截断信号，再谈更小默认值
        （见 questions.md）
  - 🔧 顺带（同类别，见 T64）：问答路径此前**不带** `llm_retries/llm_max_tokens/llm_thinking`
        （只有 timeout 被 475f994 补上），并把它收敛成 `provider.chat_with_retry` 一个原语
- 背景（主 AI 已修的两层，勿重做）：① `llm/ask` 误列写门禁（已去）
  ② `agent.llm_timeout` 漏传进 LLMConfig（timeout 30→120 已修，77s 验证通过）


## Batch 15 · 接线与门禁的系统性防御（主 AI 派发 2026-11-03 · 用户指令：这类小问题不该再出现，交给员工搞定）

> 背景：本次两个 bug 都是**类别性问题**——① `agent.llm_timeout` 定义了但构造 LLMConfig 时漏传（配置接线断层）② `llm/ask` 只读接口被误列写门禁（门禁清单误伤）。
> **指令：这两类问题由 Qoder/Hermes 系统性消灭，出工具+测试+报告，不再逐个报主 AI。**

- [x] **T64（Qoder，P0·接线完整性）配置接线全量审计**（`report-t64-wiring-audit.md`）：
  - [x] 扩展 `tests/wiring_audit.py`（或新脚本）：覆盖**跨对象传递**断层面
    （本次漏传类别：`AgentConfig.llm_timeout` → `LLMConfig.timeout`；同类还有
    哪些配置字段"定义了、默认值对、但消费点拿不到"？）
    - [x] v2 四类尺子：①零消费（搬运层之外读点=0，AST 按节点语义判定：
          `obj.f`/`obj["f"]`/`.get("f")`/`getattr(o,"f")` 算读，而 `Foo(f=1)` 的 kwarg、
          `{"f": 1}` 的字面量键、`f: int = 1` 的声明**都不算**——v1 把它们算成"用过了"，
          所以那一栏永远绿）；②LLM 请求侧**传递矩阵**（行=每个真发请求的调用点，
          列=4 个 `llm_*`，供给认三路：路径引用／构造点喂目标参数／经 `_ask_llm` 间接层，
          **调用点给字面量单独判"硬编码覆盖"**）；③yaml⇄归一化⇄字段三面白名单；
          ④构造点供给（识别 `RiskManager(**risk_kwargs)` 这类整体摊派）
    - [x] 答案"同类还有哪些"：`llm_ask` 问答路径不带 `llm_retries/llm_max_tokens/llm_thinking`；
          `design_conditions` 把重试次数**硬编码 1**（`改 config 无效`）
  - [x] 全仓扫描 → 清单：6 个面（AgentConfig 27／LLMConfig 7／TradingConfig 9／
        EventConfig 8／RiskManager 6／engine.DEFAULTS 10）。
        **零消费 0 项、三面白名单断层 0 条**（v0.7.6 补的 news_*/require_* 都在位），
        矩阵断层 2 处 = 上面那两条；另记 3 条"不算断层但要看一眼"：
        `LLMConfig.extra_body/max_tokens` 构造点走默认（由调用方按路径覆写，设计如此）、
        `EventConfig.max_symbols` 无配置面（带理由豁免）、`LLMConfig.temperature` 无面板项
  - [x] 修复清单里的全部漏项 + 单测锁定 + `report-t64.md`：**修法不是各补各**——
        把"配置怎么落到请求上"提到 `provider.chat_with_retry`（超时重试 + 1210
        不支持关思考时降 low 档并重给预算），`_ask_llm` 变薄壳（签名不变），
        问答与条件单设计共用一个原语；`design_conditions` 改传 `agent.llm_retries`。
        测试 `tests/test_wiring_t64.py` 15 例：5 例证明**检测器对合成源码真会红**
        （否则门禁是摆设），8 例是行为级"改配置 ⇒ 请求里真的变"（timeout/thinking/retries/
        预算覆盖/只重试超时不重试其他错），1 例门禁本体，1 例"豁免必须带理由"
  - [x] 门禁化：`python tests/wiring_audit.py` 退出码 0=无未豁免断层／1=有断层；
        并随 pytest 跑（`test_audit_gate_passes_on_the_repo`），无需额外 CI 接线。
        误报代价我付过一次（中间版本报 5 处、3 处是假的：嵌套闭包与正则截断实参），
        修完之后矩阵只剩真信号——**门禁哭狼的次数比它漏报的次数更值得防**
- [ ] **T65（Hermes，P0·门禁语义）端点门禁清单审查**：
  - [ ] 逐个核对 `dashboard.py` 所有 `_admin_ok` 保护端点 vs **真实语义**
    （读/写/资金/配置）——输出"应保护/不应保护"对照表；
    读接口误伤（如本次 llm/ask）= P0 项
  - [ ] **测试锁定**：每个写端点"无 token 必 403"、每个读端点"无 token 必 通"
    （防未来再误伤/再放宽）；发现误伤直接修 + 回归
  - [ ] 顺带审：`_takeover_token` 接管路径的边界（哪些端点允许 Key 接管、
    哪些必须原生 token）——与 AGENTS「LLM 接入安全」条款逐条对照
  - [ ] `report-t65.md`
- [ ] **T66（Hermes，P1·验收）T64/T65 交付审查**：接线修复的变异验证 +
  门禁测试的完备性（有无"该保护的没保护"反向漏洞）

> Qoder 交付状态（2026-11-03 晚）：T63/T64 已交并在 `worker/t63-t64-perf-wiring`
> （`4340715` 审计 v2 + 压缩分级 + `80250d4` 问答预算），**未合并**；
> 全量 701 passed / 9 skipped，`tests/wiring_audit.py --quiet` → 断层：无。
> T66 审查 T64 时请特别看：① 矩阵的检测语义（三路供给 + 硬编码判定）会不会漏掉
> 别的间接层；② `chat_with_retry` 收敛是否改变决策路径行为（我判定不变，签名与降级分支都保留）；
> ③ 问答耗时归因（`report-t63.md` §4）是否需要补那一格 2×2（脚本 `/home/nec/tmp/t63_grid.py`，
> 上次跑到一半 SSH 被重置）。
'@; git add -A; git commit -m "chore(worker): Batch 15 systematic defenses per user - T64 config wiring full audit (cross-object passing like llm_timeout->LLMConfig), T65 endpoint auth semantic audit + lock-in tests, T66 review; goal: this class of bug stops recurring" 2>&1 | Select-Object -Last 1; git push origin main 2>&1 | Select-Object -Last 1

## Batch 16 · 拍板落地（主 AI 派发 2026-11-03 晚 · 批复见 questions.md）

- [x] **T67（Qoder，P1·问答体验）截断信号 + 配置面 + 真实 token + CI 门禁**（`report-t67-ask-polish.md`）：
  - [x] "答案被截断"可见信号：`provider.LLMReply` 是 **str 子类**（带
        `finish_reason/truncated/usage`）——决策路径拿它做 JSON 抽取、7 个测试文件
        patch 的是 `chat` 的字符串返回，改成返回 dict 会把 T64 刚收敛的路径再拆散。
        `llm_ask` 把 ⚠️ 标记**追加进答案文本本身**（面板只渲染 answer）＋结构化字段
        ＋`op_log[llm:ask].result`
  - [x] `agent.ask_max_tokens` 配置键：三件套同步（dataclass 字段 + `load_config` 白名单 +
        cli 构造点 + `config.yaml` 键），缺省 1536 不变；按次覆盖（CLI `--max-tokens`、
        面板 body `max_tokens`）优先于配置；测试用真 config 走真读取链断"改了请求里就变"
  - [x] `context_budget` 真实 token：`usage.prompt_tokens` 不再被丢弃，留痕
        `prompt_tokens_est` 与 `prompt_tokens_real` 并列；观测比值（11-03 实测估 8,318 /
        真实 11,440 ⇒ 低 1.37×）喂给 `estimate_tokens` 的校准系数，只接受 [0.6, 2.5]
        （缓存命中一类异常观测宁可不校）
  - [x] `wiring_audit` 进 CI：`.github/workflows/test.yml` 独立一步，跑在 pytest **之前**，
        退出码非 0 直接告警，不再混在测试红里
  - [x] `report-t67.md`：含一条延迟实话——**≤20 秒不是靠上下文达成的**
        （4096→82.4s / 1536→45.5s / 1200→28.3s，真实输出都约 650 token）
- [x] **T68（Qoder，P1·T66 三切入点）**（`report-t68-audit-behavior.md`）：
  - [ ] ⏸ 2×2 归因缺格重跑（`/home/nec/tmp/t63_grid.py`：大上下文×小预算格）
        ——要 2 次云端请求，按"花额度先报备"停在门口，脚本就绪等一句"跑"；
        现有三点已足以分离两个变量，结论不依赖这一格
  - [x] 矩阵三路供给判定复核：**改成 AST 推导而不是人工名单**（`detect_helpers`）——
        名单过期时新层内部调用被报成漏传、它外面的调用点整条跳过，断层反被洗白。
        第 1 层=写 `cfg.timeout/max_tokens/extra_body` 且调 chat；第 2 层起=转传**自己形参**的薄壳
        （第一版我把"任何调用者"都算成层 ⇒ `run/tick/main` 全变层、供给点零检查；已修 + 加牙齿）
        复核还照出我自己三个缺陷：`_ask(` 命中 `llm_ask(` 尾巴的子串碰撞、
        函数表按裸名建键导致同名 `run` 遮蔽（**矩阵静默少一行**）、`fpath` 作用域泄漏标错文件
  - [x] `chat_with_retry` 行为等价性 6 例：只重试超时（次数=retries+1）、非超时错一次即抛、
        1210 降 `level:low` 并把预算抬到 ≥4096、`_ask_llm` 位置参数语义与返回物可 JSON 解析、
        重试期间预算只升不降
  - [x] **engine/strategy 行为级断言 21 例**（真跑 tick 看结果与账本，不是 grep 引用）：
        `enabled=false` 在 cron 的 `--once` 路径下确实不下单**且仍落 blocked_disabled 留痕**、
        `max_orders_per_day/per_symbol_cooldown_sec/min_ticket_cny/max_turnover_per_day/
        rule.enabled/rule.once/universe+universe_max` 各自"改一个键结果就不同"、
        `interval_sec` 明确断它在 `--once` 上不生效、strategy 两窗两手数验到信号
  - [x] 报告如实记下一次**假发现**：我以为 `enabled` 在 `--once` 路径是洞并已在 `run_loop`
        加了守卫，读到 `_execute` 才发现早已有守卫（注释写着同一条洞）；我的冗余守卫还会
        连 `quote_log`、峰值刷新、心跳轮次和"被拦意图"留痕一起吞掉 ⇒ 已回滚，
        并把这条假设改写成**证明它不成立**的测试

---

## Batch 16 跟进 · day-1 P0 复核（Qoder 自主迭代 2026-11-04，无新批次下发）

主 AI 修的两个 P0（`d1a487d`）没有回归测试，且同一条分支上还有第三处同类漏项：

- [x] 补 `tests/test_m3_day1_p0s.py` 7 例：入队即 `mark_order`（防重灌）、
      rq 分支不碰账本、`rq-nav` 让位要看 `nav_history`（RunDaily 不留 op_log 的形状）、
      让位检查 fail-open 且必须只读
- [x] **复核照出第三处并修**：rq 分支只 `mark_order` 不 `bump_budget` ⇒
      `max_orders_per_day/max_turnover_per_day` 在 rqalpha 底座下形同虚设
      （条件单分支一直在加，两路径共用同一个计数器）；补一行 + 两条"限额真的挡单"测试
- [x] T60 可证伪判据验证**成立**：`daily_bars_raw` 11-03 全池 40/40、连续 7 日无逐标的滞后；
      现网 `m3 verify` 绿 9 / 警 3 / 红 0，三个 warn 逐个核对均非失真
- [x] T62 工具第一次真用就点名 11-04 的 18 条重复意图（`intent_ledger_conflict`），
      与 `d1a487d` 成因互相印证；顺便确认 11-03 上报的 `t1_unfreeze_overdue` 已自行解除
- [ ] 待拍板 3 件（questions.md 2026-11-04）：同轮内预算不重读（两路径共有，收紧会改行为）、
      T62 分支要不要合、18+2 条冲突意图留还是清
- 全量 **745 passed / 9 skipped**；门禁 断层：无；生产只读、账本 md5 与 crontab 未变
- [x] T69（Hermes 审查）三条建议全部回执：让位检查 fail-open 补 warn、LIKE 前缀口径复核、
      顺手把同形的"冷却时间戳读失败静默放行"也改成 warn（那道闸正是 11-04 P0 的唯一防线）


---

## Batch 17 · 11-05 现网 P0 跟进（主 AI 派发 · 观察期第 3 天抓出）

> 11-05 现网发现 **P0**：tick 的 `state_dir = state_root/today`（每日新建）
> ⇒ 框架每天空账户重启、不知道账本历史持仓（002192 卖单被"仓位不足"拒）。
> 主 AI 已修（dd0c2c4：固定 `live` state + init_positions 从账本导入）。
> 002192 意图已入队，**明天开盘验证执行**。

- [ ] **T71（Qoder，P1·边界工具化）**：
  - [ ] **决策时点门边界测试**：盘后入队意图（decided_at > 15:00）→ 当日
    全部 WAITING（不成交）→ **次日 bar 提交**（转次日语义）——构造测试锁定
    （防未来把"转次日"改坏成"当日强交"或"永不执行"）
  - [ ] **state 重建的 T+1 对齐**：`init_positions` 导入的持仓框架视为可卖——
    账本 `available_volume=0` 的持仓（如 300390，11-04 买）需要在框架 state
    里设 `_non_closable`——写对齐工具（重建后跑）+ 测试；本次 300390 明天
    解冻自动一致，但**工具是未来重建 state 的必需件**
  - [ ] `report-t71.md`
- [ ] **T72（Hermes，P1）**：审 T71（决策时点门测试的完备性 + T+1 对齐的
  fail-closed 语义——重建时对齐失败必须拒跑，不许"先跑着再说"）


## Batch 18 · init_positions 最后一环（主 AI 派发 2026-11-05 · 今日第 6 层）

> 今日已修（全部上线）：① state 连续（每日→固定 live）② 现金基线 ③ T+1 冻结对齐
> ④ 1d get_bar 分钟聚合（bundle 落后致 init 失败）⑤ date→datetime 归一
> ⑥ datetime 模块别名。**仍未通**：init_positions 导入的持仓在框架里为空
> （C 场景 002192 卖单仍被"仓位不足"拒）——聚合 get_bar 单测通过、key 格式
> 正确，**怀疑 Portfolio 构建时用的 data_source 不是我们的**（顺序/注册时机）。

- [ ] **T73（Qoder，P0·最后一环）**：
  - [ ] **取证**：rqalpha `main.py` 的 mod start_up 与 `Portfolio(...)` 构建的
    **先后顺序**（文件:行）——确认 Portfolio 构建时 `env.data_source` 是不是
    我们注册的 PaperDataSource；若不是，**注册时机**怎么提前（更早的钩子/
    mod 装载顺序/config 层注入）
  - [ ] **修复 + 四场景测试锁定**（用现网库副本，主 AI 已建
    `spikes/_p0_scene.py` + 四场景脚本）：A T+1 冻结拒 / B 超支拒 /
    C 正常卖成交 / D 正常买成交——**四场景全绿 = 修复完成**
  - [ ] **回归**：全量测试 + 把四场景固化为 `tests/test_init_positions_e2e.py`
    （子进程、库副本，不碰生产）
  - [ ] `report-t73.md`
- [ ] **T74（Hermes，P0）**：审 T73（顺序取证的正确性 + 四场景的判别力）
'@; git add -A; git commit -m "chore(worker): Batch 18 - T73 init_positions last mile (Portfolio/data_source order forensics + 4-scene lock-in), T74 review; today's 6 fixes all deployed" 2>&1 | Select-Object -Last 1; git push origin main 2>&1 | Select-Object -Last 1


## Batch 17/18 交付核销（Qoder · 2026-11-05，分支 `worker/t71-t73-init-positions`）

对照派发原文逐条核销（基准=Batch 17/T71、Batch 18/T73 原文与 11-04 的 Q1-Q5 批复，
不是我的实现）。细节与证据在 `report-t73.md` / `report-t71.md`。

- [x] **T73（P0·最后一环）**：
  - [x] **取证（文件:行）**：`main.py:147 mod_handler.start_up()` → `:150-151`（我们已
        设过 data_source，`BaseDataSource` 兜底不进）→ `:155 set_data_proxy(env.data_source)`
        → `:171 INIT_PORTFOLIO`（全包无监听者，`set_portfolio` 只在 `:174`）→
        `:172-176 Portfolio(config.base.init_positions)`；mod 排序见 `mod/__init__.py:68`。
        **结论：Portfolio 构建时用的就是我们的 `PaperDataSource`，"顺序/注册时机"排除。**
  - [x] **真因（不是顺序）**：`utils/config.py:213` 必经 `parse_init_positions`，而它
        `:271` 对非字符串一律返回 `[]`——引擎 venv 实测
        `parse_init_positions({'002192.XSHE':100}) == []`。`build_config` 一直给 dict
        ⇒ 框架每次建空仓账户。顺带解释了 ③④⑤ 的 `get_bar` 修复为何"单测过、现网无效"：
        `portfolio/account.py:90` 那句在生产路径上从未被执行。
  - [x] **修复**：形态（`init_positions_arg`）+ 复发哨兵（`reconcile_init_positions`/
        `InitPositionError`）+ 一条口径（`ledger_init_state`，9 项里含 `920156.BJ` 的
        交易所映射）+ T+1 冻结时机（`t1_plan`/`POST_BEFORE_TRADING`/`POST_SYSTEM_RESTORED`）
        + 指纹豁免账本派生量（Hermes T74-P1）+ 供给并集 + `prev_close` 有限性
        （Hermes T74-P2）+ `RqAttrDict` 回读陷阱 + `reset-state` 认 `live` 目录。
  - [x] **四场景全绿**（NEC 现网库副本 + 引擎 venv 子进程，`ledger=False`）：
        A 冻结拒（框架看得见 200 股、`closable=0`、拒单原文"可平仓/行权量为 0.0"）/
        B 超支拒（"当前资金: 50000.00，所需 52583.67"——用的账本现金不是框架默认 10 万）/
        C 卖成交（002192 100@47.30，费用三分量齐）/ D 买成交（000858 100@75.10）。
        另加"同状态目录跑第二遍 ⇒ 框架比账本少仓就拒开"一条（T72 的 fail-closed 审点）。
  - [x] **回归 + 固化**：`tests/test_init_positions_e2e.py`（一份代码两跑法：pytest 与
        脚本；无 rqalpha 即 skip，子进程 + 账本副本，不碰生产）、
        `tests/test_init_align_t73.py`（15）、`tests/test_decision_gate_t71.py`（5+9）、
        Q5（9）、Q1（1，做过变异验证）。全量 **806 passed / 11 skipped**，
        `wiring_audit` 退出码 0。
  - [x] `report-t73.md`
- [x] **T71（P1·边界工具化）**：
  - [x] **决策时点门边界测试**：当日不强交 / 到点必须交（含 5 分钟对齐空档）/
        决定后无 bar 保持 WAITING / `now == decided_at` 边界 / 解不出时刻不门控。
        派发设想的"次日提交"半段**与 `expire_stale` 打架**，按现状钉住并上报 **Q6**
        （现网 `002192_SELL_100@15:09:20` 明天会被 expired，不是被执行）。
  - [x] **state 重建的 T+1 对齐**：做成"会话内自动对齐 + 三道 fail-closed"而不是
        "重建后记得跑的工具"（工具有被忘记的固有概率）：`t1_freeze_plan` 只加不减、
        `T1FreezeMissing` 会话闸（无留痕就不落账）、事件挂不上就拒开、
        少仓就拒开；运维侧 `ledger reset-state --only rq_session_state` 现在会挪开 `live`。
  - [x] `report-t71.md`
- [x] **11-04 批复里"已批未做"三件（本轮一并落地）**：
  - [x] **Q1（批：改）**：`engine/runner.py` 预算改每条意图现读；测试
        `test_daily_budget_applies_inside_the_same_round` 在旧实现下实测变红
        （两笔 BUY 都成交），改后 13 passed。
  - [x] **Q4（批：跑）**：补齐"大上下文 × max_tokens=1200"格（1 次云端请求、
        `provider._request` 直调、账本副本、不写 op_log，md5 前后同值）
        ⇒ 66.5s / prompt 45,364 / completion 512 / `finish=stop`。
        **它修正了 T63 的结论**：固定小预算下大/小上下文差 38.2s（-57%），
        不是"上下文不是主因"——两个变量都真实，小预算下上下文的影响才被暴露。
  - [x] **Q5（批：给）**：`m3_verify.waiting_grade` 0/2/8 取样、阈值 ≤2 green /
        >2 warn / >5 red，按**单只最大滞后天数**判；green 也写天数与只数。
- [ ] **等主 AI 的 1 件**：**Q6**（`questions.md` 2026-11-05 节）——盘后做出的决定
  次日到底执行还是过期。改了交易语义，我不擅自动手；批"转次日"我就按 Q6 里的
  改法落地，批"维持过期"我一字不改，**但 Batch 17 那句"明天开盘验证执行"需要换成
  "明天盘中重新入队验证"**。
- **另外两件是告知**：① 部署前必须先停 `rq tick` cron 再挪开 `var/rq_state/live`
  （`init_positions` 只对新建 state 生效，续跑跳恢复的是那本空仓账户；现在这条会**响**
  而不是静默）；② `docs/WORKER.md` 末尾混进了一段 PowerShell 派发命令文本
  （`'@; git add -A; git commit -m "chore(worker): Batch 18 …`），是 Batch 18 那次
  heredoc 收尾泄漏，属主 AI 的派发记录，我没代改。

---

## Batch 19 · T73 后收尾（主 AI 派发 2026-11-05 晚）

- [ ] **T75（Qoder，P2）T74 残留两项**：① 1d 聚合 prev_close 的 NaN 断言
  （回退前一日日线）；② 代码→交易所映射前缀覆盖测试（6/0/3/688/8——
  北交所当前不在池，防未来纳池踩坑）。`report-t75.md`
- [ ] **T76（Hermes，P1）**：审 T75 + **明天生产验证的观察清单**
  （002192 顺延执行/新意图/四场景在生产 tick 的表现）——产出
  `report-t76.md`（开盘后跑）
- [ ] **T77（Qoder，P1·明天开盘验证件）**：生产 tick 首跑后核对：
  ① 002192 顺延意图的执行结果（成交/拒单及原因）；② init 修复后框架
  持仓对齐（m3 verify 全项）；③ 当日新意图全链。**只读核对 + 报告**
  （不改生产）


---

## Batch 20 · M4 收尾全部排布（主 AI 派发 2026-11-05 晚 · 用户指示"收尾交给员工"）

> **M3 验收标准（文档 §5）**：一周观察 + 面板/审计完整。当前观察期第 4 天。
> **M4 验收标准（主 AI 定，全部满足才签字关闭 M3）**：
> ① 观察期通过（连续 5 个交易日无未归因异常，或用户批准的压缩口径）；
> ② 每日核对全绿（T77/T80 的核对清单：002192 顺延执行/init 对齐/新意图全链）；
> ③ **parity/verify 永久门禁进 CI**（独立步骤、退出码可见）；
> ④ 文档闭环（§5.10 对齐 + AGENTS + migration-m3 + 观察报告）；
> ⑤ T81 审查无 P0。

- [ ] **T78（Qoder，P0·M4-③）永久门禁进 CI**：`m3 verify` + `test_init_positions_e2e`
  四场景 + wiring_audit 固化为 `.github/workflows/test.yml` 的**独立步骤**
  （退出码非 0 直接告警）；`report-t78.md`（CI 配置 diff + 本地复跑证据）
- [ ] **T79（Hermes，P0·M4-④）文档闭环**：
  - [ ] `refactor-plan` §5 M3 行**对齐实现**（文档写"rqalpha 常驻一天一进程"，
    实现是**队列模式**：engine 每分钟判定入队 + rq tick 每 5 分钟执行——
    写明偏离原因（R2 裁决：1d 会话做不了盘中实时）+ 新增 §5.10 实现现状）
  - [ ] AGENTS 部署节更新（rqalpha 底座的操作面：rq tick/意图队列/m3 verify/
    回退开关一行说明）
  - [ ] `migration-m3.md` 补"观察期每日核对记录"模板 + 观察报告框架
  - [ ] `report-t79.md`（改动清单 + 无矛盾自查）
- [ ] **T80（Qoder，P1·M4-②）每日核对自动化**：T77 的核对项做成
  `cli m3 daily-check`（只读：002192 顺延执行结果/init 对齐/新意图全链/
  m3 verify 全项）+ 每日 cron 或手动清单；`report-t80.md`
- [ ] **T81（Hermes，P0·M4-⑤）收尾审查**：审 T78/T79/T80——门禁**真跑**
  （不是"配置写了"）、文档**无矛盾**（refactor-plan/AGENTS/migration-m3 三处
  对同一事实的表述一致）、观察报告框架的**判别力**（红/绿/黄的口径）；
  `report-t81.md`，P0 → questions.md
'@; git add -A; git commit -m "chore(worker): Batch 20 - M4 wrap-up fully assigned (T78 CI gate, T79 doc closure incl M3 queue-mode alignment, T80 daily-check automation, T81 review); M3 sign-off criteria fixed" 2>&1 | Select-Object -Last 1; git push origin main 2>&1 | Select-Object -Last 1


## Batch 19/20 交付核销（Qoder · 2026-11-05 晚，分支 `worker/t75-t80-wrapup`）

对照派发原文逐条核销（基准=Batch 19 的 T75/T77、Batch 20 的 T78/T80 与 M4 五条验收标准、
`questions.md` 11-04 的 Q6 批复），不是拿我的实现反推拍板。
证据在 `report-t75.md` / `report-t78.md` / `report-t80.md`。

- [x] **T75（P2·T74 残留两项）**：
  - [x] ① **prev_close 的 NaN 断言（回退前一日日线）**：新增纯函数
        `store.aggregate_day_from_minutes`（`data_source.get_bar` 的 1d 分支只剩一次调用），
        非有限 ⇒ 回退"上一交易日末根分钟 close"+ 同一个 `bands.limit_prices` 现算带；
        退无可退才失败并写 `store.problems`。测试 4 条（含"回退值必须是上一交易日的
        末根"与"不许返回全零假 bar"）。抽到 `store.py` 的唯一理由：那里不 import
        rqalpha，CI 里能真测——否则这条永远只有生产机能碰。
  - [x] ② **前缀覆盖测试（6/0/3/688/8）**：`test_order_book_id_prefix_coverage` 把
        Hermes 点名的六个前缀 + 北交所 920 段钉在 `store.to_order_book_id` 与
        `markets.order_book_id` **同值**上；另加 `test_bj_symbol_survives_the_init_chain_loudly`
        （实测 bundle `.BJ`=0 只 ⇒ 期初如实 `unsupported` 剔除并留名字，
        同时被 `T1FreezeMissing` 与 daily-check 豁免，不产生假红）。
  - [x] `report-t75.md`
- [x] **T78（P0·M4-③）永久门禁进 CI**：
  - [x] `.github/workflows/test.yml` 新增三步（`daily-check` 门禁自检 / 钱类合规契约 /
        四场景步骤），每步独立退出码；wiring_audit 保持原独立一步。
  - [x] `m3 verify` 侧：新增 `tests/ci_gate_selfcheck.py`——跑真 CLI、真退出码，
        四条断言含"健康基线必须无红"与"**造一个必须红的现场 ⇒ 非零退出**"
        （门禁不会失败就不是门禁）。
  - [x] `test_init_positions_e2e` 四场景：CI 里跑不动是事实（rqalpha/bundle/当日分钟线
        三样都没有，硬塞只得到"永远 skip 的绿色步骤"=假绿），因此挂在**生产机每日实跑**
        （`deploy/daily-check.sh`，`PT_RUN_SCENES=1` 默认开）；CI 仍保留该步并用 `-rs`
        把 skip 原因打出来。边界与若要真进 CI 的代价写在 `report-t78.md` §5。
  - [x] 彩排证据（现网候选树、只读）：`daily_check exit=3 / scenes exit=0`，
        两本生产库 md5 前后同值；彩排本身抓出两个"门禁谎报"洞（JSONL 全 null、
        成功时仍报 1），都已修并各自成一条 commit。
  - [x] `report-t78.md`（含 CI diff + 本地/NEC 复跑输出）
- [x] **T80（P1·M4-②）每日核对自动化**：
  - [x] `paper_trading/utils/daily_check.py` + `cli m3 daily-check`：m3 verify 全套
        + `init_align`（框架账户=账本同源）/ `carry_over`（Q6 顺延有没有兑现）/
        `intent_chain`（当日意图闭环）；退出码 0/1/3 与 `m3 verify` §5.6 同一把尺子。
        队列空时 `init_align` 判 **skip 不判红**（报警不许失真）。
  - [x] cron 草稿 + `deploy/daily-check.sh`（JSONL 一天两行，供 T79 观察报告聚合）。
        **crontab 一行都没动**，装法写在报告里。
  - [x] 现网只读实跑（§2 of report-t80）：`init_align` 如实红——现网跑的是 main
        `7cd31a5`，**T73 修复尚未部署**，15:52 那份 live evidence 里没有对齐留痕。
  - [x] `report-t80.md`
- [ ] **T77（P1·明天开盘验证件）**：**必须等 11-06 开盘后有真会话才能核**，
  今晚能交付的是命令与判据（都已就绪并彩排过）：
  `deploy/daily-check.sh`（或 `cli m3 daily-check --json`）看 `init_align` 是否转绿、
  `carry_over` 里 `002192_SELL_100@2026-11-05T15:09:20` 的结论、
  `intent_chain` 当日分布。**前提是主 AI 先部署本分支并把 `var/rq_state/live` 挪开**
  （`init_positions` 只对新 state 生效；不挪则每一跳都会被少仓校验响亮拒跑）。
- [x] **Q6 批复落地（盘后决定转次日）**：`queue.is_carried` —— `created_at` 时刻
  `>15:00` 且 `day` 正是那天的**下一个交易日**才顺延；日历答不出⇒不顺延（保守）。
  `expire_stale` 改成同一判据的单一口径，`carried_ids` 供报告，`rq tick` 输出
  `carried` 字段（顺延必须说出来，不能悄悄留着）。测试 4 条：盘后转次日 /
  盘中照旧过期 / 只顺一天 / 日历不可信时不过期；`tests/test_decision_gate_t71.py`
  的文件头也随之改成"四向都钉住"。
- [ ] **新发现待裁决 Q7（钱类）**：`nav_history` 同一业务日被写两行
  （现网 11-05：`rq-nav` 09:32 + `nav:close` 16:30；11-04 只有 09:32 那一行）。
  两条缺陷互相绊脚：D1 幂等标记不统一（旧线只查 `nav:close`，不看 `rq-nav`/
  `nav_history` 当天有行）；D2 `rq tick` 盘中任意一跳就写"收盘 NAV"，价取
  `daily_bars_raw` 里 ≤今日的**最后一根**（盘中⇒昨天收盘）⇒ 净值序列里出现
  按昨价估的"收盘"行，而回撤基线读的就是它。
  **为什么我不各修一半**：只修 D1 会让盘中那条昨价行成为当日唯一 NAV，
  16:30 的收盘 NAV 反而被让位闸挡掉——比现在更糟。三个可选项与倾向写在
  `questions.md` Q7。现在 `m3 daily-check` 每天会把它报成钱类红（退出码 3），
  所以这条不会烂在没人看见的地方。

---

## Batch 21 · 收尾冲刺（主 AI 派发 2026-11-12 · 目标：尽快稳定、无缺漏）

> 现状：M3 观察期第 5 个交易日（明天"一周"达标）；Q6（转次日）+Q7（NAV 双写）
> 已修并部署（920aaa3）；T75/T78/T79/T80/T81 已交付（836 passed）；
> daily-check cron 已装（15:30）。**M3 签字四条件**：① 观察期通过
> ② 每日核对全绿 ③ 门禁进 CI ④ 文档闭环（T79）⑤ T81 无 P0。

- [x] **T82（Qoder，P0·验证件）明日开盘验证**：**主 AI 补做完成**
  （Qoder 用量耗尽后由主 AI 接管验证；证据见 `m3-observation-report.md` §9）：
  - [x] **意图执行恢复**（Q6）：11-13 三条 executed、11-16 两条 executed——
    11-06 以来首次真实盘中执行成功
  - [x] **NAV 单行**（Q7）：11-13 nav_history 恰 1 行 97,934.65（D2 漏洞当天
    修复后结构生效；中途暴露的查错库/残留标记两洞同批清理）
  - [x] **daily-check 全项**：11-16 15:30 cron 自动实跑 rc=1（唯一红 raw_gate，
    裁决 A 后降 warn）→ 复跑 **0 红 / rollback_required=false**
  - [x] **新意图全链**：入队→分钟会话→落账→rq:fill 留痕全通（11-13/11-16）
- [ ] **T83（Qoder，P0·M4-④）观察报告**：`docs/m3-observation-report.md`——
  一周观察的数据汇总（每日 verify/daily-check 结果、成交/意图统计、
  异常与关闭）+ **M3 验收结论**（对照 §5 验收标准"一周观察 + 面板/审计完整"）
- [x] **T84（Hermes，P0·终审）M4 无缺漏终审**：**2026-11-16 补做完成**
  （Hermes 未交付，主 AI 派子代理只读核查）——7 项核查全 PASS，2 个 PARTIAL
  已闭环（migration-m3 残留"一天一进程"×2 已修；init_positions e2e 本地
  skip 属环境性、生产 daily-check 实跑四场景全绿）。产出 `report-t84.md`
- [x] **T85（Qoder，P1）T81 P2 三项收口**：daily-check 判别力补强
  （check_intent_chain 的一致性断言 / carry_over 的未顺延过期意图 /
  第三项按 T81 报告）——已交付（`report-t85.md`，`test_t85_check_power.py`）

## 2026-11-17 · 突击修复（主 AI 亲做，签字后第 2 个交易日）

- [x] **T86 条件单队列闭环（P0·钱类相邻）**：`queued_rq` 不在 `STATUSES`
  ⇒ 每次触发抛 `ValueError`（自 11-06 日志窗口起 **125 次崩溃**，11-17 当日 24 次），
  条件单停在 armed（次日重复买入）、
  同跳后续条件被跳过、成交后不落定。修复：白名单 + `apply_outcomes` 闭环
  （executed⇒filled / rejected⇒rejected）+ 面板标签 + daily-check 两项
  （`cond_loop` 红 / `engine_crash` 黄）——`7d35292`；生产 #98 按 `fills#32`
  补记 filled（`op_log[cond:close]` 留痕，备份 `cond-close-backup-20261117.db`）
- [x] **收盘 NAV 到点判据对齐现网（假红）**：`CLOSE_NAV_DUE` 18:05 → **21:10**
  （nav-close cron 20:50）——此前 18:05–20:50 每次核对都报钱类红+要求回退
  （11-17 20:27 实测）——`ef0a18d`

## Batch 22 · 独立运行能力（M3 签字后第一个里程碑）

> 用户方向（2026-11-16）：子项目应独立于母库工作——内置基础交易策略
> （不依赖母库/不依赖 AI 计划也能决策），同时兼容自定义交易策略
> （BaseStrategy 子类 + 配置注入）。现状：`BaseStrategy`/`MACrossStrategy`
> 已在，但**装配是硬编码**（`cli.py:196`、`main.py:50`），无注册表/无参数注入/
> 无自定义加载契约；规则引擎+队列模式已让系统无计划独立成交（11-16 实证）。

- [x] **T87 策略契约与注册表**（2026-11-20）：`BaseStrategy.params_schema` + 
  `strategy/registry.py`（`build`/`build_all`/`build_from_config`/`load_specs`），
  未知类/未知参数/类型/越界/构造失败/重名全部 `StrategyConfigError`。
- [x] **T88 配置注入与默认装配**（2026-11-20）：`config.yaml strategy.strategies`
  + `strategy.local.yaml` 优先；`TradingBridge` / `main.py` 改注册表装配；
  空配置回 MA5/20；坏配置启动失败并写 `op_log[strategy:config]`。
- [x] **T89 自定义策略加载契约**（2026-11-20）：`pkg.Module.Class` 仅限已安装包
  或 `PAPER_TRADING_STRATEGY_PATH` 白名单；非子类/导入失败/越界目录拒绝；
  文档写明"不得直接下单"（`docs/strategy-contract.md`）。
- [x] **T90 内置基础策略集**（2026-11-20）：新增 `breakout`（20 日高突破 /
  10 日低跌破）与 `rsi_zone`（RSI 穿越 30/70），只吃本地日线；文档给离线
  dry-run 样例（`--scheme general run --dry-run`，无母库/无 LLM）。
- [x] **T91 文档与回归**（2026-11-20）：`docs/strategy-contract.md` + 
  `tests/test_strategy_registry_t87.py`（18 条）；全量套件含新增用例。

## Batch 22 追加 · 11-18 事故派生（2026-11-19）

> 事故本体（`rq:fill` 幂等键缺业务日）已由 `01f512f` 当日修复并复盘在
> `docs/incident-2026-11-18.md`。以下两项是复盘时暴露、但**不属于**当日
> 止血范围的结构缺口。

- [x] **T92 条件单僵尸收口**（2026-11-20）：`queue.expire_stale` 命中
  `rule_ref=cond:<id>` 时同步把 `queued_rq` 条件单标 `expired`，detail 写
  `expired_why/expired_on`；`daily_check.check_cond_loop` 增加"`queued_rq`
  创建超过 3 天"的 warn（无今日触发也报）。验收：`test_cond_expire_t92.py`
  5 条（过期落定/armed 不动/非 cond 不动/僵尸 warn/无僵尸 green）。
- [x] **T93 "活着但没干活"探针**（`bb7ff9d`）：11-18 每跳都以 0 退出、心跳正常，
  而 `InitPositionError` 在 `rq_tick.log` 刷了 142 次、全日 0 成交——现有
  `engine_crash` 只扫 `engine.log` 且只认 `crashed` 关键词。已加 daily-check
  `tick_stall`：按行首日期只取当天段，扫 `InitPositionError` / `IdleSpin`，
  命中记 **warn**（钱没动、不触发 rollback，但收盘报告里必须出现）。
  验收：4 条单测覆盖"今日命中/IdleSpin/历史不误报/无日志"；11-19 回放
  11-18 日志应报黄。（"交易时段 ≥N 跳 0 成交"那半条不在本次范围——它本质上
  是资金/意图口径，`intent_queue` + `tick_stall` 已能定位。）

- [x] **T94 观测三修**（2026-11-19 晚，11-19 运行日复盘中暴露）：
  ① **会话证据逐份留存**：一天多场会话（11-19 = 09:32 两笔 + 09:47 一笔）
  旧实现共用一个 `evidence_<日>.json`，后一场覆盖前一场。改为
  `evidence_<日>_<HHMMSS>.json` 每场一份 + `evidence_<日>.json` 别名；
  `daily_check.latest_evidence` 别名缺失时回退读当天最新一份（不再假装没留痕）。
  ② **看门狗窗口首跳宽限**：11-19 09:00 固定假报「engine 应跳未跳 61,259s」。
  判定改为 `min(距上次心跳, 距窗口起点)`：09:00:02 只算迟到 2s，09:06 仍未跳
  才报 stale（真停滞不被洗白）。
  ③ **日历不知道的历史日不许当交易日**：质量检查回看约 90 天，而日历缓存只留
  最近 45 天（`min_date=2026-09-30`），2026-09-25 中秋被 44 个标的各报一次缺口。
  新增 `calendar_knows()`（双向覆盖判断），质量缺口扫描只统计"知道"的日期；
  `HISTORY_TAIL_DAYS` 45 → 120，让之后的同步覆盖完整回看窗口。
  **注意**：停滞（stale）扫描**不能**跟着裁剪——2024 年的旧数据在覆盖窗外被
  算成 0 天就永远不报（NEC 实测两条例用回退即红）。两种语义已拆开：
  `_trading_days_between(require_known=...)`。
  验收：`test_evidence_t94.py` + 心跳/质量新增 7 条；全量 904 passed / 13 skipped。

- [x] **T95 面板 P0（结果视图）**（2026-11-19 晚）：把净值从表格升级为收益曲线，
  并把"今天怎么样"放到第一屏。**设计契约见 `docs/ui-iteration-20261119.md`**，
  代码改动只在 `dashboard.py`（只读、零新依赖、纯 SVG）：
  ① 5 张 KPI（总资产/今日盈亏/累计收益/最大回撤/仓位）；
  ② 收益曲线三种模式（总资产/收益率/回撤），同日去重、缺日虚线 + 覆盖度徽标、
     初始资金基准线、悬浮明细；
  ③ "今日/系统"卡（成交/条件单/意图/体检/健康）；
  ④ 持仓表加名称/占比/持仓天数/距峰值/10 日迷你走势；
  ⑤ 净值明细表折叠保留；移除 emoji（设计规范）。
  指标口径全部在服务端（`/api/performance`、`/api/overview`），前端只画；
  生产实测：26/34 个交易日有 NAV、缺 8 日、MDD 6.36%、仓位 51.8%。
  验收：`test_dashboard_perf_t95.py` + 页面门禁；三档宽度/深浅色截图。

- [x] **T96 计划新鲜度**（2026-11-20 与面板 P1 同批）：不再用 `max(asof)` 放行，
  改为逐只 K 线末根日期 + **今日**覆盖率（运行时计划/决策的既有契约是"定稿到
  今天才做"，本次只修 max 掩盖，不放松成 T-1）：
  - `freshness_of()`：`{required,fresh,total,coverage,oldest,stale,holdings_stale,per_symbol}`；
    阈值 `FRESH_COVERAGE_MIN=0.80`，持仓**全部**必须新鲜；过线但个别候选陈旧
    的直接剔出 prompt（`dropped`）。
  - 覆盖率不达标：不动模型，`ai:plan` 记 `skipped=no-fresh-data`（面板流水可见
    "计划跳过：数据覆盖不足 x/y，最旧 …"），下个 tick 重试。
  - `ai:plan`/`ai:decide` 都把 `freshness` 写进 plan JSON / op_log；面板运维页
    展示"最新计划 + 数据截至 + 当日覆盖 + 持仓陈旧"。
  验收：`tests/test_freshness_t96.py`（覆盖率/持仓陈旧/缺失 bar/空池）；
  既有 `test_tick_plan_waits_for_today_data` 继续通过（T-1 整池仍按不新鲜拒）。
  未做：17:00 全池 qfq sync——先看覆盖率暴露后是否仍需要。

- [x] **T97 面板 P1（任务视图）**（2026-11-20，与 T96 同批）：
  - 顶部 `总览 / 交易 / 运维 / 控制台` 四 tab，hash 路由（`#/trading` 等），
    `[data-tab]` 控制显隐；KPI/健康条常驻，不漏告警。
  - 总览：P0 的曲线/KPI/今日卡/持仓/净值明细；交易：订单、**新意图队列**、
    条件单；运维：**心跳卡 + 今日体检 + 最新计划/新鲜度** + 数据来源 + AI 流水；
    控制台：方案、运行时刻、规则引擎、AI 问答、模型设置。
  - 后端新增 `/api/intents`（limit 安全夹取）；`/api/overview` 增加
    `health.checks`（四心跳状态）与 `plan`（最新计划 + freshness）。
  - 验收：页面门禁加 tab/意图/运维断言；`/api/intents` 接口用例；
    715 窄屏四 tab 无横向溢出。

- [x] **T98 面板 P2：已实现盈亏 + 交易统计**（2026-11-21，`aae502f`）：
  `/api/performance` 增加 FIFO 口径 `realized_pnl/fees_total/closed_trades/
  win_trades/lose_trades/win_rate/unmatched_sell_volume`；历史重建卖出没有
  匹配买入时只报量、不算收益（不拿 0 成本虚增）。生产 11-20：已实现
  −3,100.10、费用 242.81、3 胜/10 负、无未匹配。验收：
  `tests/test_dashboard_perf_t95.py`。

- [x] **T99 面板 P2：今日分时**（2026-11-21，`0bffba9`+`cee7130`）：
  `GET /api/intraday` 从当前账本反推目标日开盘（先反推目标日之后成交，再反推
  当日成交），09:30 用上一交易日 raw 收盘估值，之后按 5 分钟线逐点，成交时间
  ≤ 当前 bar 时生效；`reconstruction_ok=false` 显式"需核账"；无分钟线
  `available=false`，默认请求周末自动回退最近交易日并返回 `fallback`。
  面板总览新增分时卡（纯 SVG + 悬浮），2026-11-21 布局调整：上移到主收益曲线
  之后、净值明细/持仓之前。验收：`tests/test_intraday_t98.py`；生产 11-20
  49 点、起点 95,800.39、终点 95,470.19，与收盘 NAV 一致。

- [x] **T100 面板 P2：CSV 导出**（2026-11-21，`2d7d6e8`）：
  `GET /api/export.csv?type=performance|nav|positions|orders|fills|intents|cond`
  （只读，UTF-8 BOM + attachment，limit 默认 5000/最大 20000，未知 type 400）；
  收益曲线/净值/持仓/订单/意图/条件单标题行统一 `CSV` 小按钮。验收：
  `test_dashboard_perf_t95.py::test_export_csv_endpoints` + 页面门禁。

- [x] **T101 执行顺序修复（11-23 计划 #28 事故）**（2026-11-23）：
  `hold` 条目占满单轮处理上限，导致计划里的 `sell 000426 400` 和
  `buy 600519 100` 被静默丢弃；同计划挂的 `buy 000426` 条件单反而成交，
  方向与计划相反。修复：① 执行前固定排序 卖 → 买 → hold（全方案，上限语义
  不变）；② `_arm_conditions` 拒绝"同批卖出动作 + 同标的买入条件"的冲突。
  复盘见 `docs/incident-2026-11-23.md`；验收：`tests/test_agent.py` 两条新增
  （交易不被 hold 挤掉 / 冲突条件落 rejected）。

- [x] **T102 交易动作终态门禁**（2026-11-23，`action_funnel`）：
  daily-check 新增一项：当日 `agent_decisions` 里每条 buy/sell 必须以业务原因
  结束（入队/成交/风控拒绝…）；"超出单轮处理上限""未知动作"或无终态 ⇒ 红。
  事故当天的卖单正是停在这个状态而核对全绿。验收：
  `tests/test_daily_check_t80.py`（丢单红 / 业务拒绝绿 / 空终态红）。
  同日沙箱复验：隔离副本投 `SELL 000426 100`，`rq tick` 正常消费并成交
  @18.81，现金 90,995 → 92,870.04069，生产账本 md5 未变
  （见 `docs/incident-2026-11-23.md` §8）。

- [x] **T103 第二实例面板修复**（2026-11-24，母合并树 :8081）：
  ① **内置方案切换免口令**：`mother`/`general` 且不改自定义指令属于低风险写；
  此前第二实例与主实例是不同 origin，localStorage 里的 admin_token 不共享，
  切方案时反复索要 API Key，而第二实例 `secrets.local.json` 只存 admin_token
  （无 provider Key 时接管也失败）。`custom` 或任何 instruction 变更仍要口令
  （自定义指令会进 prompt，属注入面）。
  ② **`/api/intents` 兼容旧线实例**：母合并树没有 `rq_intents` 表，旧代码
  直接 500；现在返回 `{"ok":true,"data":[],"unavailable":"..."}`。
  验收：`tests/test_dashboard.py` 新增 3 条（免口令边界 / 内置切换 200 与
  custom 403 / 缺表降级）；AGENTS 面板口令规则同步补例外说明。

- [x] **T104 母项目接口探针**（2026-11-24）：新增 `integration/probes.py` +
  `python -m paper_trading.cli data contract --json`（只读）：
  - `strategy`：`screening_result.ai_trade_strategy` 的列/JSON 键/signal/confidence
    形状（JSON 字符串与 dict 都认；坏 JSON/未知 signal 报错）；
  - `sector`：`stock_snapshot(code, sector, snapshot_date)` 覆盖度/NULL；
  - `benchmark`：`benchmark_daily` 的 5 个契约键（`sh000300`/`sh000922`/
    `000001`/`399001`/`399006`）最新日期与缺失键。
  形状错误 exit 3，新鲜度单独用 `stale` 表达；母库不可读三组都
  `available=false`，不抛异常、不写母库。
  契约文档 `docs/mother-interface.md` §6；面板取舍
  `docs/panel-information-architecture.md`。
  验收：`tests/test_mother_probe_t104.py` 9 条。

- [x] **T105 CSI300 基准曲线（I1）**（2026-11-24）：
  `GET /api/benchmark` 只读母库 `benchmark_daily.sh000300`；与 NAV 按**首个共同
  交易日**归一化，返回组合/基准/超额序列、基准 MDD、`asof/stale`；共同日 <2 或
  母库不可用 → `available=false`，不画假线。
  面板：累计收益率模式叠加沪深300虚线（tertiary `5 4`）；覆盖度徽标显示基准
  `asof/stale`；累计收益卡显示“超额 vs 沪深300”；悬浮显示基准/超额。
  验收：`tests/test_dashboard_benchmark_t105.py` 4 条；全量 **1009 passed /
  13 skipped**；生产实测 `sh000300` asof 2026-11-23、28 个共同交易日、
  组合 −2.29% vs 基准 −8.81%、**超额 +6.52pp**、基准 MDD 9.25%、0 console error。

- [x] **T106 行业分布（I2）**（2026-11-24）：
  `GET /api/sectors`：持仓市值按行业聚合（未知排最后），返回总市值/权重/覆盖度；
  `integration.mother.sectors` 只读 `stock_snapshot(code,sector,snapshot_date)`，
  NULL/缺行保持 None（按“未知”），母库不可用 `available=false`。
  面板：持仓之后新增纯 SVG 行业条形（>8 个合并“其他”），显示 asof/stale + 覆盖 x/y。
  验收：`tests/test_sector_t106.py` 4 条；全量 **1013 passed / 13 skipped**；
  生产实测 6 个行业、覆盖 **8/8**、合计 **90,420** = 持仓市值；有色金属 51.33%、
  基础化工 15.54%、生物制药 10.93%、酒店旅游 10.25%、金融 9.57%、农药化肥 2.38%；
  800px 无页面横向溢出、0 console error。

- [x] **T107 P2 收尾：成交记录 + 契约探针上屏（I3）**（2026-11-24）：
  交易页新增**成交记录**（`/api/fills`，6 列：时间/方向/股票/股数/价格/费用）+ CSV；
  旧库/空库缺表返回空列表 + `unavailable`，不再 500。
  运维页新增**母项目契约**卡：`/api/contract`（30s 缓存）展示
  strategy/sector/benchmark 的 `ok/stale/asof/统计/问题`；探针失败显式不可用；
  基准统计收窄，问题列可见。
  验收：`tests/test_contract_t107.py` 3 条；全量 **1016 passed / 13 skipped**；
  生产实测 contract 3 组 OK（asof 11-23）、fills 30 笔、800px 页面无溢出、
  contract 表 687/687 无内滚、fills 721/721、深色主题正常。

- [x] **T108 可靠性与发布治理（I4 部分）**（2026-11-24）：
  - **影子对账退役**：`m3_verify.SHADOW_PARITY_ENABLED=False`；缺 `parity:diff`
    由每日 warn 改 **skip**（双轨交叉验证由 `intent_chain` 意图↔账本、
    `action_funnel` 动作终态承担）。要恢复双轨：改 True + 装 15:45 cron。
  - **GitHub 保护**：`main` 禁强推/禁删（`enforce_admins=true`，普通 push 不受影响）；
    `v*` tag ruleset（deletion / non_fast_forward / update，active）。
  - **部署抗中断**：本次不改母项目 `deploy.sh`（母侧发布工具）；操作口径改为
    “gate 输出落远程文件可续读”，待母侧排期再改脚本。
  - **未做（用户决定）**：母项目上游只读 / MERGE_GUIDE 禁止反向推条款。
  验收：`test_m3_verify_t46.py` 新增退役用例；`gh api` 返回
  `force=false / del=false / admins=true`；tag ruleset active；
  全量 **1017 passed / 13 skipped**。
  生产 daily-check（11-24 03:44）：`ok=true`，`parity_trace=skip`（退役生效），
  其余 warn 为盘前无成交/无 NAV/无分钟线/母库参照滞后。

- [x] **T109 v0.11.0 发布**（2026-11-28）：面板 P2 收口（I1 基准 / I2 行业 /
  I3 成交+契约卡）+ 第二实例修复 + T101/T102 + 影子对账退役 + 仓库保护。
  发布前置 **11-24..11-27 四个收盘链 0 红**、NAV 每日恰 1 行、`action_funnel` 无红；
  全量 **1017 passed / 13 skipped**。tag `v0.11.0` + GitHub Release；:8080 已部署；
  母项目 :8081 仍 v0.10.1，vendor 待母侧排期。

- [x] **T110 策略健康度（I5a）**（2026-11-28）：
  `strategy/health.py`：共同交易日窗口，组合/基准/超额、20 日超额、窗口回撤、
  换手（成交额/平均 NAV）、费用拖累；`classify` → healthy/watch/demote。
  CLI `strategy health [--window 60]`；运维页“策略健康”卡 + `/api/strategy-health`
  （30s 缓存）。**只读建议，不直接改交易**；自动降级在 I5b 接入。
  验收：`tests/test_strategy_health_t110.py` 5 条；全量 **1022 passed / 13 skipped**；
  生产实测窗口 09-28..11-27（32 日）：组合 −3.00% / 基准 −6.40% / 超额 **+3.40%**，
  20 日超额 **−5.14%** → `demote`（只观察）、回撤 9.13%、换手 366.72%、费用 32.0bp。
  **定位：只读 / advisory，不自动拦买**；11-30 计划 #32 的买单不受影响；
  `enforce` 是用户显式策略（见 `docs/ai-autonomy.md`）。

- [x] **T112 健康度进 AI 上下文（I5c-1）**（2026-11-28）：
  `llm_context` 新增 `strategy_health`（health/recommendation/reasons/window/
  metrics/stale/note）；`TRADER_SYSTEM` 第 12 条声明 **advisory**：
  `demote` 时必须在 summary/reason 说明“继续/放缓/停手”，框架不自动拦买；
  健康度失败不拖垮上下文（`available=false` + reason）。
  验收：`tests/test_health_context_t112.py` 3 条；全量 **1028 passed / 13 skipped**；
  生产 `llm_context` 实测包含 `strategy_health`（不调用 LLM）。

- [x] **T113 health_policy（I5c-2）**（2026-11-28）：`agent.health_policy`
  `off/advisory/enforce`，默认 **advisory**；`enforce` 且健康 `demote` 时：
  - 计划阶段新买入进 `actions_rejected`；
  - 执行阶段买动作拒绝（**卖出/持有正常**）；
  - 买入条件不挂（`arm_rejected`）；
  - 健康不可用时 **fail-open**（健康是参考数据，不因基准源缺失冻结买入）。
  配置三件套（`config.yaml` + `utils.config` + `cli.AgentConfig`）+ 校验测试；
  验收：`tests/test_health_policy_t113.py` 5 条；全量 **1033 passed / 13 skipped**。

- [x] **T111 默认通用策略（I5b）**（2026-11-28）：把旧默认 MA5/20 更新为
  **MA20/60 + 趋势/质量/风险**的通用中线手册（10–30 个交易日）：
  - `strategy/general_playbook.py` 的 `GENERAL_RULES` 是唯一真相源；
    `general` 方案 title/desc/signal/exits/rules 同步；
  - `SCHEME_TMPL` 新增 `{rules}`，`_scheme_txt()` 把手册注入 AI prompt；
  - `config.yaml` / CLI / main / `utils.config` 的 fallback 窗口统一 20/60；
  - 默认是基线，可被 `custom` 覆盖；健康度仍 advisory，不自动拦买；
  - 验收：`tests/test_general_strategy_t111.py` 3 条；全量 **1025 passed / 13 skipped**；
    生产 `TradingBridge.strategy` 为 `CompositeStrategy(ma_cross)`、内层 MA20/60，
    下一次计划（12-01）使用新默认。

- [x] **T114 多策略资金分配（I5c-3 / A3）**（2026-11-28）：
  `strategy/allocation.py`：`strategy.allocations` 权重（空=旧行为）、
  额度=`weight×NAV`（累计净买入成本口径）、`AllocationBook` 持久化已用额度；
  计划阶段裁超额买入 + 执行阶段统一闸；卖出/持有不受限；配置后买入缺
  `strategy` 拒单；非法权重/未知策略启动失败并写 `op_log[strategy:alloc]`。
  `llm_context.strategy_allocations` + `strategy allocations` CLI。
  验收：`tests/test_allocation_t114.py` 18 条。

- [x] **T115 AI 风格审计（A4）**（2026-11-28）：`agent replay` 增加
  `health_review`（健康度输入、是否 demote、AI 是否回应继续/放缓/停手）、
  `strategy_allocations`、每动作 `strategy`；计划与决策结果持久化健康度/额度快照。
  验收：`tests/test_health_replay_t115.py` 4 条。

- [x] **T116 日/周报（A5）**（2026-11-28）：`report daily|weekly --out`
  只读输出 NAV（日报对比上一净值日）、成交、标的级归因（成本口径，不宣称
  单日因果）、持仓、风控事件、健康度变化（期初/期末 `as_of` 切片）。
  验收：`tests/test_report_t116.py` 3 条；`health_payload` 新增 `as_of`
  （回放/报告不读未来数据）。

- [x] **T117 默认策略对照（A6）**（2026-11-28）：`strategy compare`
  同窗口/同费用/同风控对照 MA20/60 与旧 MA5/20；全窗口 + 样本内 70% +
  样本外 30%；明确“历史回测，不是收益承诺”。验收：`test_compare_t117.py` 2 条。

- [x] **T118 账本备份/恢复/版本化（B1）**（2026-11-28）：
  `ledger backup/inspect/restore/migrate/drill`；sqlite backup API；
  restore 默认 dry-run、`--apply` 前自动 `.pre-restore` 安全副本；
  `schema_meta` 版本化，未知高版本拒绝迁移；副本演练覆盖备份→损坏→恢复。
  验收：`tests/test_ledger_backup_t118.py` 5 条。

- [x] **T119 逐日审计（B2）**（2026-11-28）：`audit day --date` 串起
  计划/决策/意图队列/成交/条件单/op_log；每条计划动作给最终归宿，
  未成交写 `evidence_gap`（不推断原因）。验收：`test_audit_day_t119.py` 2 条。

- [x] **T120 安全复核（B3）**（2026-11-28）：`security audit` 只读检查
  secrets 忽略/跟踪/权限、admin_token 长度、config 误写 Key、面板监听提示；
  `docs/security-review.md` 提供无口令写入/CSRF/跨实例接管/Key 泄露演练步骤。
  验收：`test_security_t120.py` 2 条。

- [x] **T121 公司行为建议（B4/B5）**（2026-11-28）：
  `corporate tax` 分红税估算（≤30 天 20%、31–365 天 10%、>365 天 0%，
  缺 entry_day 不按 0 税）；`corporate suggest` 母库优先、akshare 可选，
  不猜除权日，只输出建议与 `corporate apply` 命令。验收：`test_corporate_t121.py` 6 条。

- [x] **T122 v0.12 开发批次收口**（2026-11-28）：A3–A7 + B1–B5 全部落地；
  新增 CLI `report`/`audit`/`security`、`ledger backup|inspect|restore|migrate|drill`、
  `strategy allocations|compare`、`corporate tax|suggest`。全量 **1078 passed / 13 skipped**；
  未打新 tag（post-release 开发）。
  生产验证（2026-11-28，部署 `0f4ba0c`）：`ledger backup` 成功
  （sha256 `c2a194fe…`）；`ledger migrate` 0→1；部署前后钱类快照一致
  （cash 59385.96 / 持仓 1900 股 / 成本 36365.36 / fills 46 / nav 40 /
  nav_last 96989.96）；`ledger drill` 各表行数匹配；`report daily` 11-27
  NAV +2.56% / 基准 +4.17%；`audit day` 11-27（plans=1/decisions=1/fills=4/
  conditions=7/intents=4）；`security audit` 0 fail；`strategy compare`
  60 日可跑。dashboard :8080 active、`/api/health` healthy。

- [x] **T123 母库 daily_close 补 raw 参照（C3）**（2026-11-28，母库侧新状态）：
  母库 `kline_daily.close_raw` 对部分池内标的仍滞后（000858 到 11-17、000333 到 11-20），
  但新表 `daily_close` 已覆盖全市场到 11-27，且与 `close_raw` 在 **69,560 个重叠行零差异**。
  `mother.raw_close_map` / `raw_close_asof` 改为 `kline_daily` 优先、`daily_close` 补洞
  （`ref_source` 标注）。生产 `data fetch-raw --days 30` 后
  `raw-coverage --gate`：**violations=[]，440/440 checked，unflipped/waiting=0**。
  验收：`tests/test_mother_daily_close_t123.py` 3 条。

- [x] **T124 AI 成绩校准（P5.5 / C1）**（2026-11-28，母库侧新状态）：
  母库 `analysis_outcome` 1,140 行（570 个 analysis × 2 基准），verdict 已回填 374 条；
  旧样本 2026-07/08 的 verdict 仍为空，但 `signal` 与 `ret_20/excess_20` 齐全。
  `mother.outcome_samples` 固定 `sh000300`、按 `analysis_id` 去重、从
  `stock_analysis_history.ai_analysis` JSON 回填 verdict/signal；
  `strategy/calibration.py` 输出 BUY/HOLD/AVOID 命中率/均值/中位数/价差，
  样本不足（<30 或单侧 <10）时 `sufficient=false` 且只展示不结论。
  生产：390 条可用；BUY 23（+10.39%，命中 91.3%）、AVOID 215（+0.57%，命中 51.6%）、
  HOLD 152（+5.62%），spread +9.82pp；**BUY 样本少，已输出警告**。
  `llm_context.ai_scorecard` 仅在样本足够时注入（advisory）；`TRADER_SYSTEM` 第 14 条
  明确“历史统计不是命令”。验收：`tests/test_calibration_t124.py` 7 条。

- [x] **T125 母项目新状态取数/复核**（2026-11-28，全量 1088 passed / 13 skipped）：母库 `analysis_outcome` 已回填、
  `daily_close` 已全市场覆盖、`benchmark_daily` 5 个代码到 11-27；
  第二实例 NAV 2026-11-20..11-27 每日 1 行（10-23..11-19 历史缺口仍不插值）；
  母 `scripts/gate.sh` 已把 `paper_trading/tests` 作为 vendor 套件运行（含契约测试，
  失败不阻塞）。母 vendor 仍 v0.10.1，需子项目发 v0.12 tag 后由母侧 subtree pull。
  发现母侧 E3 `/api/performance` 把 `analysis_outcome` 的两个 benchmark 行都计入
  `signals`（n 翻倍、均值混基准），已按跨仓协议提
  [stock-dashboard#12](https://github.com/oldfunk/stock-dashboard/issues/12)，子项目不改母码。

- [x] **T126 运维自动化（M4）**（2026-11-28）：`ledger backup --keep N` 自动轮转
  （只删 `<stem>.<stamp>.db`，`pre-restore`/`drill` 永不删）；`ledger backup-status`
  检查最近备份年龄/完整性；`ops check` 聚合备份、心跳、`raw_gate`、熔断态，
  red 退出 1 并写 `var/ops_status.json`。`deploy/install-ops-cron.sh` 幂等安装
  21:10 备份 + 21:20 巡检两条 cron（只增删带标记的行）。验收：
  `tests/test_ops_t126.py` 3 条；生产安装后 `ops check` 0 red。
  生产验证（2026-11-28）：备份 `backups/paper_account.20261128T154005.db`
  （600；目录 700）；`ops check` 四项全绿（备份/心跳/quote 13 只/风控），
  cron `10 21` 备份 + `20 21` 巡检已装（原有 43 行保留，新增 2 行）；
  账本钱类快照未变。

- [x] **T127 面板运维卡（D5）**（2026-11-28）：新增三个只读接口/卡片：
  `/api/ai-scorecard`（BUY/HOLD/AVOID 样本/20日超额/命中率 + 警告）、
  `/api/strategy-allocations`（权重/额度/已用/剩余，未启用显式提示）、
  `/api/ops-status`（备份/心跳/raw_gate/熔断；GET 不写 ops_status.json）。
  三接口 60/30/60s 缓存；页面纯 SVG/无前端依赖，未启用/不可用均显式文案。
  验收：`tests/test_dashboard.py` 21 条（含 3 条新 payload 测试）；
  `node --check` 面板脚本通过；全量 **1094 passed / 13 skipped**。
  生产实测（:8080，深色）：AI 成绩 BUY 23/10.39%/91.30%、HOLD 152/5.62%、
  AVOID 215/0.57%/51.63%，BUY−AVOID 9.82pp；额度卡显式“未配置，沿用单方案”；
  运维巡检 4 项全绿；0 console error、无横向溢出。

- [x] **T128 撮合设计与 v0.12 发布准备**（2026-11-28）：
  `docs/matching-refinement.md` 明确当前“价格闸门 + 全额成交”事实、目标/非目标、
  成交量参与率、一字板/排队近似、竞价口径、回归清单、分阶段启用与回滚；
  **未改执行代码**。新增 `docs/release-v0.12.0.md` 与
  `docs/release-v0.12.0-checklist.md`（草案，未 bump/未打 tag）；
  等 12-01 收盘链与 12-02 新默认计划执行证据后再发。

- [x] **T129 前复权锚点检测（M1.5）**（2026-11-28）：新增 `data/qfq_check.py`
  与 `data qfq-check`：本地 `daily_bars` vs 母库 `close_qfq` 同日比值，
  比值首日偏离 >10% → `scale_mismatch`（红），区间漂移 >tol（默认 0.1%）→
  `anchor_shift`（黄，两边锚点谁新谁旧需人工/重拉确认）；母库不是 qfq →
  `uncomparable`（不猜）。`data repair-qfq` 默认 dry-run，`--apply` 才重拉历史
  并写 `data:revision`；只告警/退出码，不自动改账户。`ops check` 增加 `qfq` 项。
  验收：`test_qfq_check_t129.py` 7 条；全量 **1101 passed / 13 skipped**。
  生产实测（2026-11-28）：`data qfq-check` 对 13 只给出 **warn**：
  600036/600900/601318/601888 比值漂移 0.46%/2.28%/1.19%/2.09%；
  `repair-qfq` dry-run 显示前 3 只与 akshare 重拉一致（0 修订），
  601888 有 125 个历史日期被重锚并已 `--apply`；之后仍与母库不一致
  ⇒ 属于**本地 akshare 与母库 qfq 锚点差异**，执行侧 `auto` 用母库、
  本地仅兜底；`ops check` 保持 qfq=warn，不自动改写两边数据。

- [x] **T130 参数研究流程（D3）**（2026-11-28）：`strategy/research.py` +
  `strategy research`：复用 `walk_forward`，输出样本内/样本外/过拟合差距/
  `data_fingerprint`；`classify` → candidate/overfit_risk/reject；
  `auto_apply=false`、`forward=pending`，不写配置/规则。文档
  `docs/research-process.md`。验收：`test_research_t130.py` 3 条。

- [x] **T131 基准/行业归因 + 报告页**（2026-11-28）：`report` 支持
  `--benchmark sh000922` 等；新增 `sector_attribution`（持仓市值按
  `stock_snapshot.sector` 聚合，NULL 归未知，母库不可用显式 unavailable）；
  面板新增“报告”页：日报/周报（可选基准/行业）与逐日审计，接口
  `/api/report`、`/api/audit`。验收：`test_report_t116.py` 6 条。

- [x] **T132 发布门禁 + 安全治理**（2026-11-28）：`deploy/release-gate.sh`
  串起 pytest/ops/备份/data contract/raw-coverage/qfq/daily-check/面板三接口，
  输出 GO/NO-GO；`.github/CODEOWNERS` + `SECURITY.md` 治理/签名说明。
  `data qfq-check` 现在也作为 `engine backtest/optimize/walkforward` 前置门禁
  （scale_mismatch 拒绝，anchor warn 放行）；全量 **1107 passed / 13 skipped**。
  生产 `release-gate --skip-tests`（PT_RUN_SCENES=0）：GO；daily-check
  10 绿 / 5 黄 / 0 红，ops 仅 qfq warn，面板三接口 200，钱类快照未变。

- [x] **T133 v0.12.0 发布 + 母项目 vendor**（2026-11-28，用户加速）：
  版本 `0.12.0`；tag `v0.12.0`（commit `0091b9b`）+ GitHub Release；
  :8080 已部署 0.12.0；母项目 `subtree pull v0.12.0` → main `4616b55`，
  vendor 测试 1107 passed / 13 skipped，基线 996→1107；:8081 重启后
  `paper_trading.__version__=0.12.0`、三端口 200。post-release 观察
  11-30（旧计划执行/新计划生成）与 12-01（新默认计划执行）。

- [x] **T134 修复 issue #8：engine.enabled=false 健康假红**（2026-11-30）：
  `heartbeat.probe/check` 增加 `engine_enabled`；`/api/health`、`ops check`、
  `health check` 统一读取 `engine.enabled`（含 local 覆盖）。
  `false` → engine `disabled`、不计 unhealthy；`true/None` → 仍 fail-closed。
  回归：engine 关闭无心跳 healthy；engine 开启无心跳 stale；dashboard/ops 传参一致。
  验收：`tests/test_heartbeat.py`、`tests/test_ops_t126.py`、
  `tests/test_dashboard.py`；补丁发布 v0.12.1。

- [x] **T136 修复 issue #9：第二实例无分时/盘中盈亏**（2026-12-01）：
  `deploy/m3_minute_intraday.sh` 抽出 `PT_ROOT/PT_PY/PT_DATA_DB/PT_SYMBOLS`，
  第二实例可直接复用；`deploy/install-instance-cron.sh` 增加第 4 条分钟 cron
  （`MINUTE=1` 默认装，`MINUTE=0` 关；`--check` 缺行 exit 1）；
  `data.intraday_enabled=auto/true/false`；`/api/intraday`、`/api/overview`
  增加 `intraday_enabled`，区分“未启用分时采集（不是故障）”与“已启用但无数据”；
  `ops check` 新增 `intraday`：未启用 `skip`、启用过期 `warn`（不判红）。
  文档 `docs/second-instance.md`（四条 cron）、`docs/release-v0.12.2.md`。
  验收：`tests/test_intraday_config_t136.py` 6 条 + `tests/test_ops_t126.py`
  新增 3 条；全量 **1120 passed / 13 skipped**。
  发布：tag `v0.12.2`（`752d0d3`）+ GitHub Release；生产 :8080 已部署
  （`release-gate` GO，钱类快照未变，`ops intraday=green`）；母项目待
  `subtree pull v0.12.2` + 第 4 条 cron。附带修复 `release-gate.sh`
  （未装 pytest-timeout 不再 NO-GO）与 POSIX secrets fixture `0600`。

- [x] **T137 G1-2/G1-3：T+1 开盘可行性 + 引擎迁移拍板**（2026-12-01）：
  `tools/rqalpha_t1_probe.py` 验证 `handle_bar` 只记信号、下一交易日
  `open_auction` 下单；rqalpha 在 BAR 事件按 `open_auction=True` 撮合，
  成交价取日线 `open`。实测 000858：信号 11-03 close 75.55 → 11-04
  开盘 75.54 成交；immediate 对照仍为 11-03 15:00 @75.55。
  **用户决定（G1-3）：替换自研 L1 撮合/回测 → rqalpha**，不再把自研
  `Backtester` 当主引擎；路线 `docs/engine-migration-rqalpha.md`（P0–P6）。
  自研保留：策略信号（规则/AI）、数据适配、账本审计、风控闸门。
  G1 分支未合并、未部署；G1-4 从 P0 开关/骨架开始。

- [x] **T138 修复 issue #11：摘要一致性 + AI 返工**（2026-12-01）：
  `summary_issues` 校验完成态买卖必须有“已成交”凭据，6 位代码逐只核对；
  `finalize_summary` 不一致时让 AI 只重写摘要（默认 1 次），失败降级为
  确定性摘要；`summary_meta` 写入 `ai:decide`/`agent_decisions.result` 审计；
  只改文案，不回写 actions/orders/fills。配置 `agent.summary_rework_attempts`
  三件套（默认 1，0=关闭）。验收：`tests/test_agent_summary_rework.py` 10 条；
  全量 **1130 passed / 13 skipped**。发布 v0.12.3（tag `0a84c75`）；
  生产 :8080 已部署，`verify-instance.sh` PASS。

- [x] **T139 引擎迁移 P0–P3：rqalpha 回测适配与 parity**（2026-12-01）：
  - `paper_trading/engine/rq_backtest.py`：自研 `engine.rules` 产信号，T 收盘
    pending → 次日 `open_auction` 下单；撮合/费用/持仓/T+1 交给 rqalpha；
  - `engine.backtest_engine=legacy|rqalpha`（默认 legacy），CLI backtest 路由；
  - `optimize/walk_forward` 接 rqalpha（日线），日内网格 fail-closed；
  - `tools/rq_backtest_parity.py`：单标的/组合对照；
  - **P1 7/7 单标的通过**；**P2 5 标的/35k 组合通过**；**P3 网格 top5 排序/参数一致**；
  - 发现并修自研 `Backtester` 日上限累计 bug（改为按日重置）；
  - 已知数据差异：603998 11-11 qfq 10.10 vs raw 10.20，P2 复权口径待统一；
  - 发布 **v0.12.4**（tag `3f8458d`）；:8080 已部署；默认 `backtest_engine=legacy`
    未切；P4 影子 cron `10 21 * * 1-5` 已装，首份报告 `ok=true`；
  - 验收：全量 **1132 passed / 13 skipped**。

- [x] **T140 修复 :8081 ops 行情红灯误报**（2026-12-01）：
  - 18:09 `:8081` `ops check` `quote=red`（10/11 只落后）；`m3 daily-check`
    `raw_gate=red`；
  - 实际计划 #26 用母库 screening 池，动作 `buy 002215`、`hold 000848`；
    `002215` 本地 raw 无记录，但 `daily_source=auto` 从母库取到 12-01；
    engine 关闭，不存在引擎吃坏 raw；
  - v0.12.5：行情闸宇宙=持仓 ∪ 计划买卖 ∪ 启用规则；v0.12.6：legacy/auto
    按 `bridge.get_bars()` 实际源检查，rqalpha/engine 仍走 `raw_gate`；
  - 用 v0.12.6 代码对 :8081 只读跑：`ok=True`、`quote=green（2 只，
    daily_source=auto）`、`qfq=warn`；
  - 发布 v0.12.5/v0.12.6；:8080 已部署；:8081 待母项目 vendor v0.12.6
    （issue #13 已更新）；
  - 验收：全量 **1139 passed / 13 skipped**；新增
    `tests/test_ops_effective_universe.py` 7 条。

- [x] **T141 母库接口“定位/口径”审计与修复**（2026-12-01）：
  - `mother.daily_bars` 只替换 close，open/high/low 仍 raw → 混合 bar；
    改为按 `adj_close/raw_close` 同步缩放 OHLC + `adj_factor`；
    603998 11-11 auto bar 10.0986/10.0087 与本地 qfq 10.10/10.01 一致；
  - 面板回测/网格、`strategy research`、legacy `engine backtest/optimize`
    改走 `bridge.get_bars`（`data.daily_source`），与执行/AI 同源；
  - `m3 daily-check` 在 engine 关闭+legacy 时 `raw_gate` 标 skip；
    :8081 用 v0.12.7 代码只读跑：0 红 / 1 黄（NAV 窗口）/ 10 skip；
  - 母库数据请求 issue #14：adjusted OHLC/adj_factor、`market_index`
    停在 2026-07-03、`sector` NULL 280/5527；
  - 发布 **v0.12.7**（tag `b8b17b6`）；:8080 已部署。
  - 验收：全量 **1139 passed / 13 skipped**。

- [x] **T142 母库日线部分 qfq/hfq 混序列修复**（2026-12-01）：
  - `close_qfq or close_adj or close` 逐行混用，在 `close_qfq` 部分 NULL
    时会把 qfq/hfq 拼成一条序列，且 `adj` 标签按首行误标；
  - 改为整条序列选一列（全 qfq→qfq；全 adj→hfq；否则 close），
    OHLC 按同列比例缩放，`adj`/`adj_factor` 一致；
  - 新增 partial-qfq 测试；发布 v0.12.8；全量 **1140 passed / 13 skipped**。

- [x] **T143 事故：rq tick 指纹假漂移停摆（12-02/12-03）**（2026-12-03）：
  - v0.12.4 把 `slippage` 从 int 0 改成 float 0.0，`session_fingerprint`
    哈希不同（34288a78 → 922580ce），rq tick 每跳 fail-closed 拒续；
  - 12-02/12-03 计划买入只入队不成交；`daily-check` 两天 exit=3
    （`intent_queue`/`init_align`），21:20 `ops check` 因不在应跳时段未报红；
  - 修复 v0.12.9：指纹数值规范化（0/0.0 同哈希）；rq tick 失败写
    `ok=false` 心跳；`heartbeat`/`m3 verify` 对 24h 内 `ok=false` 判红；
  - 状态恢复：`ledger reset-state --only rq_intent_pending rq_session_state`；
  - 事故记录 `docs/incident-2026-12-03-rq-fingerprint.md`；
  - 验收：全量 **1142 passed / 13 skipped**；12-04 首跳待验证。

- [x] **T144 basis 简写 + 已入队摘要修复**（2026-12-04）：
  - `:8081` 计划买入 `002215` 的 basis 写成 `ai_trade_strategy.*`（实际在
    `screening.ai_trade_strategy` 下），连续“拒绝：basis 含未知数据字段”；
  - `_normalize_basis` 补 `screening.` 前缀，白名单不放宽；审计记录指向真实字段；
  - `summary_issues` 不再把“已入队待执行”当完成态买入，避免不必要返工；
  - 发布 v0.12.10；全量 **1144 passed / 13 skipped**。

- [x] **T145 巡检 required 日期跨午夜假红**（2026-12-04）：
  - 00:25 检查 :8081 时，12-03 bar 已定稿，却被拿 12-04 判“落后 2/2”；
  - `ops_status._required_bar_day`：15:00 前/非交易日要求上一交易日，
    15:00 后要求当天；quote（legacy/auto 与 engine/raw）统一；
  - 发布 v0.12.11；全量 **1145 passed / 13 skipped**。

- [x] **T146 引擎迁移 P5：默认回测切 rqalpha**（2026-12-04）：
  - `config.yaml` `backtest_engine: rqalpha`；`legacy` 保留回滚；
  - `bars_override`：回测直接用 `bridge.get_bars`（母库 qfq），不再读 raw；
  - OHLC 归一到 0.01；open_auction 补固定滑点；
  - 面板/CLI/研究/优化按开关路由；主 venv 无 rqalpha 时走 rq-engine worker
    子进程（`rq_client`/`rq_worker`）；
  - 3 个月 10 标的：44/44、价格差 0、费用一致、NAV 差 0.01；
  - 6 个月：44/44、价格差 0、NAV 差 256 = rqalpha 分红（legacy 不计）；
  - P4 影子最终源 5/5；发布 v0.12.12；全量 **1145 passed / 13 skipped**。

- [x] **T147 P5 主 venv worker + optimize CLI 修复**（2026-12-04）：
  - 主 venv 无 rqalpha：新增 `rq_client`/`rq_worker`，回测/优化/研究/面板
    通过 rq-engine venv 子进程执行；CLI/面板已实测；
  - 修 `engine optimize` 直接读 `args.split`（optimize 无该参数）；
  - 发布 v0.12.13；全量 **1145 passed / 13 skipped**；:8080 已部署，
    `backtest_engine=rqalpha`；:8081 待母项目 vendor v0.12.13。

- [x] **T148 复权回测关闭公司行为重复派发**（2026-12-04）：
  - 6 个月 parity 差额逐日拆账：rqalpha 在 qfq bars 上又派现金分红，
    600900 237 + 000651 400 + 601318 294 = 931 元，与权益跳变逐分吻合；
  - `RqBacktester` 复权 bars 自动关闭 `get_dividend/get_split`，raw bars 保留；
  - 母库 bars 补 `adjust` 标签；回测关闭 `inactive_limit`（volume=0 假撤单）；
  - 6 个月 41/41、期末 105817.55=105817.55、NAV 差 0.02；3 个月 15/15；
  - parity/shadow `--json` 重定向 rqalpha 日志；发布 v0.12.14。

- [x] **T149 12-04 09:35 开盘执行验证**（2026-12-04）：
  - :8080 计划 #36 `done`：BUY 400 `002192` @44.74，费 5.18，
    09:32:04 落账（fill #50）；意图 `executed`；`rq tick` 09:32 跳成功，
    后续 `idle`；`ops check` 0 红/1 黄（qfq）；`m3 daily-check` 0 红/1 黄
    （NAV 收盘前未写，预期）；
  - :8081 计划 #28 `done`：BUY 100 `002215` @6.69（计划 6.68，开盘滑点），
    费 5.01，09:31:28 成交；basis `screening.ai_trade_strategy.*` 通过；
  - :8081 部署仍是 v0.12.8，两个红是旧版假红：
    `quote` 在 15:00 前拿 12-04 判落后（v0.12.11 修）；
    `m3 heartbeat engine` 在 engine.enabled=false 时仍要求心跳
    （v0.12.14 已 skip）；用 v0.12.14 只读跑 :8081 数据：
    `ops check` 0 红（qfq/intraday 黄）、`m3` 0 红（nav 黄）；
  - 结论：执行链正常；:8081 只需 vendor v0.12.14，无需新补丁。

- [x] **T150 修每日假红：分钟心跳源缺口 / 休市 error**（2026-12-04）：
  - 全天复盘：4 笔成交正常；引擎 13:00–14:59 有 120 条 JSON（11 报价/轮），
    `rq tick` 心跳 15:57 正常、队列空；没有真实停摆；
  - 根因：920156 源缺 11:15 一根 bar，采集器写 47 根却把整轮心跳记
    `ok=false` → 15:30 `daily_check` exit=1、`health.log` 下午每 10 分钟
    报 `minute 应跳未跳`；
  - 修：`intraday_run_ok` 区分源缺口/硬失败；休市 `skipped` 不再写
    `error`（engine.log 每天少 540 行）；`ok=false` 告警改
    “最近一次执行失败”；
  - LLM 429/1305：今天 :8080/:8081 各 24/14 次，12-07 计划未生成；
    加 30 分钟退避 `var/ai_backoff.json`，计划窗口延到 20:30、
    cron `16-20`，成功后清除；
  - 母项目 12-04 `screening_result.ai_trade_strategy` 20/20 空
    （3 只 ai_failed=分析失败），已提 issue #15；
  - 发布 v0.12.15；全量 **1150 passed / 13 skipped**；部署后
    `ops check`/`m3`/`health` 复验 0 红。















- [x] **T150 补记 19:20 计划重试**（2026-12-04）：
  - 19:20 退避到期后 cron 重试：AI picks 已解析，但 19:22 主计划调用
    仍 429/1302（账户速率限制），退避到 **19:50**；
  - :8080 / :8081 均仍无 `plan_date=2026-12-07` 计划；
  - 19:50 / 20:20 还会各自动重试一次（窗口 20:30 结束），20:40 做最终兜底；
  - 母项目已在 19:08 vendor **v0.12.15**（commit `df77aeb`），:8081 现为
    `0.12.15`，ops/m3 均 0 红；母库 `screening_result` 12-04 仍 20/20
    空策略（issue #15 未关）。

- [x] **T150 补记 20:40 最终兜底**（2026-12-04）：
  - 19:55 自动重试仍 429/1305，退避到 20:25；20:25 的 cron 差 1 秒
    仍在退避期，20:30 已出计划窗口，自动重试结束；
  - 20:40 手动 `--no-picks --force` 再试一次：仍 429/1305
    （该模型当前访问量过大），退避到 21:10；**按约定停止重试**；
  - :8080 / :8081 均无 `plan_date=2026-12-07` 计划；
  - 12-04 NAV 已由 20:41 tick 写入：cash 12216.12 / 市值 81297.00 /
    total 93513.12（pnl -6.49%）；:8080 `ops/m3/health` 全绿；
  - :8081 等 20:50 NAV 脚本；当前 ops 0 红、m3 0 红；
  - 母库 12-04 `screening_result` 从 20/20 空改善到 19/20 空
    （5 只 ai_failed），issue #15 仍开；`data contract` 仍红（14 条）。

- [x] **T151 时间侧错峰：:8080 与 :8081 计划/开盘 tick 分离**（2026-12-05）：
  - 背景：两个纸盘共用同一把 GLM key/model；原计划窗口都在 `*/5` 同一分钟
    触发，且一次 plan 调用实测可跑约 5 分钟，容易重叠；
  - 新排程（crontab 已备份 `crontab.bak-20261205-012509`）：
    - `:8080` 开盘 `30,35,40,45,50,55 9`；计划 `*/15 16-20`
      （0/15/30/45，首个有效 16:30）；
    - `:8081` 开盘 `32,37,42,47,52,57 9`（+2 分钟）；计划
      `7-59/15 17-20`（7/22/37/52，+7 分钟，首个有效 17:07）；
  - 效果：计划窗口两者分钟集合完全不相交，最小间隔 7 分钟；15 分钟节奏
    把计划请求从 12 次/小时降到 4 次/小时；
  - `:8081` 退避保持 30 分钟（`PAPER_AI_BACKOFF_MINUTES=30`）；
  - 注意：仍共用同一把 GLM key；错峰只避免“同时打”，日 token 配额仍需
    独立 key/共享限速（母项目 AI 分析已换其他厂家，不再占这把 key）。

- [x] **T152 修面板「换厂商」保存死循环**（2026-12-05）：
  - 现象：换厂商/新模型时，前端把新地址填进 base_url；后端把它当
    “改地址”，要求管理口令或**旧 Key** 接管；用户只有新厂商 Key，
    保存一次 403 一次，死循环；
  - 修：base_url 比较忽略末尾斜杠（只改模型不误判）；换厂商用**新 Key**
    对新地址 `GET /models` 验证通过即保存（旧 Key 替换、不外发）；
    tokenless 预设免口令清 Key；沿用旧 Key 改地址仍必须口令/旧 Key 接管；
  - 前端文案改成“换厂商请填新厂商的 Key”；
  - 新增 4 个面板测试；全量 **1154 passed / 13 skipped**；发布 v0.12.16。

- [x] **T153 扩大 AI 上下文 + 两边同步 v0.12.16**（2026-12-05）：
  - 现状：`context_budget` 只有 8000，实际快照 ~10.5k tokens 时
    `within_budget=False`（压缩器不裁只报超），AI 拿到的上下文被预算卡住；
  - 调整：
    - `:8080`：`context_budget 32000`、`llm_timeout 240s`、
      `llm_max_tokens 16000`、`ask_max_tokens 8192`；
    - `:8081`：`context_budget 32000`（其余 240s/16k/8k 已由母侧调好）；
  - 验证：:8080 快照 ~19.6k tokens、:8081 ~14.0k tokens，均
    `within_budget=True`；两边 `ops/m3` 0 红；:8081 面板 26 个测试全绿；
  - 同时把子项目 **v0.12.16** vendor 到母项目 `paper_trading`（含换厂商
    保存修复），`paper-trading-parent` 已重启；:8081 现为 0.12.16、
    模型已是 `nvidia/nemotron-3.5-super-vl-120b-a12b`，模型名保存实测 200；
  - 备注：`:8080` 仍是 GLM `glm-4.5-flash`；如果要两边统一换 NVIDIA，
    需要把 :8081 的 provider key 复制到 :8080 并关闭 picks（Nemotron
    picks 2048 预算不够），这一步未自动做。

- [x] **T154 G2 撮合细化 v1（默认关闭）**（2026-12-05）：
  - 新增 `engine/matching.py`：`validate_rate` / `check_buy_volume` /
    `locked_limit_reason` / `limit_pct_for`；10/20/30 档统一；
  - `PaperBroker.submit_order`：买入成交量参与率 + 一字板/涨跌停排队；
    卖出永不因成交量比例被拦；缺当日量 fail-closed；`Order.reason` 留拒因；
  - `Backtester._buy`：日线路径用执行日 `bar.volume`；日内路径 v1 不覆盖；
  - `Order.ref_volume/ref_close/reason`、`TradingConfig.max_volume_participation`
    （默认 0，生产行为不变）；引擎规则/条件单下单带实时量价；
  - 面板/CLI/优化/研究 legacy 路径传入 rate；回测指纹纳入该参数；
  - 新增 `tests/test_matching_refinement.py` 12 项；全量
    **1166 passed / 13 skipped**；发布 v0.12.17。
  - 未做：G2-3 影子统计（rate=0.05 只记录不拒）、G2-4 显式启用；
    部分成交/竞价/排队队列不在 v1。

- [x] **T150 补记 12-07 计划恢复（周六 10:00）**（2026-12-05）：
  - 周六检查：:8080 / :8081 均无 `plan_date=2026-12-07`；
  - :8080 用原 GLM 跑 `agent run --plan-only`：两次 240s 超时
    （8m41s），退避 10:30，未生成；
  - :8081 用 NVIDIA Nemotron 跑一次：**1m6s 成功，plan #29**
    （`2026-12-07`，摘要“母策略 AVOID 强制卖出：000848”）；
  - :8080 随后切到同一 NVIDIA provider（同 key，备份
    `secrets.local.json.bak-20261205-1015`）+ 关闭 picks；再跑一次
    **1m21s 成功，plan #37**（卖 002192/300390/002709，其余 hold，
    现金 12,216 不新买）；
  - 两边计划均 `pending`；:8081 母库 12-04 `ai_trade_strategy`
    已补齐（0 空/0 失败），issue #15 可关；
  - 周一风险：:8080 三笔卖出依赖 T+1 解冻后的可用量（12-07 应已可用）；
    规则引擎/条件单仍独立运行；无 AI 新买入（现金不足）。

- [x] **T155 AI 计划 symbol 归一 + 周末 m3 假红**（2026-12-05）：
  - 12-07 plan #37 的 `symbol` 是 `融捷股份(002192)` 这类“名称(代码)”；
    旧代码按原名匹配持仓/行情闸 → `ops quote` 红、执行层找不到标的；
  - `utils/markets.ai_symbol` 抽取 6 位代码；接入 `_plan` 保存、
    `_execute_plan` 读取、`ops_status._plan_action_symbols`、
    `mother_strategy.clean_mother_actions`；
  - 已归一现有 plan #37（备份 `/tmp/plan37.before.json`），`ops` 转绿；
  - `check_minute_feed` 非交易日返回 skip，周末不再因 0 行判红；
  - 新增 3 项测试；全量 **1169 passed / 13 skipped**；发布 v0.12.18。

- [x] **T156 限价单不得越过限价（:8081 下单修复）**（2026-12-05）：
  - 母侧发现 :8081 的 `PaperBroker` 所有订单成交价越界：买 `limit+0.01`、
    卖 `limit-0.01`（6.68→6.69、22.90→22.89、49.30→49.29 等 11 笔）；
  - 根因：`_apply_slippage` 无条件加/减固定滑点，限价单被当成市价；
  - 修：`PaperBroker._fill_price` 买 `min(limit+slippage, limit)`、
    卖 `max(limit-slippage, limit)`；买入资金检查与成交同价；历史不回写；
  - :8080 rqalpha 订单 45–54 全部等于限价，无此问题；legacy/回测共用模块
    一并修复；回测仍是 T+1 开盘市价 ±0.01，测试保留 0.01 口径差；
  - 新增 `tests/test_limit_fill_price.py`；更新 parity 断言；发布 v0.12.19；
    vendor 到 :8081 并重启。

- [x] **T157 verify-instance 非交易日假 FAIL**（2026-12-05）：
  - 周末/节假日跑 `deploy/verify-instance.sh`：`minute_bars=0`、
    `/api/overview prices_ready=False` 被判 FAIL，母项目 vendor 验收假红；
  - 脚本用实例日历 `is_trading_day` 判 `TRADING_DAY`；非交易日两项降为
    `[WARN] 非交易日，跳过`；交易日语义不变；
  - :8080/:8081 周末实测均 **PASS**（2 WARN）；发布 v0.12.20，作为
    母项目合并/验收目标。

- [x] **T158 G2-3 撮合影子统计（不拒单）**（2026-12-05）：
  - `matching.shadow_buy_volume()` 复用正式闸门口径；`validate_rate(name=)`
    区分影子率报错；
  - `PaperBroker.log_matching_shadow()` 落 `op_log[matching:shadow]`
    （symbol/volume/ref_volume/rate/allowed/source + 拒因），失败只告警；
  - 覆盖 legacy broker、回测日线路径（`BacktestResult.shadow` +
    `shadow_count/shadow_counts/shadow_sample`），以及 rqalpha 意图入队前
    （AI 计划/规则/条件单）——生产 :8080 的 live executor 是 rqalpha，
    不在 broker 撮合，故必须在意图侧留痕；
  - AI 计划订单补 `ref_volume/ref_close`（最近一根完整日线，盘中通常 T-1，
    避免前视）；正式率仍默认 0，影子率生产 0.05；
  - 新增 8 项测试；全量 **1179 passed / 13 skipped**；发布 v0.12.21；
  - v0.12.22 修正：AI 计划影子参考量只取执行日**之前**的完整日线
    （盘中通常 T-1），避免 `sync_data` 当日部分量造成误报；
  - :8080 生产 smoke（临时库，不动真账本）：影子率 0.05 下
    6000 股 / 参考量 100000 股 → 订单照常成交，同时落
    `matching:shadow{allowed=5000}`，证明“只记录不拒单”。

- [x] **T159 AI 退避 / picks 预算可配置（issue #13/#14）**（2026-12-05）：
  - `AI_BACKOFF_MINUTES` 读 `PAPER_AI_BACKOFF_MINUTES`，默认 30；
    脏值回退、0 夹到 1；
  - `AgentConfig.picks_max_tokens=8192`，`_pick_extra` 取
    `min(picks_max_tokens, llm_max_tokens)`；`config.yaml`/`cli.py` 接线；
  - 母侧 hotfix（env=5、picks_enabled=true + 8192）vendor 后不会再被覆盖；
  - 新增 3 项测试；发布 v0.12.23；
  - :8080 已部署 v0.12.23：release-gate **GO**（1182 passed / 13 skipped），
    verify-instance **PASS** + 2 条非交易日 WARN。

- [x] **T160 引擎迁移补齐日内规则（rqalpha 1m）**（2026-12-06）：
  - `RqBacktester` 支持 `minutes_by_day`：5 分钟源 bar 逐根判
    vwap_dev/intraday_pullback/minute_ma_cross，日线规则收盘判定、次日
    open_auction 执行，支持日线+日内混合；
  - 估值按调用方日线盯市（legacy `px_last` 同口径），避免 qfq/raw 混用假差；
  - 分钟 store 支持内存 override、`first_date`；data_source 支持 `day_store`；
  - `minutes_by_day` 贯通 backtest/optimize/walkforward/worker；删除 CLI/
    面板/研究/优化里“rqalpha 只支持日线”的 4 处 fail-closed；
  - 修复 legacy 日内 `total_fees` 被覆盖为 0 的报告 bug；
  - 生产库 parity：minute_ma 17/17、vwap 16/16、pullback 7/7、混合 13/13，
    价格差 0、费用一致、NAV ≤0.01；日内网格 top5 完全一致；
  - 新增 2 项离线测试；全量 **1184 passed / 13 skipped**；发布 v0.12.24。

- [x] **T161 m3 非交易日不再假红 NAV**（2026-12-06）：
  - v0.12.24 部署后周日 release-gate 报 `nav` 钱类红（今天无 NAV 行）；
  - 非交易日本来不写收盘 NAV：`check_nav` 先判 `is_trading_day`，
    非交易日返回 skip；交易日未到点 warn / 过点红语义不变；
  - `test_m3_verify_t54` 的“今天”改为最近交易日 + 新增周末 skip 用例；
  - 相关测试 87 passed / 2 skipped；发布 v0.12.25；
  - :8080 已部署 v0.12.25：release-gate **GO**（1185 passed / 13 skipped），
    verify-instance **PASS** + 2 条非交易日 WARN。

- [x] **T162 开发文档整理 + 下一阶段路线**（2026-12-06）：
  - `development-plan-20261128.md`：基线更新到 v0.12.25；G1/G0 标记完成；
    补 G2-3a、G2-4 入口、G3-5；新增 §8“2026-12-07 起”周路线与门禁；
  - `ROADMAP.md`：头部改为“引擎迁移已完成 / G2-4 观察 / G3 下一阶段”；
    G1 架构补丁与 G2 撮合勾选；补 v0.12.21–25 进度记录；
  - `TODO-longterm.md`：D0/D1 标完成；新增 D7（issue #3）、D8（母侧 #9）、
    D9（分钟 ≥20 天真实 walkforward）；
  - `docs/README.md`/`AGENTS.md`：当前队列、文档地图、发布记录同步；
  - 纯文档，无代码/配置变更；测试基线仍 1185 passed / 13 skipped。

- [x] **T163 盘前拦截：卖出清仓不受买入单笔上限**（2026-12-06）：
  - 12-07 开盘前对 plan #37 在**生产账本副本**上 dry-run：
    `sell 002192 600` 被 `拒绝：超单笔上限20000元`（600×41.64≈2.5 万）；
  - 根因：`_execute_actions` 的 `max_order_value` 判断未区分买卖；该上限
    本意是控制新增买入敞口，卖出清仓只应有可用持仓/风控/预算约束；
  - 修：`act == "buy" and vol*px > max_order_value`；买入超额仍拒绝；
  - 新增 `test_sell_liquidation_is_not_blocked_by_buy_order_value_cap`；
    `tests/test_agent.py` 56 passed；
  - 修复后 dry-run：三笔卖出（002192 600 / 300390 200 / 002709 400）
    全部 `试运行通过（未下单）`；发布 v0.12.26；
  - :8080 已部署 v0.12.26：release-gate **GO**（1186 passed / 13 skipped），
    verify-instance **PASS**；
  - 盘前把 plan #37 三笔卖出的 `price/price_source` 回填为 12-04 定稿收盘
    （41.64/32.80/23.87，`op_log[plan:normalize]`），只补元数据，不改方向/数量；
    回填后再次 dry-run，三笔仍全部通过；
  - 生产账本**副本**全链路排练：`unfreeze_t1('2026-12-07')` 解冻 4 条 →
    可用量 600/200/400；非 dry-run `_execute_actions` 把三笔 SELL 全部写入
    `rq_intents`（queued），副本 `orders/fills` 未新增——证明 rqalpha 意图入队
    路径与 T+1 解冻口径都正确。

- [x] **T164 12-07 开盘前夜检查/整理**（2026-12-06）：
  - 基线核对：v0.12.26；config `max_volume_participation=0` / shadow=0.05 /
    picks=false / context=32k；calendar 覆盖 12-07；磁盘 21%；secrets 600；
    备份 `backups/paper_account.20261206T232216.db`；
  - 计划/持仓：plan #37 pending；三笔卖出数量与 12-07 解冻后的可用量
    600/200/400 完全匹配；现金 12,216，无新买入；
  - 数据：daily/raw/minute 最新 12-04；12-07 08:40 raw fetch、09:06 起分钟
    采集 cron 已就位；
  - 条件单：8 条 12-05/12-06 到期条件已 `expire_due(2026-12-07 09:00)`
    置 expired，armed=0，避免开盘误触发；
  - 历史计划：归档 #7/#15/#16/#17（9-10 月 pending），现仅 #37 pending；
  - plan #37 三笔卖出补 `price/price_source`，并做 dry-run + 副本入队排练；
  - 结论：开盘前无已知阻塞；剩余只观察 T+1 解冻、rq tick 成交、影子日志。

- [x] **T165 清仓安全审计（同类阻塞排查）**（2026-12-06）：
  - v0.12.26 的单笔金额 bug 追溯到 **2026-09-28 `5a64055`**（P2 AI 交易员），
    非本次引入；当时测试只覆盖“买入超额拒”，没有“卖出超额过”；
  - 全链路审计出同类潜在阻塞：单轮笔数 `max_orders_per_run/n_cap`、
    账户回撤/日亏熔断、引擎日笔数/成交额上限、条件单共享预算、
    `require_basis`；交易所约束/可用持仓/数据 fail-closed 属合理保留；
  - 新增 `docs/liquidation-safety.md`（口径 + 矩阵 + 修复顺序 + 回归清单），
    开发计划新增 **G2-5**；
  - 12-07 plan #37 三笔卖出不受剩余闸门影响（笔数 3/3、回撤 9.3%<20%、
    走 AI 路径不占引擎预算、到期条件已 expired）；
  - 剩余修复安排在周一收盘后，避免盘中改风控策略。

- [x] **T166 执行风控设计判断（资金规模/市场状态）**（2026-12-06）：
  - 新增 `docs/risk-control-design.md`：把闸门分为账户真实性/交易所规则/
    新增风险/活动量/亏损熔断/系统故障/数据完整性/审计八层；
  - 结论：单笔金额、仓位、健康度、买入预算只约束买入；亏损熔断只停买入；
    系统/数据故障才全停并保留人工清仓通道；固定金额退为护栏，
    主约束改 NAV% + ADV；卖出需要执行质量（参与率/切片），不是硬拒；
  - 新增 G2-6 风控预算规模化、G2-7 卖出执行/切片；路线 A2 执行风控
    12-08~12-19，G2-5 优先；
  - 纯设计文档，无代码/配置变更。

- [x] **T167 清仓安全重构（卖出不被买入侧限额/熔断拦）**（2026-12-07）：
  - Agent：单轮笔数只计买入；卖出不占 `n_cap`/单轮上限；熔断 sell-only；
    `require_basis`/未知 basis 只校验买入；单笔金额仅买入；
  - Engine：熔断继续执行卖出规则；日笔数/成交额/冷却只约束买入；
  - Condition：熔断时买条件保持 armed，卖条件继续；卖条件不占买入预算；
  - 新增 `tests/test_liquidation_safety.py` 6 项；全量 **1192 passed / 13 skipped**；
  - 发布 v0.12.27；G2-5 标 done，G2-6/7 仍待做（NAV/ADV + 切片）。

- [x] **T168 verify-instance 交易日开盘前不假红**（2026-12-07）：
  - v0.12.27 部署后 00:10 验收：交易日 09:40 前 `minute_bars=0` /
    `prices_ready=False` / 分时不可用被判 FAIL；
  - 脚本加 `PREOPEN`（交易日 <09:40）：三项降 WARN；09:40 后恢复严格；
  - 非交易日语义不变；纯验收脚本，无交易逻辑变更；发布 v0.12.28；
  - :8080 部署 v0.12.28：release-gate **GO**（1192 passed / 13 skipped），
    verify-instance **PASS** + 2 条开盘前 WARN；
  - 盘前最终排练（副本）：`unfreeze_t1('2026-12-07')` 解冻 4 条，
    三笔 SELL 全部入 `rq_intents(queued)`，副本 orders 仍 54（无新增）。

- [x] **T169 G2-6 风控预算规模化 + G2-7 卖出切片**（2026-12-07）：
  - `RiskManager` 支持 `max_single_order_pct_nav/floor/ceiling`；
    `cap=min(ceiling,max(floor,NAV×pct))`，pct=0 回旧固定上限；
    现网 10%/5k/500k，AI prompt 用 `_prompt_order_cap` 显示实际上限；
  - 新增 `engine/sell_slicing.py`：ADV 参与率切片、子单不丢量、offset 递增；
    `rq_intents` 支持 `detail.not_before`，`pending` 只返回到点子单；
  - Agent/规则/条件单 rqalpha 卖出接入切片；`sell_participation=0` 关闭；
  - 新增/扩展 `tests/test_liquidation_safety.py`（NAV% + 切片 + 队列 + 引擎）；
  - 全量 **1197 passed / 13 skipped**；发布 v0.12.29；G2-6/7 标 done；
  - :8080 部署 v0.12.29：release-gate **GO**（1197 passed / 13 skipped），
    verify-instance **PASS**（开盘前 2 WARN）；
  - 盘前副本最终排练：`cap@100k=10000`、`cap@1m=100000`；三笔 SELL
    仍正常入队（ADV 远大于 10% 参与率，不触发切片），副本 orders 仍 54。

- [x] **T170 G2-3a 影子观察日报（只读）**（2026-12-07）：
  - 新增 `utils/shadow_report.py`：只读 `op_log[matching:shadow]`，
    汇总总数/按日/按标的/按来源/按拒因/买入尝试近似占比；
  - CLI `matching shadow --days 14 --json`；不写账本、不改 rate；
  - 新增 `tests/test_shadow_report.py` 2 项；全量 **1199 passed / 13 skipped**；
  - 发布 v0.12.30；G2-3a 标 done。

- [x] **T171 G3-1a 策略归因 + G3-3 数据口径定稿**（2026-12-07）：
  - 新增 `strategy/attribution.py`：标的→策略取 `strategy_alloc_pos`
    最近买入归属；日/周报新增 `strategy_attribution`（现金/费用/持仓
    浮盈/`unassigned`），明确“历史换手不追溯”；
  - 新增 `docs/data-caliber.md`：双源保留 + `data qfq-check` 门禁 +
    parity 同源/`--source raw` 隔离；不强制单一复权源；
  - 新增 `tests/test_strategy_attribution.py`；全量 **1200 passed / 13 skipped**；
  - 发布 v0.12.31；G3-1a/G3-3 标 done，G3-1b（历史精确）待做。

- [x] **T172 G4-2 恢复演练 + G4-3 安全巡检**（2026-12-07）：
  - :8080 `ledger drill --work-dir /tmp/ledger-drill-8080`：**ok**，
    7 表行数全匹配（account 1 / positions 7 / orders 54 / fills 53 /
    nav 45 / op_log 916 / risk_state 34）；生产恢复仍需停服务+人工核对；
  - :8080 `security audit`：0 fail / 1 warn（面板默认 `0.0.0.0`，局域网），
    secrets 600 / gitignored / 未跟踪 / admin_token 长度 43 均通过；
  - G4-2 标 done，G4-3 标 in_progress（剩密钥轮换演练/外部身份复核）；
  - **代码冻结 2026-12-07 01:40**：此后只做只读检查；剩余高风险项
    G3-1b（历史订单/成交 strategy 字段）、G4-5（启动 CWD/配置加固）
    放到开盘后，避免盘中/开盘前改启动与账本 schema；
  - 已排 08:45 开盘前只读检查 + 09:45 计划执行核对自动任务。

- [x] **T173 12-07 开盘执行核对（只读）**（2026-12-07 09:45）：
  - plan #37 `done`（09:31:49 消费）；orders 55–57 三笔卖出全部
    `filled`，成交 002192 600@41.64 / 300390 200@32.80 / 002709 400@23.87，
    无新买入；
  - T+1：4 条 freeze 全部 `is_unfrozen=1`；剩余持仓 000792/002648/601899/603998；
    现金 53,270.92；
  - rq_intents 三笔均 `executed`；`matching:shadow` 0 行（本时段无买入尝试，
    属预期）；
  - conditional：旧 7 条（12-05/12-06 到期）全部 `expired`；
    09:30/09:45 `ai:event` 新建 6 条 armed（未触发）：4 买 + 2 卖；
  - **盘中观察项（未改代码）**：179–182 买入条件 value 15k/20k，高于当前
    10% NAV 单笔上限（约 9.3k），触发时会被风控拒；180/181 是当日已卖出的
    300390/002192，触发时按“离场优先”应拒买；
  - verify-instance **PASS**（分钟线 52 行/最新 09:35，prices_ready=True，
    today_pnl=417.80）；ops **0 red/0 warn**；m3 **10 green/1 warn/0 red**
    （warn=NAV 未到 21:10 收盘窗口）；
  - 收盘后复核上述买入条件是否应撤销/调整参数。

- [x] **T174 修 :8081 m3 engine 心跳假红**（2026-12-07）：
  - :8081 m3 red：`heartbeat 应跳未跳 ['engine']`，但 ops 心跳全绿、
    服务 active；根因是 :8081 `engine.enabled=false / executor=legacy`
    本来不跑规则引擎，m3 仍要求 engine 300s 心跳；
  - `check_heartbeat` 增加 `engine_enabled`：false 时移除 engine 阈值并
    标注；true 时保持严格；None fail-closed；
  - `verify_all`/`daily_check`/CLI 贯通 `engine.enabled`；
  - 新增 `tests/test_m3_heartbeat_disabled.py` 2 项；全量 **1202 passed / 13 skipped**；
  - 发布 v0.12.32；随后 vendor 到母项目并复核 :8081；
  - 母项目本地 vendor commit `2d34195`，`paper-trading-parent` 重启到
    0.12.32；修复后 m3 **red=0**（heartbeat 转 warn：不在应跳时段 +
    engine 不适用），ops **0 red/0 warn**，verify-instance **PASS**；
  - 已在母项目提交 issue：`oldfunk/stock-dashboard#17`（根因/证据/修复/
    本地 commit，待母项目复核推送）。

- [x] **T175 G4-5 启动加固 + G3-1b 成交策略归属**（2026-12-07）：
  - `TradingBridge`：错 CWD 相对 DB 在包根存在时拒绝建空库；配置不存在
    WARN/default、存在但解析失败/为空拒启动；`config_source` 进 status；
  - `Order.strategy` + `orders/fills.strategy` 旧库幂等迁移；Agent/规则/
    条件单/ rqalpha 意图全链路写入；`strategy_attribution` 优先 fill.strategy；
  - 新增 `test_startup_hardening_t3.py` 4 项、策略归属 3 项；修正
    `test_schedule` 子进程显式绝对 DB；
  - 全量 **1209 passed / 13 skipped**；发布 v0.12.33；收盘后部署；
  - :8080 已部署 v0.12.33：release-gate **GO**（1209 passed / 13 skipped），
    verify-instance **PASS**（次日开盘前 2 WARN）；
  - :8081 已 vendor v0.12.33（母本地 commit `3662ec0`）：m3 **red=0**、
    ops 0 red、verify-instance **PASS**；
  - 两份 12-08 计划（#38/#30）均无买卖动作（全 hold），重点只确认无意外下单。
  - **issue #3 已关闭**（2026-12-08）：附 v0.12.33 修复证据与两实例验证。

- [x] **T176 AI 计划摘要与 actions 一致性**（2026-12-08）：
  - 发现 :8081 plan #30 摘要称“执行1笔买入 002215 100股”，但 actions
    是 hold（不会下单）——旧 `summary_issues` 只校验“已成交”，计划阶段
    的“买入”声称漏过；
  - 新增 `plan_summary_issues` + `deterministic_plan_summary`；保存计划前
    校验，不一致降级确定性摘要并写 `summary_meta`；
  - 只改文案，不改 actions/orders/fills；plan #30 旧摘要保留（无资金风险）；
  - 新增 1 项测试；全量 **1210 passed / 13 skipped**；发布 v0.12.34。

- [x] **T177 G3-2 多基准 + 风格暴露**（2026-12-08）：
  - `BENCHMARK_CODES` 三个基准并列（`benchmarks`），原 `benchmark`/`excess`
    保持不变，消费方零变化；
  - `mother.style_snapshot` 只读 `stock_snapshot.market_cap/pe_ttm/pe/pb`；
  - `style_exposure`：规模（≥200/50 亿）+ 估值（PE<15/15–35/>35/亏损）分桶
    与权重；空值/无行归“未知”，母库不可用显式 `available=false`；
  - 动量暂不做：母库无稳定动量字段，等提供后再扩；
  - 新增 3 项测试；全量 **1214 passed / 13 skipped**；发布 v0.12.35。
  - :8080 已部署 v0.12.35：release-gate **GO**、verify **PASS**；`/api/report`
    `benchmarks` 3 个、`style_exposure` available（持仓 4/4 已知）；
  - :8081 已 vendor v0.12.35（母本地 commit `47107a5`）：m3 red=0、
    verify **PASS**。

- [x] **T178 G4-3 写口令轮换 + 外部身份复核**（2026-12-08）：
  - 新增 `security rotate-token`：生成新 `admin_token`、保留 provider Key，
    旧口令立即失效；`--secrets` 可对临时副本演练；
  - 修 `security` 子解析器 `--secrets` 默认值覆盖全局参数的问题；
  - `docs/security-review.md` 增“写口令轮换”步骤；`AGENTS.md` 补命令；
  - 外部身份：两服务均 `nec` 用户，secrets 均 `-rw------- nec nec`；
    audit :8080 0 fail/1 warn、:8081 0 fail/2 warn（已知）；
  - 生产不在夜间强制轮换（会打断用户浏览器口令），演练用 /tmp 副本；
  - 新增 2 项测试；全量 **1216 passed / 13 skipped**；发布 v0.12.36。
  - :8080 部署 v0.12.36：release-gate **GO**、verify **PASS**；
  - 轮换演练（/tmp 副本）：`rotated=True`、新口径文件一致、旧口令 `_admin_ok=False`、
    新口令 `True`、provider Key 保留、副本权限 0600；
  - :8081 vendor v0.12.36（母本地 commit `454a0ae`）：m3 red=0、verify **PASS**。

- [x] **T179 撤销条件单保留原 detail + 夜间复核 179–182/186**（2026-12-08）：
  - `ConditionalOrders.cancel` 旧实现把 `detail` 整列覆盖成一句原因，丢原始
    raw/note；改为读出 JSON、追加 `cancel_why/cancelled_at` 再写回；
  - 5 条买入条件 179/180/181/182/186 触发金额 15k/20k > NAV10% 上限
    （约 9.3k），且与计划 #38“不新建仓位”冲突；已撤销并写明原因；
  - 保留卖出 183/184/185（持仓 900/400/800 股均有可用）；
  - 新增断言；全量 **1216 passed / 13 skipped**；发布 v0.12.37。
  - :8080 部署 v0.12.37：release-gate **GO**、verify **PASS**、ops 0 red；
  - :8081 vendor v0.12.37（母本地 commit `19cd1e4`）：m3 red=0、verify **PASS**；
  - 撤销后 :8080 armed 仅剩卖出 183/184/185。

- [x] **T180 买入条件挂单预裁**（2026-12-08）：
  - `_arm_conditions` 入库前取 `min(agent.max_order_value, NAV% 上限)`：
    value 型超限截断并写 `value_original`；显式 volume 超限拒挂；
  - 避免“挂得上、触发必拒”的条件单噪音，卖出条件不受影响；
  - 新增 1 项测试；全量 **1217 passed / 13 skipped**；发布 v0.12.38。
  - :8080 部署 v0.12.38：release-gate **GO**、verify **PASS**；
  - :8081 vendor v0.12.38（母本地 commit `97d08f1`）：m3 red=0、verify **PASS**。

- [x] **T181 影子参与率 30 天观察（G2-4 材料，只读）**（2026-12-08）：
  - `matching shadow --days 30`：21 笔买入 / 11 个交易日，单笔最大 17,896 元；
  - 影子“本应拒” **0 笔**（缺参考量会 fail-closed 记录，故 0=全部通过）；
  - 结论：当前规模下 5% 参与率零行为变化，但没有接近上限样本；
    建议保持 `max_volume_participation=0`，等大单/低流动性样本再拍板；
  - 文档 `docs/shadow-observation-20261208.md`；不改配置。

- [x] **T182 G3-5 前置：日内研究窗口修正**（2026-12-08）：
  - 生产分钟库已 25 个交易日；首次真实 minute_ma research 样本内为空
    （日线窗口 250 天、分钟仅最后 25 天，60/40 切分把 IS 全切到无分钟区）；
  - 新增 `intraday_days`：日内网格窗口只看分钟覆盖日，≥20 天否则显式报错；
  - 新增 1 项测试；全量 **1218 passed / 13 skipped**；发布 v0.12.39；
  - 下一步：部署后用真实分钟数据重跑 minute_ma/vwap_dev 研究并记录结论。
  - **2026-12-08 真实研究完成**（25 天 / 000792、601899、603998）：
    - `minute_ma`：IS 第 1 名 +3.41% → OOS **-1.73%**，0/5 正超额 → reject；
    - `vwap_dev`：IS 第 1 名 +2.88% → OOS **-2.85%**，0/5 正超额 → reject；
    - 8 票扩样（加 002192/002648/002709/600036/600519）：
      `minute_ma` IS +4.19% → OOS **+0.22%**，仅 **1/5** 正超额 → **overfit_risk**；
    - 结论：当前证据不支持写生产；文档 `docs/research-intraday-20261208.md`；
    - G3-5 关闭，继续积累样本按月重跑。

- [x] **T183 rq worker 超时可配**（2026-12-08）：
  - 真实研究 8 票在 600s 硬上限处 `TimeoutExpired`；
  - `PT_RQ_WORKER_TIMEOUT`（秒，下限 30，默认 600，非法回退）仅用于研究/优化；
  - 新增 1 项测试；全量 **1219 passed / 13 skipped**；发布 v0.12.40；
  - 三票真实研究结论见 `docs/research-intraday-20261208.md`（均 reject）。
  - :8080 部署 v0.12.40：release-gate **GO**、verify **PASS**；
  - :8081 vendor v0.12.40（母本地 commit `ffb845f`）：m3 red=0、verify **PASS**。

- [x] **T184 G4-1 每日巡检收口**（2026-12-08）：
  - 解析 :8080/:8081 `logs/ops.log`：2026-11-28 ~ 12-07 连续 10 天 `red=0`，
    其中 6 个交易日（11-30、12-01~04、12-07），满足“≥5 个交易日误报为 0”；
  - 两实例仅 `qfq` 告警（已知数据口径，需人工看趋势，不是巡检故障）；
  - `m3 daily-check` 当前：cond_chain armed=3 / cancelled=12 / expired=143，
    `cond_loop` green，开盘前无异常；
  - 巡检 cron（21:10 备份 + 21:20 ops）保持；G4-1 关闭。

- [x] **T185 周频调仓（立项口径回正）**（2026-12-09，未发版/未部署）：
  - 立项口径：日频选股 + 周复盘调仓、持有 10–30 个交易日；实际 2.4 个月
    56 笔成交、换手约 4.8x NAV，明显偏日频；
  - 新增 `strategy/cadence.py`：本周调仓日（默认周一，遇假日顺延；周五休市
    回退到本周最后交易日）；
  - `AgentConfig` + `agent.local.yaml`（gitignored）：`rebalance_enabled`
    默认 false（AI 自主）；`rebalance_weekday=0`、`min_holding_days=10`；
    :8081 用 local override 开启，:8080 不强制；三层接线/wiring 无断层；
  - `_execute_actions`：开启时非调仓日 buy 拒；非调仓日常规 sell 拒；未满
    最短持有期的常规 sell 拒；`exit_type` 落审计；止损/止盈/论点破坏/
    时间止损/母策略 AVOID 不受限；
  - `_arm_conditions`：开启时非调仓日拒绝新挂买入条件，卖出条件照常；
  - prompt/默认手册：关闭时只给“节奏建议（非强制）”，开启时写调仓日/维护日；
  - 新增 `test_rebalance_cadence.py` 4 项；`test_agent_local_override.py` 2 项；
  - **按用户要求不 bump 版本/不打 tag/不发 Release/不部署**，待显式发版指令。

- [x] **T186 周末检查与下周方向**（2026-12-12）：
  - 两实例 0.12.40 active、ops 12-08~11 red=0、m3 red=0、verify PASS；
  - :8080 本周 +1.58% vs 沪深300 -0.11%（超额 +1.69pp）；成立以来
    -4.12% vs -8.09%（超额 +3.96pp），MDD 9.13%，健康度 watch；
  - 发现：周频代码未部署（本周买入仍在周三/周四）；周末 daily-check
    有 fees/plan_chain 假黄；plan #42 摘要称“设置条件单”但 conditions 为空；
    有色集中度 60.2%；:8081 99.3% 现金（母信号无 BUY/安全边际，按价值纪律
    持有现金，不是故障）；
  - 报告 `docs/weekend-review-20261212.md`；下一步：:8081 价值策略上线、
    修假黄/摘要一致性 → 行业上限暂不动；不新增日内策略。

- [x] **T187 实例级 `agent.local.yaml`（2026-12-12，未发版）**：
  - 用户口径：:8080 保持 AI 自主，不强制周频；:8081 是母项目价值策略实例；
    两实例同一份代码，只允许策略/频率配置差异；
  - `load_config` 读取与 `config.yaml` 同目录的 `agent.local.yaml`
    （gitignored），只覆盖 `agent` 段；支持 `agent:` 或顶层键两种写法；
  - 默认 `config.yaml` 的 `rebalance_enabled` 保持 **false**；
    :8081 只在 local override 开启，不动默认/不 fork 代码；
  - 新增 `tests/test_agent_local_override.py` 2 项；全量 **1225 passed / 13 skipped**；
  - 周末发现 `test_liquidation_safety._seed_position` 用 `now+1天` 解冻：
    周六跑时 +1 落在周日（T+1 解冻日已跳到周一），4 项清仓安全测试假红；
    改为 `now+7天`，与周末/节假日无关；
  - 未 bump 版本/未部署。

- [x] **T188 :8081 母项目价值策略手册（2026-12-12，未发版）**：
  - 用户定位：:8080 独立/万能型自主交易；:8081 依赖母项目价值策略，
    按母信号/分析做投资研究；两者不是“主/实验”关系；
  - 新增 `strategy/mother_playbook.py::MOTHER_VALUE_RULES`：安全边际
    （母 signal=BUY + buy_zone + 目标价折价/估值）、质量（ROE/OCF/负债）、
    仓位（25%/90%/5 只/首笔 1/3–1/2/不补跌）、持有 10–30 日、卖出
    （AVOID/stop_loss/take_profit/论点破坏/30 日时间止损）、不参考 MA；
  - `mother_scheme` 接入该手册（此前 rules 为空，只有 5 行 MOTHER_RULES）；
  - 新增 `tests/test_mother_playbook.py` 3 项；全量 **1228 passed / 13 skipped**；
  - 文档 `docs/value-strategy-8081.md`；:8081 的 `agent.local.yaml` 开启
    周频作为价值纪律；:8080 默认仍 `rebalance_enabled=false`；
  - 未 bump 版本/未部署。

- [x] **T189 v0.12.42 双实例分工发布**（2026-12-12）：
  - :8080 独立/万能型 AI 自主；默认 `rebalance_enabled=false`，不强制周频；
  - :8081 母项目价值策略：`MOTHER_VALUE_RULES` + `agent.local.yaml`
    开启周频/最短持有期（价值纪律）；
  - `agent.local.yaml` 实例级覆盖（gitignored）；两实例同一份代码；
  - `strategy value-cards` 只读价值研究卡；:8081 上下文自动附带；
  - 母信号审计：最新一轮 1 BUY / 9 空信号 / 5 个买入区间与现价差 1.5x+；
  - 全量 **1231 passed / 13 skipped**；tag v0.12.42；release-gate / vendor /
    两实例 verify 结果见发布记录。
  - :8080 部署 v0.12.42：release-gate **GO**（首跑因契约探针误报 NO-GO，
    修在 v0.12.42 后 GO）、verify **PASS**；`strategy value-cards` 实测可用。
  - :8081 vendor v0.12.42（母本地 commit `04b87e5`）；`agent.local.yaml`
    开启 `rebalance_enabled=true / weekday=0 / min_holding_days=10`；
    `scheme=mother`、价值手册已进 rules；m3 red=0、verify **PASS**。
  - 两实例版本统一 v0.12.42；差异只有 :8081 的 local 价值纪律配置。
  - 已建下周一 08:45/09:45 双实例检查自动化；周二 09:45 维护日检查、
    周五 17:50 下周计划检查。

- [x] **T190 交易策略优化阶段（2026-12-12，未发版）**：
  - 文档 `docs/trading-strategy-doctrine.md`：母项目只做分析、子项目读报告
    做策略；周=验证、月=归因、季=评策略；价值不按周考核；
  - :8080 万能型：general 手册加“风格自主”（trend/value/event/
    mean_reversion），动作声明 `style` 并进审计；仍不强制周频；
  - :8081 价值：持有目标改 **6–12 个月起、可 3–5 年**；去掉 30 日时间
    止损，改为季度复核/1–2 年无进展才时间止损；价值手册/方案说明同步；
  - `mother.analysis_reports`：解析 `ai_analysis` 的 verdict、margin_of_safety、
    price_tiers、moat/management/info_grade/veto/mirror/reverse_thinking；
    `value-cards` 输出 `analysis` 块与 flags；`screening_detail` 不塞长文本；
  - `strategy value-scorecard`：母 BUY/HOLD/AVOID 前向 20/60/120 日超额/
    胜率，按 confidence/verdict 分组；用于周验证，不要求周交易；
  - 全量 **1234 passed / 13 skipped**；
  - 生产仍 0.12.42；:8081 `min_holding_days` 暂 10（与新 6–12 月口径
    不匹配），下一版部署时改 120；**未 bump/未发版/未部署**。

- [x] **T191 v0.12.45 策略优化阶段发布 + 仓库卫生**（2026-12-12）：
  - 版本 v0.12.45；全量 **1234 passed / 13 skipped**；
  - 新增 `scripts/repo_hygiene.py` 并接入 `release-gate`（`--strict`）：
    禁止跟踪 secrets/DB/logs/backups/var/本地配置/缓存，检查 >5MB 与密钥串；
  - `docs/repo-hygiene.md` + AGENTS 提交卫生硬规则；
  - 远端清理：删除 43 个已合并历史分支；保留 main + 3 个未合并分支；
  - 两实例同 tag v0.12.45；:8080 自主；:8081 价值 + local
    `min_holding_days=120`；发布记录见 `docs/release-v0.12.45.md`。
  - :8080 release-gate **GO**（repo hygiene PASS、1234 tests）、verify **PASS**；
  - :8081 vendor v0.12.45（母本地 commit `755443d`）；`agent.local.yaml`
    `rebalance_enabled=true / weekday=0 / min_holding_days=120`；
    价值手册 6–12 月/3–5 年、`value_cards.analysis` 可用；m3 red=0、
    verify **PASS**；
  - `value-scorecard` 实测可用（769 条 outcome；BUY/AVOID/HOLD 分组；
    最新信号 27 只：1 BUY/5 HOLD/12 AVOID/9 空）。

- [x] **T192 价值信号 cohort 研究（2026-12-13，未发版）**：
  - `analysis_outcome` 1,538 行（双基准）→ 去重 746 条；20日 386、60日 378、
    **120日 0**；
  - BUY 20日均超额 +10.39pp / 胜率 91.3%，但仅 23 个样本且集中在 7 月
    强势阶段；8 月整体 -1.72pp → **不能当策略有效的证明**；
  - 高 confidence 反而 -0.63pp；MOS 分桶不单调；verdict 文本覆盖不足；
  - 自算 90 日：BUY 对沪深300 +12.87pp，但**同日横截面 BUY−全池
    20/60 日约 0、90 日 -4.71pp** ⇒ 超额主要是池子/风格 beta，不是
    横截面选股 alpha；AVOID 也不是“会跌”；
  - `value-scorecard` 增强：按 stock/date/signal 去重、verdict 规范化、
    by_mos/by_month、`sufficient_20/60/120`、单位 pp、warnings；
  - 报告 `docs/signal-research-20261213.md`；
  - 结论：**继续周验证/月归因/季评策略，不因短窗成绩改 :8081 频率**；
  - 未 bump/未发版/未部署。

- [x] **T193 `strategy value-cohort` 常驻研究工具（2026-12-13，未发版）**：
  - 新增 `strategy/value_cohort.py` + CLI `strategy value-cohort`：
    自算 20/60/90/120 日 T+1 前向收益（不依赖母库 `ret_120`）；
  - 输出 `by_signal`（相对基准超额）与 `cross_section`
    （同日 BUY−全池 / BUY−AVOID / HOLD−全池），剔除池子/风格 beta；
  - 自动 warning：120 日样本 0、20 日 <100、横截面日期 <10；
  - 新增 `tests/test_value_cohort.py`；全量 **1235 passed / 13 skipped**；
  - 未 bump/未发版/未部署。

- [x] **T194 价值策略快速门禁（2026-12-13，未发版）**：
  - 新增 `strategy value-gate`：基于同日横截面 60/90 日 spread 做
    `insufficient/watch/candidate/reject` 早期判定；
  - 预注册阈值：60日 n≥6 且 ≤0 → reject；≥+2pp 且胜率≥55%、90日不转负
    → candidate；90日 ≤0 → reject；
  - 当前生产数据判定 **reject（暂不加新价值暴露）**：60日 -0.04pp/7 日期、
    90日 -4.71pp/7 日期；不清现有仓位；
  - 文档 `docs/value-validation-gates.md`；
  - 全量 **1235 passed / 13 skipped**；未 bump/未发版/未部署。

- [x] **T195 :8081 改为完全遵循母项目（2026-12-13，未发版）**：
  - 用户口径：:8081 不做额外投资限制，完全遵循母项目，否则不算遵循；
  - `MOTHER_VALUE_RULES` 重写：母 signal/buy_zone/verdict/stop/target 为权威；
    子项目不额外加 MOS/护城河/质量/最短持有期/固定周频否决，只保留账户
    执行风控（100 股、T+1、现金、单笔/仓位、涨跌停/停牌）；
  - `mother_scheme` desc/exits、`MOTHER_RULES`、AGENTS、价值策略文档同步；
  - :8081 local 计划改为 `rebalance_enabled=false`（持续追踪，不固定周频）；
  - 研究工具 `value-cards/value-scorecard/value-cohort/value-gate` 只展示/审计，
    不改变母信号执行；
  - 全量 **1235 passed / 13 skipped**；未发版。

- [x] **T196 学术调研启动（2026-12-13，未完成）**：
  - 新增 `docs/research-program.md`：文献→数据/偏差→因子/样本外→影子/纸盘→
    :8080 通用策略验证；
  - 新增 `docs/literature-review-value-20261213.md`：Liu-Stambaugh-Yuan
    (2019) 中国 EP/剔除最小30%、Asness QMJ、Novy-Marx 毛利率、
    Piotroski F-score、Sloan 应计、Jegadeesh-Titman 动量等初步检索；
  - 明确：这是摘要级初步检索，**不是完整全文复现**；不因文献直接扩大暴露；
  - 全量 **1235 passed / 13 skipped**；未发版。

- [x] **T197 母筛选因子 IC 初测（2026-12-13，研究）**：
  - 127 轮 screening_result（20–28 只/轮），T+1 开盘进、20/60/90 日收盘出；
  - 质量类正 IC：净利率 +0.22/+0.33/+0.33、OCF/股 +0.30/+0.39/+0.41、
    毛利率 +0.16/+0.37/+0.37；月度方向 5 个月均为正；
    池内质量 Top20%−Pool：**+3.4/+6.8/+6.4pp**（未扣成本）；
  - 成长类强负：营收增长 -0.30/-0.52/-0.45、净利增长 -0.27/-0.52/-0.42；
    8 月起持续为负；Top20%−Pool **-4.8/-10.1/-10.3pp**；
  - EP -0.10/-0.31/-0.38；母 score -0.13/-0.01/-0.20；
  - 样本仅 5 个月、筛选后池子、窗口重叠、未扣成本 → 只作方向线索，
    不改 :8081 执行；见 `docs/factor-ic-20261213.md`；
  - 未 bump/未发版/未部署。

- [x] **T198 v0.12.45 发布 + :8081 全跟随部署（2026-12-13）**：
  - 全量 **1235 passed / 13 skipped**；tag v0.12.45；GitHub Release；
  - :8080 release-gate **GO**（repo hygiene PASS）、verify **PASS**；
  - :8081 vendor v0.12.45（母本地 commit `491bd64`）；`agent.local.yaml`
    仅 `rebalance_enabled=false`；scheme=mother、价值手册“完全遵循母项目”、
    `value_cards.analysis` 可用；m3 red=0、verify **PASS**；
  - 两实例同版本；:8081 不加子项目投资否决，持续追踪母信号；
  - 研究：文献初步 + 因子 IC 初测已完成；全市场/长样本/点时/成本/样本外
    仍在 `docs/research-program.md` 进行中，不宣称策略有效。

- [x] **T199 策略部件审视与通用手册质量提示（2026-12-13，未发版）**：
  - `docs/strategy-component-review-20261213.md`：数据/选股/仓位/执行/
    风控/离场/评价/配置逐项审视；
  - :8081 保持完全遵循母项目、`rebalance_enabled=false`、不额外否决；
  - :8080 `GENERAL_RULES` 增加“质量/现金流优先、高增长/高估值不追”
    的可解释提示（非硬过滤），保留 AI 自主；
  - 建立 12-19 周六 09:30 价值信号周验证自动化（cohort/gate/scorecard）；
  - 全量 **1235 passed / 13 skipped**；未 bump/未发版/未部署。

- [x] **T200 影子价值组合模拟（2026-12-13，研究）**：
  - 新增 `strategy shadow-value`：按母 BUY/AVOID、下一交易日开盘执行、
    T+1/费用/滑点、最多 5 只/20% 权重/持有 60–120 日；
  - 2026-07~12 结果：
    - BUY+buy_zone：+1.03% vs 沪深300 -16.10%、池子等权 -9.45%，
      MDD -6.48%，22 笔/9 平仓；
    - 所有 BUY（忽略 zone）：+9.00%，但不符合母 buy_zone，只作对照；
  - 结论：支持继续研究，不是策略有效证明；样本仅 5 个月/9 个平仓；
  - 文档 `docs/shadow-value-20261213.md`；全量 **1239 passed / 13 skipped**；
  - 未 bump/未发版/未部署。

- [x] **T201 v0.12.45 反机械执行 + 数据质量闸（2026-12-13）**：
  - 用户指出“完全按照母项目”是抠字眼；新增 `docs/decision-principles.md`
    + AGENTS 0.1：分析/执行分层、不机械照字面、数据 fail-closed；
  - `buy_violation`：BUY 但 buy_zone 缺失 → 拒绝；现价与区间偏离 >50%
    → 明确“疑数据口径/单位异常”并拒绝；不添加 MOS/护城河投资否决；
  - :8081 `rebalance_enabled=false`，持续追踪；数据闸只管坏数据；
  - 新增 2 项测试；全量 **1239 passed / 13 skipped**；发布 v0.12.45；
  - 发布结果见 `docs/release-v0.12.45.md`。
  - :8080 release-gate **GO**（repo hygiene PASS）、verify **PASS**；
  - :8081 vendor v0.12.45（母本地 commit `17fd73b`）；`agent.local.yaml`
    仅 `rebalance_enabled=false`；规则“遵循母方向+数据质量闸”；m3 red=0、
    verify **PASS**；
  - 两实例统一 0.12.45；周一自动化已更新。

- [x] **T202 母侧审计复核 v0.12.45（2026-12-13，v0.12.46）**：
  - 上游 `stock-dashboard` 审计（Issue #18）五条发现逐条复现，全部成立：
    `N/A`/`暂无`/`不适用` 等占位区间放行、PE/PB 文本误当价格、
    价格+市值混合文本整段放行、买入条件单绕过母信号闸、AVOID 不撤销
    已挂买入条件、`_held_trading_days` 只看 30 根日线；
  - 修复：`classify_buy_zone` 三分类（price/market_cap/invalid）；
    占位/否定/PE/PB → fail-closed；混合文本取价格部分；明确“亿/市值”
    为已声明例外（只校验 signal）；`_arm_conditions` 接母信号闸并撤销
    失效买入条件；`ConditionRunner` 触发时再校验；持有期窗口不足时补取；
  - 文档纠正：执行口径以 `ai_trade_strategy` 为准，`ai_analysis` 只用于
    研究卡展示，不额外作为子项目否决；
  - 新增解析/闸门/触发/持有期测试；全量 **1281 passed / 14 skipped**；
    发布 v0.12.46（tag `e3f8e3f`）；
  - :8080 release-gate **GO**、verify **PASS**；:8081 按 tag 干净 vendor
    （母仓 `bd2a4a4`）：母 gate **1716 passed**、vendor **1281 passed**，
    verify **PASS**、m3 red=0；过期条件单 #2 已标 expired。

- [x] **T204 无空格 PE/PB 区间残余收口（2026-12-13，v0.12.47）**：
  - 母侧独立复核 v0.12.46 发现 `PE8-12`/`PE8-12元`/`PB2.5-2.8` 仍可能被
    当价格（Issue #19）；复核确认，属低概率残余；
  - `_VALUATION` 去掉 `\b`；价格匹配后检查紧邻前缀 PE/PB/市盈率/市净率
    与后缀“倍”；保留“远处估值 + 近处价格”的真实区间；
  - 新增拒绝/保护用例；全量 **1291 passed / 14 skipped**；发布 v0.12.47；
  - :8080 release-gate **GO**、verify **PASS**；:8081 按 tag vendor
    （母仓 `25aaf28`）：母 gate **1716**、vendor **1291**、verify **PASS**、
    m3 red=0；Issue #19 关闭。

- [x] **T205 影子组合成本/容量敏感性（2026-12-13，研究）**：
  - 修正影子组合滑点口径：旧实现只加买入滑点、卖出未减；改为双边后
    s=0.01 的 zone 变体 **+0.87%**（原 +1.03%），MDD -6.55%；
  - 压力：s=0.05 -0.72%、s=0.10 **-2.67%**、s=0.20 -6.18%、
    s=0.30 -9.81%；0.10 元下 3/5/10 只分别为 -2.09%/-2.67%/-0.36%，
    10 只 MDD -4.00%；
  - 对照：所有 BUY（忽略 zone）s=0.01 +8.80%、s=0.10 +4.32%，仅研究对照；
  - 结论：成本是一阶变量，旧 +1.03% 不能当 alpha；不改变 :8081 执行；
  - 文档 `docs/shadow-cost-20261213.md`；全量 **1292 passed / 14 skipped**；
    已随 v0.12.48 发版。

- [x] **T206 :8080 通用规则基线样本外（2026-12-13，研究）**：
  - 17 只池标的、250 日、前 150 日选参/后 100 日检验；
  - MA cross：3/5 OOS 为正，但样本内第 1 名 OOS 超额仅 **+0.09%**，
    oracle +1.19%，过拟合差距 1.1pp；
  - RSI zone：0/5 OOS 为正，样本内第 1 名 OOS **-2.98%**，
    工具 `decision=reject`；
  - 结论：无证据把 MA/RSI 参数写进生产；:8080 继续 AI 自主，:8081 不受影响；
  - 文档 `docs/general-strategy-oos-20261213.md`；全量 **1292 passed / 14 skipped**；
    已随 v0.12.48 发版（仅文档）。

- [x] **T207 仓库卫生（2026-12-13，审计 #17 P2）**：
  - `git worktree prune` 清除 33 个失效 worktree；当前只剩主树 +
    `pt-hotfix` + `pt-pr6`，无 prunable；
  - 删除 42 个已完全合并的本地分支（先确认 `git branch --no-merged main`
    为空；逐个 `git branch -d`，不强制）；
  - 保留未合并 `worker/batch1-qoder`（ahead 10）与当前 worktree 使用的
    `hotfix/1118-fill-key`、`review/pr6`；未改代码。

- [x] **T203 审计分支 muse/t86-wiring-fix 复核合并（2026-12-13）**：
  - 逐 diff 复核 + 分支全量 892 passed / 14 skipped（2 条失败为本分支
    基线早于 main 的周末日期夹具，main 已修，非分支引入）；
  - 保留 5 项仍有效修复：`_raw_has_today` fail-closed、`close_prices`
    require_today、`_submitted_keys` 真提交才占位、`extra` 禁覆盖顶层键、
    `aggregate_day_from_minutes` 只回退上一交易日；
  - `cli.py` tick 写回取 main 的 `apply_outcomes` + 策略归属，**不**采用
    分支旧版 mark 写法；合并后全量 **1247 passed / 14 skipped**；
  - 结论：不因“审计”标签直接放行，保留证据、删除已被 main 超越的重复改动。

- [x] **T208 交易上限假拒绝/隐藏上限系统修复（2026-12-16，v0.12.48）**：
  - 复核 :8080 交易记录：近 10 日 127 条“拒绝：超出单轮处理上限 8 条”
    全是 hold；历史 11-23 真的挡过 buy 600519 + sell 000426；当前
    `max_orders_per_run=3` 不是问题，12-15 三笔买单全部成交；
  - 修复 `agent/loop.py` 移除 `n_cap` 截断：hold 正常记录，≥8 卖单后
    买单不再被丢；保留卖→买→hold 排序与 `max_orders_per_run` 买单上限；
  - 修复 `mother_strategy.clean_mother_actions`：卖单不再占买单额度；
  - 修复 `dashboard.py /api/cond/tick`：日预算读配置，不硬编码 8；
  - 保留有意义上限：单轮买单 3、规则/条件日预算、事件复盘 LLM 预算、
    单笔 NAV%/仓位/现金/T+1；未改 rqalpha L1；
  - 回归测试：大量 hold 全记录、hold 不挤交易、≥9 卖单后买单可执行、
    母方案卖单不占买单额度、面板日预算读配置；
  - 全量 **1294 passed / 14 skipped**；发布 v0.12.48（tag `f4ae215`）；
  - :8080 release-gate **GO**、verify **PASS**；:8081 vendor gate 母 **1716**、
    vendor **1294**；:8081 空仓导致 `minute_bars=0` verify 假 FAIL，由 T209
    修 `verify-instance.sh`。

- [x] **T209 空仓 verify-instance 假红修复（2026-12-16，v0.12.49）**：
  - :8081 12-16 卖出 002215 后清仓；`minute_sync_mother.sh` 只取持仓 ⇒
    无分钟线；`verify-instance.sh` 对交易日 `minute_bars=0` 判 FAIL；
  - 修复：检查 `positions where total_volume>0`，0 持仓时 WARN 跳过；
    非交易日/盘前保留 WARN，有持仓仍严格 FAIL；
  - 新增源级回归测试；全量 **1295 passed / 14 skipped**；发布 v0.12.49
    （tag `d4e175c`）；
  - :8080 release-gate **GO**、verify **PASS**；:8081 按 tag vendor
    （母仓 `6e5e80b`）：母 **1716** / vendor **1295**，verify **PASS**
    （空仓 minute WARN）、m3 verify/daily-check red=0。

- [x] **T210 daily-check 降噪与行情源空窗扫描（审计分支 cfe9130，纳入 v0.12.50）**：
  - 复核分支 diff：无成交日 `fees` 三项为 0 改 skip（原每天固定 warn 噪音）；
    新增 `check_quote_source` 扫 `engine.log`/`rq_tick.log` 当日
    `行情源无数据` 空窗（12-14 10:51 漏报项）；
  - targeted 67 passed，合入 main；全量随 v0.12.50 收口。

- [x] **T211 L1 执行底座默认收口（2026-12-19，v0.12.50）**：
  - 周度审计确认：:8080 实盘走 rqalpha，但 :8081 无 `engine.local.yaml`/
    无 rq tick cron/`rq_intents=0`，计划单仍走 legacy `PaperBroker.submit_order`；
    另有手动 CLI 单直撮、run_daily/main.py 旧入口、strategy compare 硬编码
    legacy 回测、`engine/config.py` 默认 legacy 等残留 —— 立项约束未收口；
  - 修复：DEFAULTS 与 `executor_from_config` 缺省切 rqalpha（config.yaml 补
    `executor: rqalpha`）；CLI 手动单在 rqalpha 下入 `rq_intents`
    （`rule_ref=manual`）并 fail-closed 未知底座；`run_daily`/`main.py` 在
    rqalpha 下拒绝旧自研撮合；`strategy compare`/dashboard/CLI/research 回测
    默认 rqalpha，legacy 仅显式回滚；`ops check` 在 rqalpha 下检查 rq_tick
    （及已安装 minute）心跳；`verify-instance` 校验本实例 rq tick cron，
    `install-instance-cron.sh` 默认装 rq tick（RQ_PYTHON）；
  - 保留项（用户 2026-12-19 批准全部迁移）：PaperBroker 持久账本/T+1/NAV
    作为 L2 镜像（唯一写入=rqalpha 成交 evidence），RiskManager 为框架缺口
    保留件，legacy 回滚开关仅显式可达；
  - 回归测试锁定默认/失败路径/手动队列/旧入口拒绝/ops 心跳；全量
    **1307 passed / 14 skipped**。

- [x] **T212 :8081 迁移 rqalpha 实盘执行（2026-12-19，v0.12.50）**：
  - 切换前隔离副本 parity：真实 :8081 账本副本（cash 93,981.97，002215/
    002648 各 100）→ rqalpha 1m 会话 2026-12-18 09:31 卖 002215 100 成交
    6.70、费 5.3417（佣 5/印 0.335/过户 0.0067）、fills=1/rejects=0 →
    `post_session` 落单 16、现金 94,646.63、持仓只剩 002648 100，逐笔一致；
    `rq tick` 空队列返回 idle 并写心跳（vendor 0.12.50 代码复跑一致）；
  - 生产切换：备份账本（`paper_account.20261219T174331.db`）→ 写入
    `paper_trading/engine.local.yaml`（`executor: rqalpha`）→ crontab 增加
    :8081 专属 `rq tick`（rq-engine venv，日志 `rq_tick.log`，state 在 vendor
    `var/`）→ vendor v0.12.50（母仓 `043b180`）→ 重启服务；
  - 迁移发现数据供给缺口：:8081 原 raw 只采持仓 ⇒ 切 rqalpha 后 m3 `raw_gate`
    报红（config 池 10/10 落后 15 交易日）；回填全 `stock_pool` 41 只 raw
    （3608 行）+ crontab 08:40/15:40/20:40 全池 `data fetch-raw`；复核
    `raw_gate` 绿、m3 daily-check **red=0**（warn=周末 plan_chain/heartbeat）、
    `ops check` red=[]/warn=[]；
  - 验收：:8080 release-gate **GO**（1307/14）、verify PASS；:8081 vendor gate
    母 **1734** / vendor **1307**、verify PASS（注：v0.12.50 EXECUTOR 命令替换
    bug 使 verify 的 executor 检查 WARN，v0.12.51 修复）；executor=rqalpha、
    rq tick 首跳 idle 写心跳、备份齐全；不放宽任何风控/数据闸。

- [x] **T214 verify-instance 无 venv 实例底座判断修复（v0.12.52）**：
  - v0.12.51 实测 :8081 verify PASS 但 EXECUTOR WARN：vendor 根没有
    `venv`/`.venv`，脚本回退系统 python3（无 numpy），原判断块 import
    `integration.rq_engine.ledger` 经 `rq_engine/__init__.py` 触发 numpy 报错；
  - 修复：只导入 `paper_trading.engine.config.load_engine_config`，按相同语义
    判定（缺省 rqalpha / legacy|rqalpha 合法 / 其他 unknown），不依赖 numpy；
  - 验证：Windows 本地 **1314 passed / 15 skipped**（verify 功能测试在
    Linux gate 运行）；发布 v0.12.52（tag `4650c4f`）；:8080 release-gate **GO**
    （1315/14、ops red=[]/warn=qfq、m3 red=0、面板五接口 200）、verify-instance
    0.12.52 **PASS**（executor=rqalpha、本实例 rq tick cron OK）、重启 health 200；
    :8081 按 tag vendor（母仓 `6038044`、gate 母 1737 / vendor 1315）、
    verify-instance 0.12.52 **PASS**（executor=rqalpha + rq tick cron OK）、
    m3 daily-check red=0（warn=周末 plan_chain/heartbeat）、ops red=[]/warn=[]、
    重启 health 200。

- [x] **T213 :8081 卖出纪律/计划事实校验 + verify-instance 底座修复（Issue #21，v0.12.51）**：
  - 修复 v0.12.50 verify-instance 的 EXECUTOR bash 命令替换 heredoc 运行时
    语法错误（executor 读成空、rq tick cron 检查降级 WARN）：改 `python -c`
    + `EXECUTOR_BEGIN/END` 标记，新增 Linux bash 功能回归测试；
  - 卖出纪律：`mother_strategy.sell_violation`/`classify_exit_type` 统一推断；
    非 AVOID 常规卖出必须有止损/止盈/论点破坏证据（母子盾价位反向时拒绝
    假止损/假止盈），AVOID/保护性离场放行；计划整备 `clean_mother_actions`
    + 执行层 `_mother_sell_block` 双闸；plan #36 式 BUY 下 `mother_avoid`
    清仓直接拒绝；`clean_mother_actions(... prices=canonical)` 不采信 AI
    自报价格，缺 canonical 价 fail-closed；
  - 计划日期/额度事实：`time_anchor`/`today_activity`/`execution_limits`
    进 context + 系统提示（今日只指生成日、卖出不占买入额度）；新增
    `plan_claim_issues` 标出“今日已买入/已用 N 笔额度”与当日 0 笔实际买入
    不符的断言并写入 summary_meta；MOTHER_RULES/价值手册同步；
  - 计划池对齐：`mother_scheme.universe_limit` 15→20（对齐母
    `selected_for_ai=20`，避免漏 rank18/20 BUY）；生产 :8081 agent cron
    `--pool-limit` 同步 20；
  - 边界不变：不新增 MOS/护城河/质量/最短持有期/固定周频等投资否决；
  - 全量 **1314 passed / 15 skipped（Windows；Linux 生产 gate 1315/14）**；
    `install-instance-cron.sh` 增全池 raw cron（`RAW_TICK=1`；v0.12.50 迁移
    发现 raw_gate 红）；发布 v0.12.51（tag `6b64e31`）；
  - :8080 release-gate **GO**（1315/14、ops red=[]/warn=qfq、m3 red=0、面板五接口
    200）、verify-instance 0.12.51 **PASS**（executor=rqalpha、本实例 rq tick cron OK）、
    重启 health 200；:8081 按 tag vendor（母仓 `13a643b`、gate 母 1734 / vendor
    1315）、verify-instance 0.12.51 PASS（executor 检查因系统 python3 缺 numpy
    仍 WARN，v0.12.52 修）、agent cron `--pool-limit 20`、m3 daily-check red=0
    （warn=周末 plan_chain/heartbeat）、ops red=[]/warn=[]、health 200。

- [x] **T215 引擎边界 L1/L2：optimize 默认 rqalpha + 账本 rqalpha 账户快照投影（2026-12-19，v0.12.53）**：
  - 原则（用户 2026-12-19）：开源引擎降低开发难度，不追求占比/零自研；业务/
    策略/风控门禁/适配/审计继续自研；目标=稳定运行+盈利。计划
    `docs/engine-boundary-plan-20261219.md`。
  - L1：`optimize._evaluate/grid_search/walk_forward` 默认 `engine="rqalpha"`，
    仅显式 `"legacy"` 走自研；未知值 `ValueError`；CLI/dashboard/research 的
    legacy 回滚分支传配置 engine 值；新增只读 `scripts/legacy_boundary_audit.py
    --strict`（默认值/config.yaml/optimize 默认全 rqalpha，列 submit_order/
    legacy/Backtester 点）与 `tests/test_legacy_boundary.py`。
  - L2：`account_snapshot.py` 读框架 `stock_account`；`mod_entry` 在
    `POST_SETTLEMENT` 写 evidence `account_snapshot`（无事件/异常写 error）；
    `ledger.post_session` 先验费用三分量/幂等，再做写入前对账（账本+新成交==
    快照现金/持仓，不一致/非法整批拒落）并 `PaperBroker.apply_rqalpha_snapshot`
    投影现金/持仓数量/可卖量/`t1_freeze`；成本元数据（含费 `avg_cost`/
    `entry_day`/`peak_price`）保留；`require_snapshot=True` 有成交缺快照拒落。
    `ledger_init_state(today=)` 剔到期冻结；`rq tick` 开盘释放到期 T+1；
    `record_close_nav` 读投影后账本。
  - 测试/副本：`tests/test_snapshot_projection.py` 11 项；真实 :8081 账本副本
    2026-12-18 rqalpha 1m 买卖双场景 parity：卖 002215 100@6.70 费 5.3417→
    现金 94,646.63、剩 002648 100；买 002648 100@25.47 费 5.02547→现金
    91,429.948、002648 200 股/可卖 100/冻结 100（2026-12-21 解冻）、总资产
    97,322.948，重放幂等 `posted=[]`；跨日 `unfreeze_t1` + 状态重建通过；
    `ledger reset-state` 副本演练：状态目录 `live.pre-reset-20261219-210100`、
    op_log 留痕、money_untouched 现金 93,981.97351/持仓 200。
  - 本地全量 **1328 passed / 15 skipped**（Windows；Linux gate 待回填）；
    发布 v0.12.53（tag 待回填）；部署/两实例验证/首日观察证据见
    `docs/release-v0.12.53.md` §4（发布后回填）；L3 拆除待回滚观察窗口。
