# 文档地图

> 开工顺序：`development-plan-20261128.md`（当前队列 + §8 下一阶段路线）→
> `ROADMAP.md`（里程碑）→ `WORKER.md`（交付证据）→ 按需查契约/事故。
> 完成后回填队列与 WORKER，不在多处重复写结论。

## 1. 当前执行

| 文件 | 作用 |
|---|---|
| `development-plan-20261128.md` | **当前唯一执行队列**：G2-4 影子观察 → G3 归因/数据 → G4 运维安全 → G5 v0.13；**§8 是 2026-12-07 起的周路线/门禁** |
| `engine-boundary-plan-20261219.md` | **引擎边界执行计划（2026-12-19）**：开源降难度/必要自研/服务稳定与盈利；L1 默认收口、L2 账本快照投影已落地，L3 观察窗口后拆旧引擎 |
| `iteration-plan-20261124.md` | 历史队列（I1–I8 已完成，保留追溯） |
| `ROADMAP.md` | 里程碑与进度真相源（M1/M2/M3/M4 + G0–G5 进度记录） |
| `WORKER.md` | 任务箱与交付证据（T 编号、验收、测试数） |
| `TODO-p5-p7.md` | 母库长线与 P5/P6/P7 状态 |
| `TODO-longterm.md` | 长线 backlog（v0.12/v0.13/阻塞/未排期） |
| `TODO-mother-integration.md` | 母库接入细项（多数已结，保留历史） |
| `release-v0.11.0-checklist.md` | v0.11.0 发布检查单（历史模板） |

## 2. 契约与设计

| 文件 | 作用 |
|---|---|
| `CONTRACT.md` | 子项目三表契约（拥有/只读/永不碰）+ 接缝清单（vendor 门禁用） |
| `mother-interface.md` | 母库只读接口、降级、来源标注、**价值策略位置/格式**、接口探针 |
| `strategy-contract.md` | 子项目自己的策略注册表/参数/自定义/离线运行 + 四层边界与资金分配 |
| `default-strategy.md` | general 默认通用中线策略（MA20/60 + 趋势/质量/风险） |
| `ai-autonomy.md` | AI 自主权边界：框架管安全，AI 管风格；健康度默认 advisory |
| `security-review.md` | 安全复核清单与攻防演练（无口令写入/CSRF/跨实例/Key 泄露） |
| `ledger-backup.md` | 账本备份/恢复/版本化与回滚步骤（B1） |
| `ops-runbook.md` | 每日自动备份/巡检 cron、告警处理与回滚（M4） |
| `matching-refinement.md` | 撮合细化设计（成交量/涨跌停排队/竞价）；G2-1/2/3 已实现，G2-4 待影子观察后拍板 |
| `liquidation-safety.md` | **清仓安全审计**：买入侧限额/熔断不得拦卖出；G2-5 修复清单与回归 |
| `risk-control-design.md` | **执行风控设计**：买卖分侧、NAV/ADV 预算、熔断分类、资金规模与市场状态判断 |
| `data-caliber.md` | G3-3 数据口径决策：双源保留 + qfq 门禁 + parity 隔离 |
| `research-process.md` | 参数研究流程（样本内→样本外→前向；不自动上生产） |
| `rqalpha-backtest-parity.md` | G1 回测 parity 证据与容差（日线 + 日内，**已完成**） |
| `engine-migration-rqalpha.md` | **引擎迁移决定与 P0–P6 路线**：自研 L1 → rqalpha（2026-12-06 收口） |
| `release-v0.12.0.md` | v0.12.0 发布说明 |
| `release-v0.12.0-checklist.md` | v0.12.0 发布检查单 |
| `release-v0.12.1.md` | v0.12.1 补丁说明（issue #8 engine disabled 假红） |
| `release-v0.12.2.md` | v0.12.2 补丁说明（issue #9 第二实例分时采集） |
| `release-v0.12.3.md` | v0.12.3 补丁说明（issue #11 摘要一致性 + AI 返工） |
| `release-v0.12.4.md` | v0.12.4 功能说明（引擎迁移 P0–P4） |
| `release-v0.12.5.md` | v0.12.5 补丁说明（第二实例 ops 行情闸有效宇宙） |
| `release-v0.12.6.md` | v0.12.6 补丁说明（legacy/auto 按实际 bar_source 巡检） |
| `release-v0.12.7.md` | v0.12.7 补丁说明（母库 OHLC 同口径 + 回测/研究/面板同源） |
| `release-v0.12.8.md` | v0.12.8 补丁说明（母库日线单一复权列） |
| `release-v0.12.9.md` | v0.12.9 补丁说明（rq 指纹假漂移 + 失败心跳） |
| `release-v0.12.10.md` | v0.12.10 补丁说明（basis 简写 + 已入队摘要） |
| `release-v0.12.11.md` | v0.12.11 补丁说明（巡检 required 日期跨午夜假红） |
| `release-v0.12.12.md` | v0.12.12 发布说明（引擎迁移 P5：默认 rqalpha） |
| `release-v0.12.13.md` | v0.12.13 补丁说明（optimize CLI 参数修复） |
| `release-v0.12.14.md` | v0.12.14 正确性补丁（复权回测关闭分红重复派发） |
| `release-v0.12.15.md` | v0.12.15 可观测性补丁（分钟心跳源缺口/休市 error 假红） |
| `release-v0.12.16.md` | v0.12.16 修复（模型设置换厂商死循环） |
| `release-v0.12.17.md` | v0.12.17 G2 撮合细化 v1（成交量参与率/一字板，默认关闭） |
| `release-v0.12.18.md` | v0.12.18 修复（AI 计划 symbol 归一 + 周末 m3 假红） |
| `release-v0.12.19.md` | v0.12.19 下单修复（限价单不得越过限价） |
| `release-v0.12.20.md` | v0.12.20 验收修复（verify-instance 非交易日假 FAIL） |
| `release-v0.12.21.md` | v0.12.21 G2-3 撮合影子统计（只记录不拒单） |
| `release-v0.12.22.md` | v0.12.22 影子参考量只取执行日前完整日线 |
| `release-v0.12.23.md` | v0.12.23 AI 退避 / picks 预算可配置（issue #13/#14） |
| `release-v0.12.24.md` | v0.12.24 引擎迁移补齐日内规则（rqalpha 1m，P0–P6 收口） |
| `release-v0.12.25.md` | v0.12.25 m3 非交易日不再假红 NAV |
| `release-v0.12.26.md` | v0.12.26 卖出清仓不受买入单笔金额上限 |
| `release-v0.12.27.md` | v0.12.27 清仓安全重构（卖出不被买入侧限额/熔断拦） |
| `release-v0.12.28.md` | v0.12.28 verify-instance 交易日开盘前不假红 |
| `release-v0.12.29.md` | v0.12.29 G2-6 NAV% 预算 + G2-7 卖出切片 |
| `release-v0.12.30.md` | v0.12.30 G2-3a 影子观察日报（只读） |
| `release-v0.12.31.md` | v0.12.31 G3-1a 策略归因 + G3-3 数据口径定稿 |
| `release-v0.12.32.md` | v0.12.32 engine.enabled=false 时 m3 心跳不再假红 |
| `release-v0.12.33.md` | v0.12.33 G4-5 启动加固 + G3-1b 成交策略归属 |
| `release-v0.12.34.md` | v0.12.34 AI 计划摘要与 actions 一致性 |
| `release-v0.12.35.md` | v0.12.35 G3-2 多基准 + 风格暴露 |
| `release-v0.12.36.md` | v0.12.36 G4-3 写口令轮换工具 |
| `release-v0.12.37.md` | v0.12.37 撤销条件单保留原始 detail |
| `release-v0.12.38.md` | v0.12.38 买入条件挂单按单笔上限预裁 |
| `release-v0.12.39.md` | v0.12.39 日内研究窗口按分钟覆盖日收窄 |
| `release-v0.12.40.md` | v0.12.40 rq worker 超时可配 |
| `release-v0.12.41.md` | v0.12.41 双实例分工 + 价值手册 + 价值研究卡 |
| `release-v0.12.42.md` | v0.12.42 契约探针口径修正（补 v0.12.41 门禁） |
| `release-v0.12.43.md` | v0.12.43 交易策略优化阶段 + 仓库卫生 |
| `release-v0.12.44.md` | v0.12.44 :8081 完全遵循母项目 + 研究启动 |
| `release-v0.12.45.md` | v0.12.45 反机械执行 + 数据质量闸 |
| `release-v0.12.46.md` | v0.12.46 母侧审计复核修复 + 数据/执行闸收口 |
| `release-v0.12.47.md` | v0.12.47 无空格 PE/PB 区间残余收口 |
| `release-v0.12.48.md` | v0.12.48 交易上限假拒绝/隐藏上限修复 + 同批研究修复 |
| `release-v0.12.49.md` | v0.12.49 空仓实例 verify-instance 分钟线假红修复 |
| `release-v0.12.50.md` | v0.12.50 L1 执行底座收口 + :8081 rqalpha 实盘迁移 |
| `release-v0.12.51.md` | v0.12.51 :8081 卖出纪律/事实校验（Issue #21）+ verify-instance 底座修复 |
| `release-v0.12.52.md` | v0.12.52 verify-instance 无 venv 第二实例底座判断修复（轻量 config 导入） |
| `release-v0.12.53.md` | v0.12.53 L1 默认收口 + L2 rqalpha 账户快照投影（账本权威来源） |
| `strategy-cadence-weekly.md` | 周频调仓（可选频率策略）设计、执行闸、配置与回滚 |
| `shadow-value-20261213.md` | 影子价值组合：母 BUY+buy_zone 在 2026-07~12 的模拟结果 |
| `shadow-cost-20261213.md` | 影子组合成本/容量敏感性：双边滑点、0.10 元压力、持仓数量 |
| `general-strategy-oos-20261213.md` | :8080 通用规则基线 250 日样本外：MA 弱、RSI reject |
| `factor-ic-20261213.md` | 母筛选因子横截面 IC 研究（质量正、成长/score 负，样本有限） |
| `decision-principles.md` | 决策原则：反抠字眼、分析/执行分层、数据 fail-closed |
| `strategy-component-review-20261213.md` | 子项目策略部件审视（数据/选股/仓位/执行/风控/评价） |
| `research-program.md` | 价值/通用策略研究计划：文献、数据、因子、样本外、门禁 |
| `literature-review-value-20261213.md` | 价值投资文献初步调研（摘要级，未全文复现） |
| `value-validation-gates.md` | 价值策略快速验证门禁：不等 120 天的早期刹车 |
| `signal-research-20261213.md` | 母价值信号 cohort 研究：方向/样本/阶段偏差 |
| `repo-hygiene.md` | 提交卫生：禁止入库清单、检查命令、远端分支/发布流程 |
| `trading-strategy-doctrine.md` | 交易策略优化纲领：母子边界、三个时钟、验证与评审门禁 |
| `value-strategy-8081.md` | :8081 母项目价值策略定位、权威输入、执行手册 |
| `mother-signal-audit-20261212.md` | 母价值信号覆盖/买入区间审计（只读） |
| `weekend-review-20261212.md` | 2026-12-12 周末运行检查与下周方向 |
| `research-intraday-20261208.md` | G3-5 真实分钟样本外研究（minute_ma/vwap_dev 均 reject） |
| `shadow-observation-20261208.md` | 影子参与率 30 天观察（G2-4 决策材料，只读） |
| `incident-2026-12-03-rq-fingerprint.md` | 12-02/12-03 rq tick 指纹漂移停摆复盘 |
| `panel-information-architecture.md` | 面板信息架构与取舍（重要/可删/后置） |
| `ui-iteration-20261119.md` | 面板 P0/P1/P2 的实现契约与变更记录 |
| `architecture-map.md` | 模块依赖快照（2026-10-29 基线 + 11-24 复核计数） |

## 3. 事故与复盘

| 文件 | 内容 |
|---|---|
| `incident-2026-10-27.md` | 价格尺度事故（母库后复权混入执行价） |
| `incident-2026-11-18.md` | `rq:fill` 幂等键缺业务日 + tick 写回只 mark |
| `incident-2026-11-23.md` | 计划 #28 卖单被单轮上限丢弃 + 条件冲突；修复与引擎沙箱复验 |
| `worker/report-qoder-provenance-20261124.md` | Qoder 贡献溯源审计（作者身份 ≠ 推送者；无外部写权限证据） |

## 4. 历史/归档（不改写，仅追溯）

`m1-data-adapter.md`、`m1-signoff.md`、`m3-checklist.md`、`m3-observation-report.md`、
`migration-m3.md`、`migration-nec.md`、`refactor-plan-open-source.md`、`spike-m0-pi.md`、
`TODO-code-review-20261027.md`、`automation-audit.md`、`worker/` 下的任务报告。

## 5. 维护规则

1. **单一事实源**：里程碑只写 ROADMAP，交付只写 WORKER，当前队列只写 development-plan。
2. **不重复**：契约细节只写 mother-interface / strategy-contract / CONTRACT；其他文档引用。
3. **日期与版本**：状态变化时更新头部（当前版本、测试数、生产状态），历史记录追加不改。
4. **收尾**：完成一项后回填 WORKER 复选框 + 在 ROADMAP 进度记录加一行。
