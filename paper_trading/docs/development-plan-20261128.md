# 开发总计划（2026-11-28 起，2026-12-19 更新，v0.13 路线）

> 单一执行队列：本文件是 v0.12.0 之后**唯一**的当前开发计划。
> 历史队列 `docs/iteration-plan-20261124.md` 保留 I1–I8 记录，不再新增任务；
> 里程碑看 `docs/ROADMAP.md`，交付证据看 `docs/WORKER.md`，长线 backlog 看
> `docs/TODO-longterm.md`；引擎边界 L1/L2/L3 执行细项见
> `docs/engine-boundary-plan-20261219.md`。每完成一个任务，必须回填本文件 +
> WORKER/ROADMAP。
>
> **当前阶段（2026-12-19）**：G0/G1 已完成，引擎迁移（含日内规则）正式收口；
> G2-1/2/3 已完成，进入 **G2-4 影子观察**；**L1 默认口子 + L2 账本快照投影已落地
> （v0.12.53）**，L3 拆旧引擎在回滚观察窗口后执行；下一阶段主线是
> **G3 归因/数据可信度**，并行 G4 运维安全，最后 G5 v0.13.0。详细周节奏见 §8。
>
> **2026-12-19 用户原则**：开源引擎降低开发难度，不追求占比/零自研；该自研的
> 业务/策略/风控门禁/适配/审计继续自研；目标=稳定运行+盈利。

## 0. 当前基线（2026-12-19）

| 项 | 值 |
|---|---|
| 版本 | **v0.12.53**（2026-12-19；L1 optimize 默认 rqalpha + L2 账本 rqalpha 会话快照投影；承接 v0.12.52） |
| 测试 | **1328 passed / 15 skipped（Windows；Linux 生产 gate 待回填）** |
| 独立版 | `:8080` active，v0.12.53（:8080 自主 / :8081 母方向+数据质量闸，均 rqalpha 执行） |
| 母项目 | `:8081` 按 tag vendor v0.12.53（:8081 executor=rqalpha + 本实例 rq tick cron；cron pool-limit 20） |
| 发布门禁 | `deploy/release-gate.sh` 可 GO/NO-GO |
| 当前缺口 | L2 首日观察（2026-12-21）；G2-4 需 1–2 周影子数据后拍板；G3 归因/风格暴露未做；L3 拆旧引擎待回滚观察窗口后 |

## 1. 完成定义（Definition of Done）

一个任务只有同时满足以下全部条件才算 `done`，否则只能是 `in_progress`：

1. **代码**：实现完整，不是“先接一半”；默认行为变化必须显式标注；
2. **测试**：单测 + 必要的集成/生产只读验证；失败路径（fail-closed）有覆盖；
3. **文档**：更新本计划、WORKER、ROADMAP；命令/口径可复现；
4. **生产证据**：只读检查或副本演练结果；涉及交易的必须有观察窗口；
5. **回滚**：写明关闭开关/回退版本/数据不动；
6. **审计**：关键拒因/决策进 `op_log`、`ai:decide` 或报告，不静默。

**禁止**：代码在但没接线、配置有但没读取、面板有但接口不可用、
“测试绿了就算完成”、用默认值掩盖缺失。

## 2. 阶段与顺序

```text
G0 观察期（11-30 / 12-01，已完成）
  └─ G1 rqalpha 回测 parity（已完成，P0–P6；含日内规则）
       └─ G2 撮合细化（G2-1/2/3 已完成；G2-4 影子观察中）
            └─ G3 组合归因 / 数据一致性 / 风格暴露
                 └─ G4 运维与安全收尾
                      └─ G5 v0.13.0 发布 + vendor
```

原则：**一次只动一个变量**；引擎已收口，不再给自研 L1 加新功能；
G2-4 未观察/未拍板不改默认成交行为；G3 未拍板不动数据口径。

## 3. 任务表

### G0 — 发布后观察（已完成）

| ID | 状态 | 任务 | 交付/验收 |
|---|---|---|---|
| G0-1 | done | 11-30 收盘观察两套实例 | 旧计划执行、16:30 新计划生成；`ops check` 0 红、`daily-check` 0 红、NAV 每日 1 行 |
| G0-2 | done | 12-01 收盘观察 | 新默认计划执行；成交/NAV/拒因/健康度/额度可回放；两套实例分别记录 |
| G0-3 | done | 观察结论入档 | WORKER 记录 + 是否触发回滚/修复决定；未触发回滚，后续 v0.12.12–v0.12.25 持续发布 |

**注意**：观察期不改交易代码；只做只读检查和文档。

### G1 — rqalpha 回测 parity（P0，已完成）

| ID | 状态 | 任务 | 交付/验收 |
|---|---|---|---|
| G1-1 | done | 回测数据适配可行性 | `PaperDataSource + RawDayBarStore` 多日回放成功；000858 11-03..11-27 产生成交/费用；不接生产 |
| G1-2 | done | 新旧回测对照（T+1 语义） | 已解决：rqalpha 6.4.2 日线 `next_bar` 被强制 `current_bar`；策略层 `handle_bar` 只记信号 → 下一交易日 `open_auction` 下单，实测 000858 11-03 close 75.55 → 11-04 open 75.54。见 `docs/rqalpha-backtest-parity.md` 5.2 |
| G1-3 | done | 拍板：替换 / 保留 | **2026-12-01 用户决定：替换自研 L1 撮合/回测 → rqalpha**；路线见 `docs/engine-migration-rqalpha.md`（P0–P6） |
| G1-4 | done | 替换：接线与门禁 | **P0–P6 done**：默认 `rqalpha`（v0.12.12 起）；3m/6m parity 完全一致；P4 影子 5/5；面板/CLI/研究/优化路由；legacy 保留回滚。**v0.12.24 补齐日内规则/日内网格**（minute_ma/vwap_dev/pullback parity 全绿），引擎迁移无待办项。详见 `docs/engine-migration-rqalpha.md` |
| G1-5 | n/a | 若不替换：补偏差记录 | 已选择替换，本条不适用；`docs/founding-mandate.md` 的 L1 偏差随迁移关闭 |

**验收硬条件**：G1-3 已书面决定“替换”；G1-4 的 P1/P2 parity 未过不得切默认；
不得用“当前测试绿”代替 parity。**从 2026-12-01 起不再给自研 L1 增加新功能**，
修 bug 仅限阻断性；唯一执行路线是 `docs/engine-migration-rqalpha.md`。

### L1/L2 — 引擎边界收口（2026-12-19，v0.12.53；详见 engine-boundary-plan）

| ID | 状态 | 任务 | 交付/验收 |
|---|---|---|---|
| L1 | done | 默认口子收口 | `optimize.py` 默认 rqalpha + 未知 engine `ValueError`；`scripts/legacy_boundary_audit.py --strict`；`tests/test_legacy_boundary.py` |
| L2-A/B/C | done | rqalpha 账户快照投影账本 | `mod_entry` POST_SETTLEMENT 采快照进 evidence；`post_session` 写入前对账 + `apply_rqalpha_snapshot` 投影现金/数量/可卖/T+1；成本元数据保留；非法/不一致 fail-closed |
| L2-D/E | done | T+1 跨日 + 收盘 NAV | `ledger_init_state(today=)` 剔除到期冻结；`rq tick` 开盘释放到期 T+1；`record_close_nav` 读投影后账本，单测总资产==快照 `total_value` |
| L2-F | in_progress | 测试/parity/观察 | 单元 11 项 + 副本买卖 parity + 跨日/状态丢失/reset-state 演练已过；2026-12-21 首日生产核对后再勾 |
| L3 | pending | 拆除旧自研引擎 | 观察窗口后删除 `Backtester`/optimize legacy/旧 `run_daily`/`main.py`/`submit_order`，保留共享纯工具与 L2 门禁/元数据 |

### G2 — 撮合细化（P0/P1，依赖 G1 决策）

| ID | 状态 | 任务 | 交付/验收 |
|---|---|---|---|
| G2-1 | done | 纯函数撮合模块 | `engine/matching.py`：参与率/一字板/涨跌停；`tests/test_matching_refinement.py` 12 项覆盖清单 |
| G2-2 | done | legacy 路径接线 | `PaperBroker` 买入量/一字板闸、`Backtester` 日线买入量闸；**默认 `max_volume_participation=0`**；卖出豁免；v0.12.17 |
| G2-3 | done | 影子统计 | v0.12.21/22：`max_volume_participation_shadow=0.05`；legacy broker/回测 + rqalpha 意图入队前落 `op_log[matching:shadow]`，不拒单；参考量取执行日前完整日线；观察 1–2 周 |
| G2-3a | done | 影子观察日报 | v0.12.30：`matching shadow --days N` 只读汇总 `matching:shadow`（标的/来源/拒因/占比/按日），不碰交易代码、不自动改 rate |
| G2-4 | pending | 显式启用/回滚 | **入口**：影子数据 ≥5 个交易日（建议 1–2 周）+ 书面结论；用户显式配置才启用；回滚=0；不改账本。**2026-12-08 汇总**见 `docs/shadow-observation-20261208.md`：30 天 21 笔买入、单笔最大 17,896 元、影子本应拒 0 笔；建议保持 0，等大单样本再拍板 |
| G2-5 | done | **清仓安全专项** | v0.12.27：单轮/单日笔数、成交额、条件单预算、冷却、熔断均分买卖侧；亏损熔断 sell-only；`require_basis` 只校验买入；见 `docs/liquidation-safety.md`；6 项回归 |
| G2-6 | done | **风控预算规模化** | v0.12.29：单笔买入 `min(ceiling, max(floor, NAV×pct))`；现网 pct=10%/floor=5k/ceiling=500k；AI prompt 显示实际生效上限；`pct=0` 回旧口径 |
| G2-7 | done | **卖出执行/切片** | v0.12.29：`sell_slicing` 按 ADV 参与率拆子单，`rq_intents.detail.not_before` 跨 tick；Agent/规则/条件单 rqalpha 卖出接入；`sell_participation=0` 关闭 |

**前置**：G1 已完成，日线/日内回测与实盘执行都用 rqalpha；G2 只在执行侧做撮合细化，
不再维护第二套撮合。G2-4 未拍板前，生产 `max_volume_participation` 保持 `0.0`。

### G3 — 组合归因、数据口径、风格暴露（P1，下一阶段主线）

| ID | 状态 | 任务 | 交付/验收 |
|---|---|---|---|
| G3-1a | done | 策略归因（当前归属近似） | v0.12.31：`strategy_attribution` 进日/周报；标的→策略取 `strategy_alloc_pos` 最近买入归属；成交/费用/净现金/持仓浮盈分策略；`unassigned` 显式 |
| G3-1b | done | 策略归因（历史精确） | v0.12.33：`orders/fills.strategy` 旧库迁移；Agent/规则/条件单/ rqalpha 意图全链路写入；报告优先用 fill.strategy，空值回退当前映射；历史空白不追溯 |
| G3-2 | done | 基准/行业/风格扩展 | v0.12.35：`benchmarks` 三基准（300/500/红利）；`style_exposure` 规模+估值分桶（`stock_snapshot.market_cap/pe`）；行业沿用 `sector_attribution`；缺失显式 `unavailable`/未知，不填 0；动量待母库稳定字段 |
| G3-3 | done | qfq 一致性策略 | v0.12.31 定稿 `docs/data-caliber.md`：**保留双源 + 门禁 + parity 隔离**；`data qfq-check` 进发布/研究前置；不强制单一源 |
| G3-4 | pending | 母库历史 NAV 缺口（C5） | 跟母侧 issue #7；子项目只记录、不插值、不编造；若提供 `daily_close` 接口只做只读适配 |
| G3-5 | done | 分钟历史 ≥20 天后的真实 walkforward | **2026-12-08 已完成**：生产分钟库 25 天（11-03~12-07）；`minute_ma` 3 票 **reject**、8 票 **overfit_risk**（IS +4.19% → OOS +0.22%，仅 1/5 正超额）；`vwap_dev` 3 票 **reject**（IS +2.9% → OOS -2.9%）；均不写生产；见 `docs/research-intraday-20261208.md`；继续积累后重跑 |
| G3-6 | done | AI 计划摘要一致性 | v0.12.34：摘要声称买/卖的 6 位代码必须在 actions 中有同方向动作；不一致降级确定性摘要并写 `summary_meta`；不改交易 |

### G4 — 运维与安全收尾（P1/P2）

| ID | 状态 | 任务 | 交付/验收 |
|---|---|---|---|
| G4-1 | done | 两套实例每日巡检 | v0.12.40 前已完成：`logs/ops.log` 显示 :8080/:8081 **11-28~12-07 连续 10 天 red=0**（其中 6 个交易日 ≥5）；仅 qfq 告警为已知数据口径项；21:10 备份 + 21:20 ops cron 均在跑 |
| G4-2 | done | 恢复演练制度化 | v0.12.31 前跑 :8080 `ledger drill`：7 表行数全匹配（account/positions/orders/fills/nav/op_log/risk_state）；生产恢复仍需停服务+人工核对钱类 |
| G4-3 | done | 安全治理 | v0.12.36：`security rotate-token` 轮换写口令（旧口令立即失效）；`security review` 演练记录；外部身份复核（两实例均 `nec`、secrets 0600）；:8080 0 fail/1 warn，:8081 0 fail/2 warn（已知）。剩余告警外发另见 G4-4 |
| G4-4 | pending | 告警外发（可选） | 目前 cron 日志 + 退出码 + `ops_status.json`；用户明确要 webhook/邮件再单独接，不提前扩 |
| G4-5 | done | issue #3 加固 | v0.12.33：CWD 错位拒绝建空库；配置不存在 WARN / 存在但解析失败拒启动；`config_source` 暴露；`test_schedule` 子进程显式绝对 DB；墙钟测试已按 T53 固定 |

### G5 — v0.13.0 发布（P0，最后）

| ID | 状态 | 任务 | 交付/验收 |
|---|---|---|---|
| G5-1 | pending | 版本/发布说明/检查单 | `docs/release-v0.13.0*.md` |
| G5-2 | pending | `deploy/release-gate.sh` GO | 全量测试 + ops + daily-check + qfq + raw + 面板 |
| G5-3 | pending | tag + Release + vendor | 子项目发 tag；母项目 `subtree pull`；:8080/:8081 重启验证 |
| G5-4 | pending | 发布后观察 | 至少 1 个完整交易日；异常按回滚流程 |

## 4. 阶段门禁（不满足不进入下一阶段）

1. **G0 门禁**：11-30/12-01 两套实例 daily-check 0 红；NAV 每日 1 行；
   计划执行无丢单/反向单。
2. **G1 门禁**：parity 报告有数字、有容差、有书面拍板；没有“以后再说”。
   **已完成**：日线 3m/6m + 日内 minute_ma/vwap/pullback/混合全绿。
3. **G2 门禁**：G2-1/2/3 清单全绿；默认关闭；影子 ≥5 个交易日 + 书面拍板
   后才允许启用 G2-4。
4. **G3 门禁**：归因/数据口径可解释；缺失不填 0；双源不一致有警告。
5. **G4 门禁**：两套账本恢复演练通过；巡检无误报/漏报。
6. **G5 门禁**：release-gate GO；发布后 1 个交易日 0 红或已归因。

## 5. 防止“工作没干全”的机制

- 每个任务必须有 **ID + 交付物 + 验收命令 + 证据路径**；
- 状态只允许 `pending / in_progress / blocked / done`，`partially done` 禁止；
- 完成一个任务当天回填本文件 + WORKER + ROADMAP；
- 每周做一次“计划 vs 代码”审计：
  - `rg` 检查配置字段是否接线；
  - 检查面板接口是否 200；
  - 检查默认关闭的开关是否真的默认关闭；
- 发布前必须 `deploy/release-gate.sh` GO，不接受“只跑了单测”；
- **任何新增/修改“买入侧”限额、仓位、预算、熔断，必须同时加一条
  “卖出不被拦”的回归测试**（清仓/止损优先，见 `docs/liquidation-safety.md`）；
- 发现立项约束偏差（如回测自研）必须显式记录，不静默沿用。

## 6. 明确不做 / 边界

- 不接券商实盘、不做 tick/HFT、不做期权、不做空；
- 不自动改母库、不反向 push 母项目、不代母项目发 Release；
- 不自动把研究结果写入生产配置；
- 不因为“回测好看”就跳过前向观察；
- 不在交易日盘中改撮合/策略代码。

## 7. 当前下一步（按顺序）

1. **G0 / G1 已完成**：rqalpha 接管实盘执行 + 日线/日内回测/优化/研究；
   legacy 仅保留一键回滚；
2. **G2-1 / G2-2 / G2-3 已完成**：撮合 v1 默认关闭；影子 0.05 只记录不拒单；
3. **现在开始 G2-3a / G2-4 观察**：先看 1–2 周影子数据，同时保证周一计划执行
   和每日巡检稳定；观察期内不启用 `max_volume_participation`；
4. **并行启动 G3**：先做 G3-3（qfq 口径拍板）和 G3-1（单策略归因），
   再做 G3-2（基准/行业/风格）；G3-5 等分钟历史 ≥20 天；
5. **G4/G5**：G4-5（issue #3）与 G4-2（恢复演练）在发布前收口；
   G3-5 已用 25 天真实分钟数据补跑（reject），v0.13.0 最后发。

## 8. 下一阶段路线（2026-12-07 起）

> 日期是目标不是承诺；每个阶段的出口门禁不过，不进入下一阶段。
> **优先级：生产稳定 > 数据可信 > 归因能力 > 运维/安全 > 可选告警。**

### 8.1 路线总表

| 阶段 | 时间（目标） | 主线任务 | 出口门禁 |
|---|---|---|---|
| **A 观察周** | 12-07 ~ 12-11 | G2-3a 影子日报；周一 plan #37 执行核对；G4-1 每日常规巡检 | 至少 5 个交易日影子样本；执行/巡检无未归因红；不盘中改交易代码 |
| **A2 执行风控** | 12-07 ~ 12-19 | G2-5 清仓安全（**v0.12.27**）→ G2-6 风控预算规模化（**v0.12.29**）→ G2-7 卖出切片（**v0.12.29**） | 大额卖出/熔断卖出/预算耗尽卖出回归全绿；10 万/100 万/1,000 万参数可解释 |
| **A3 引擎边界** | 12-19 周末 | L1 optimize 默认 rqalpha + 边界审计；L2 账本 rqalpha 账户快照投影 + T+1/NAV/副本 parity（**v0.12.53**）；L3 观察窗口后拆旧引擎 | 全量测试 + release-gate GO + 两实例 verify PASS；周一开盘快照投影核对无差异/全归因 |
| **B G3 归因/数据** | 12-15 ~ 12-26 | G3-3 qfq 口径拍板 → G3-1 单策略归因 → G3-2 基准/行业（风格视数据）→ G3-4 母库 NAV 跟踪 | 归因可对账（分策略盈亏和=组合）；qfq 策略有书面结论；缺失数据显式 unavailable |
| **C G4 运维/安全** | 12-22 ~ 12-31 | G4-5 issue #3 加固 → G4-2 恢复演练 → G4-3 安全复核；G4-4 仅用户要求才做 | issue #3 关闭；drill 证据齐全；巡检连续 5 日无误报 |
| **D G2-4 决策** | 12-29 ~ 12-31 | 汇总影子数据 + 书面结论：启用 5% / 调比例 / 保持 0 | 用户显式拍板；若启用，release + 观察 + 回滚=0；未拍板则默认保持 0 |
| **E G5 v0.13.0** | 12-25 ~ 12-31 | G5-1 发布说明/检查单 → G5-2 release-gate GO → G5-3 tag/vendor → G5-4 发布后观察 | GO + 至少 1 个完整交易日 0 红或已归因；若 A2/G3/G4 未收口则顺延 |

### 8.2 本周（A 观察周）具体动作

1. **周一 09:40**：核对 `:8080` plan #37（卖 002192/300390/002709）与限价成交；
   记录成交/拒因/影子日志；异常只归因，盘中不改代码；
2. **每天盘后**：`ops check` + `m3 verify` + release-gate 的只读项；周末假红按
   v0.12.25 口径 skip，不重复修；
3. **G2-3a**：加一个只读影子汇总（CLI/ops 均可），至少输出：
   `天数 / 本应拒笔数 / 按标的 / 按 source / 按拒因 / 占买入尝试比例`；
4. **不启用 G2-4**：`max_volume_participation` 保持 `0.0`，只观察。

### 8.3 关键依赖与风险

- **G2-4 依赖观察数据**：样本不足或集中在低流动性票时，宁可延长观察，不为了
  赶 v0.13 强行启用；
- **G3-2 依赖母库字段**：行业已有基础；风格因子（市值/价值/动量）缺稳定字段时
  只做 `unavailable`，不临时拼口径；
- **G3-5 分钟历史**：生产分钟库已 25 天（≥20），真实 walkforward 已跑完
  （minute_ma/vwap_dev 均 reject，见 `docs/research-intraday-20261208.md`）；
  后续按月积累样本重跑，不因一次 reject 下调门槛或硬凑结论；
- **母项目 :8081**：issue #7/#9 属母侧部署/vendor；子项目只提供代码接口和只读
  验证，不反向改母项目；
- **执行风控优先级**：G2-5（卖出不被拦）> G2-6（NAV/ADV 预算）>
  G3-2/G4-4；G2-7（切片）若与 v0.13 冲突可后置，但 G2-5 必须在下一版上线；
- **发布纪律**：12-25 前若 G3/G4 未收口，v0.13.0 顺延；不用“版本号到了”替代门禁。

### 8.4 建议的每周节奏

- 周一：执行核对 + 上周复盘（影子/归因/巡检）；
- 周二至周四：只做当前阶段主线任务，一次只动一个变量；
- 周五：跑 release-gate + 更新 WORKER/ROADMAP；确认下周入口条件；
- 每个任务完成当天回填本文件状态，不积压到周末。

> 本文件是执行真相源；如果代码/事实与本文件冲突，先停下来改计划，
> 不允许“代码先跑、文档后补”。
