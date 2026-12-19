# 引擎迁移：自研 L1 → rqalpha（2026-12-01 决定）

> **2026-12-19 当前口径**：rqalpha 迁移已完成；用户 2026-12-19 明确“用开源
> 引擎是降低开发难度，不追求占比或零自研；必要自研（业务/策略/风控门禁/适配/
> 审计）继续自研；目标=稳定运行+盈利”。边界收口与 L3 见
> `docs/engine-boundary-plan-20261219.md`；L2（v0.12.53）以 rqalpha
> `POST_SETTLEMENT` 会话快照作为现金/持仓/可卖量/T+1 的权威投影来源，同时保留
> SQLite 审计账本、成本元数据（含费成本/entry_day/peak）/风控门禁，不是黑盒账户。
>
> **决定**：不再把自研 `Backtester` 当作 L1 主引擎。日线回测、撮合、组合/现金/
> 费用/持仓账本逐步切到 rqalpha；自研只保留 **策略信号（规则/AI）、数据适配、
> 账本审计、风控闸门**。
>
> **目标**：2026-12-24 前完成默认切换（至少 5 个交易日影子零未解释差异），
> 之后保留 `legacy` 开关和 2 周回滚窗口。
>
> **非目标（本阶段）**：不把账本/审计/风控闸门换成 rqalpha 的黑盒账户；
> 不接实盘券商；不做 tick/HFT。

## 1. 为什么必须迁

- 立项要求是“用成熟开源量化项目搭建”，当前 L1 回测/撮合仍是自研，属于
  立项偏差；`docs/founding-mandate.md` 已记录。
- `docs/worker/report-defect-attribution.md` 的量化归因：L1 重造面积约
  **44.6%**，钱类缺陷中约 **83%** 可被框架消灭；继续修自研 L1 是在为同一类
  问题反复付费。
- 现在已经是**双引擎**：实盘执行走 rqalpha（M3），回测/优化/研究走自研
  `Backtester`。两套撮合、两套费用、两套 T+1/涨跌停口径，回测结论与实盘
  执行天然可能分叉。
- 用户观察到的“三天两头出 bug”，大部分落在 L1 撮合/账本/费用/边界，
  不是策略风格问题；这些正是框架应该接管的部分。

**结论**：自研策略层（规则、AI 选股/择时、数据适配）值得保留；自研 L1
撮合/组合/费用/回测不值得继续维护，必须替换。

## 2. 现状盘点

| 层 | 当前实现 | 迁移决定 |
|---|---|---|
| 盘中执行 | rqalpha（`rq tick`，M3） | 已迁移，继续用 |
| 日线回测 | 自研 `Backtester`（T 收盘→T+1 开盘） | **迁移到 rqalpha** |
| 撮合/费用/持仓/现金 | 自研 `Backtester` + `FeeModel` | **迁移到 rqalpha**（费用 overlay 保留） |
| 优化/走查/研究 | 自研 `walk_forward` / `strategy research` | **底层改调 rqalpha**，CLI 不变 |
| 规则评估 | 自研 `engine/rules.py` | 保留（策略层） |
| AI 选股/择时/摘要 | 自研 agent | 保留（风格层） |
| 数据适配 | `PaperDataSource` + `RawDayBarStore` | 保留并加固（框架数据接口） |
| 账本/审计/面板 | 自研 SQLite ledger | 本阶段保留（安全层，后续单独评估） |
| 风控闸门 | 自研 `RiskManager` | 保留为下单前闸门 |

**关键设计**：规则评估仍由自研在 T 日收盘后产生“待执行意图”；rqalpha 负责
T+1 开盘撮合、现金/持仓/费用/T+1 冻结。这样迁移的是 L1，不是策略。

## 3. 目标架构与数据流

```
日线/分钟数据（本地 raw + 母库）
        │
        ▼
规则/AI 评估（自研，T 日收盘后）
        │  pending intents: symbol, side, value/volume, rule_id
        ▼
rqalpha 策略 wrapper
  handle_bar(T)      → 只记录/确认信号，不下单
  open_auction(T+1)  → 风控闸门 → order_shares
        │
        ▼
rqalpha sys_simulation（T+1 开盘成交、费用 overlay、T+1 冻结）
        │  trades / evidence
        ▼
自研账本/审计（paper_account.db、op_log、面板）
```

T+1 已由 G1-2 验证：`open_auction` 下单在 BAR 事件按 `open_auction=True`
撮合，成交价取日线 `open`（000858：11-03 close 75.55 → 11-04 open 75.54）。

## 4. 替换步骤（P0–P6）

| 阶段 | 交付物 | 退出条件（Gate） | 目标日期 | 回滚 |
|---|---|---|---|---|
| **P0 开关与骨架** | `engine.backtest_engine=legacy\|rqalpha`（默认 legacy）；CLI 路由；parity 目录骨架；本文件 | 开关不影响现网；legacy 全量测试绿 | 12-02 ~ 12-03 | 改回 legacy |
| **P1 单标的 parity** | rqalpha wrapper（T+1 open）+ 费用 overlay；20 个单标的用例；差异报告 | 成交日/方向/股数全等；价格差 ≤0.01；费用 ≤0.01；0 未解释 | 12-04 ~ 12-08 | 同上 |
| **P2 组合 parity** | 多标的、卖→买顺序、现金约束、涨跌停/停牌、T+1 冻结、公司行为；6 个月生产信号 | 日 NAV 差 ≤0.01% 或 1 元；期末现金/持仓全等；差异逐条归因 | 12-09 ~ 12-12 | 同上 |
| **P3 优化/研究接线** | `walk_forward` / `strategy research` 底层走 rqalpha；缓存/并行；CLI 输出不变 | 研究输出可复现；单次 1 年回测在可接受时长（目标 <60s/标的组合，按实测调整） | 12-15 ~ 12-17 | 切回 legacy |
| **P4 生产影子** | 每日影子回测（rqalpha vs legacy），只读、不下单；差异日报 | 连续 **5 个交易日** 零未解释差异；差异有归因 | 12-18 ~ 12-24 | 停影子 |
| **P5 默认切换** | 默认 `rqalpha`；legacy 保留；监控/告警 | 切换后 2 周无 L1 事故；回滚演练通过 | 12-25（目标） | 一键回 legacy |
| **P6 清理** | 自研 `Backtester` 降级为只读/归档；文档/测试收口 | 新默认稳定；旧路径仅审计用途 | 12-28 ~ 12-31 | 保留 tag |

> 日期是目标，不是承诺；**parity 不达标就顺延，但必须留下数字和归因**，
> 不允许“先切了再说”。

## 4.1 进度（2026-12-01）

| 阶段 | 状态 | 证据 |
|---|---|---|
| P0 开关与骨架 | **done** | `engine.backtest_engine=legacy\|rqalpha`（v0.12.12 起默认 rqalpha，legacy 回滚）；CLI 路由；`paper_trading/engine/rq_backtest.py` |
| P1 单标的 parity | **done** | 7 标的 raw/raw 全部通过（成交日期/方向/股数一致，费用一致，NAV 差在滑点容差内）。详见 `rqalpha-backtest-parity.md` 5.3 |
| P2 组合 parity | **done（日线+日内）** | 3 个月 10 标的：15/15 笔、价格差 0、费用 95.07=95.07、期末权益 102504.93=102504.93、NAV 差 0.01；6 个月：41/41 笔、价格差 0、费用 280.45=280.45、期末权益 105817.55=105817.55、NAV 差 0.02。v0.12.14 修掉复权 bars 上重复派发分红/拆股（原 256/931 元差异）。**v0.12.24 补齐日内规则**：minute_ma / vwap_dev / intraday_pullback 与日线+日内混合场景 parity 全通过（见 5.8） |
| P3 优化/研究接线 | **done（日线+日内）** | `grid_search(engine="rqalpha")` top5 排序/参数与 legacy 完全一致；**v0.12.24 起 minute_ma / vwap_dev 日内网格 top5 也完全一致**（见 5.8） |
| P4 生产影子 | **done** | 最终 qfq/override 代码重跑 5 个历史数据日（11-27/11-30/12-01/12-02/12-03），门禁 **5/5**，`only_legacy=0`、`only_rqalpha=0`、NAV 差 0.02 |
| P5 默认切换 | **done** | `config.yaml` `engine.backtest_engine: rqalpha`；面板/CLI/研究/优化按开关路由；`legacy` 保留一键回滚 |
| P6 清理 | **done（保留回滚）** | 自研 `Backtester` 不再默认，保留作 legacy 回滚/审计；日线/日内路径均已覆盖，无“待后续”项 |

**P1 附带修复**：自研 `Backtester` 的 `day_orders/day_turnover` 原来只在
外层初始化一次，阈值实际是“整个回测累计上限”，第 6 笔后静默不交易；
P1 parity 发现并改为按日重置（`tests/test_backtest_daily_cap.py`）。

**已知数据口径差异**：`603998` 2026-11-11 qfq 10.10 vs raw 10.20（0.09），
属于复权源差异，P1/P2 用 `--source raw` 隔离；P2/P3 必须统一回测复权序列。

## 5. Parity 口径与用例

### 5.1 判定

- 成交：日期、方向、股数 **完全一致**；
- 价格：`|diff| ≤ 0.01`（或一个最小价位），差异必须解释为
  “开盘价 vs 集合竞价/滑点”；
- 费用：佣金/印花税/过户费逐笔差 `≤ 0.01`；
- 日 NAV：`|diff| ≤ max(1 元, 0.01%)`；
- 期末现金/持仓：`≤ 0.01` / 股数完全一致；
- **未解释差异 = 0** 才允许进入下一阶段。

### 5.2 必测用例

1. 普通趋势/震荡/跳空开盘；
2. 开盘一字涨停（买不到）、一字跌停（卖不掉）；
3. 停牌/无当日 K 线；
4. 分红/送转/除权（公司行为）；
5. ST/不同涨跌停幅度；
6. 低流动性/成交量限制；
7. T+1 冻结（当日买不可卖）；
8. 最后交易日信号无下一日（pending 必须丢弃）；
9. 多标的同日调仓（卖→买顺序、现金不足）；
10. 组合风控拒绝（单笔/单票/总仓位）；
11. `once` 规则语义（每日一次 vs 全段一次）；
12. 费用边界（最低佣金 5 元、印花税、过户费）。

用例数据必须冻结快照（`data_fingerprint`），不依赖当天网络。

## 6. 开关与回滚

```yaml
engine:
  backtest_engine: rqalpha   # legacy | rqalpha（v0.12.12 起默认 rqalpha）
```

- CLI 参数保持不变；内部按开关路由；
- `rqalpha` 路径异常时 fail-closed 到报错，不静默回退 legacy；
- 回滚：改回 `legacy` + 重启，不需要迁移账本/数据；
- 旧 `Backtester` 至少保留一个 release，P6 再归档。

## 7. 风险与对策

| 风险 | 对策 |
|---|---|
| rqalpha 日线 `next_bar` 被强制 `current_bar` | 已用 `open_auction` wrapper 解决（G1-2） |
| 集合竞价价/量与原自研“开盘价”不完全同义 | parity 明确按 open 价对；差异必须归因 |
| 公司行为/复权口径 | 复权 bars 已含分红/拆股：回测关闭 rqalpha 派发（v0.12.14，避免双重计算）；raw bars 保留派发；数据快照 + 分红/送转用例 |
| bundle/数据源版本漂移 | 固定 rqalpha 版本与 bundle；升级必须过 parity |
| 性能（优化/走查多次回测） | 数据缓存、并行、只跑必要窗口；目标按实测定 |
| 迁移期间双引擎分叉 | 影子日报 + 差异归因；未解释即停 |
| 账本/风控仍是自研 | 本阶段保留；L1 稳定后单独评估是否替换，不混在一起 |

## 8. 责任与节奏

- 子项目负责代码、测试、parity 报告、发布；母项目只 vendor，不反向改子项目；
- 每周至少一次 Gate 记录（通过/不通过 + 数字）；
- 从本文件生效起，**不再给自研 L1 增加新功能**；修 bug 仅限阻断性；
- G2 撮合细化继续排在 G1-3/G1-4 之后，避免在旧 L1 上重复投入。

## 9. 2026-12-19 收口：:8081 实盘切 rqalpha

- 2026-12-19 周度审计发现 :8081 虽配置 `backtest_engine=rqalpha`，但执行侧
  无 `engine.local.yaml`/rq tick cron，计划单仍走 legacy 自研撮合，属立项
  约束未落实；用户批准全部迁移工作后当日（周六）切换。
- 默认收口：`DEFAULTS`/`executor_from_config` 默认 rqalpha；手动 CLI 单入
  意图队列；`run_daily`/`main.py` 旧入口、默认/面板/研究回测均 fail-closed
  或显式 legacy 回滚；:8081 写入 `engine.local.yaml` 并新增隔离 rq tick cron。
- 账本保留为 **L2 镜像**：只有 rqalpha 成交 evidence 能写账（`post_session`），
  T+1/NAV SQLite 供面板/审计/期初对齐；副本 parity 已验证真实 :8081 账本
  卖 002215 100 股的成交/费用/现金/持仓逐项一致（见
  `docs/release-v0.12.50.md` §3）。
- 回滚：显式 `executor: legacy` + 注释 rq tick cron（禁止双活）；legacy 回测
  保留一个 release 后归档。
