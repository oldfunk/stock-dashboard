# :8081 母项目价值策略（2026-12-13 修正：完全遵循母项目）

> 两个实例不是“主/实验”关系，而是两种任务：
> - **:8080 独立交易能力**：通用/万能型，AI 自主选股与节奏，不依赖母项目；
> - **:8081 母项目价值策略**：完全遵循 Stock Dashboard 的筛选、估值与 AI 分析，
>   子项目只做执行、风控和持续追踪。
> 代码同一份，差异只在方案（mother vs general）与本机配置。

## 1. 权威输入（母项目）

**执行口径**（代码闸门直接消费）：

- `screening_result.ai_trade_strategy`：`signal`（BUY/HOLD/AVOID）、
  `buy_zone`、`stop_loss`、`target_price`、`take_profit`、`confidence`；
- `screening_result`：score、PE/PB/ROE、股息率、reason、strategy_tags、
  score_detail；
- `ai_watchlist` / `thesis`：论点、卖出条件、催化；
- `financial_summary`、`dividend`、`outcomes`、`market_regime`。

**研究/展示口径**（不直接作为执行否决）：

- `ai_analysis`：`verdict`、`intrinsic_value`、`margin_of_safety`、
  `price_tiers`、护城河/管理层/信息充分度/一票否决/反向思考；
- `value-cards` / `value-scorecard` / `value-cohort` / `value-gate` 只读解析。

执行上下文目前注入 `ai_trade_strategy` 的结构化字段；`ai_analysis` 的
verdict/MOS/护城河等由研究卡展示。用户已明确禁止子项目额外加 MOS/护城河/
质量/持有期/周频投资否决，所以**不把自由文本 verdict 二次解释成执行否决**。
"遵循母项目"的范围是母项目结构化交易方向，不是复制母项目全部分析文本。

缺失/过期一律 `unavailable`，不填 0、不猜；母分析缺失时不买。

## 2. 执行原则：不额外加子项目投资否决

- **买入**：母 `signal=BUY` 且现价在母 `buy_zone` 内 → 执行；
  母 HOLD/AVOID/分析过期/`ai_failed` → 不买；
- **卖出**：母 AVOID → 全清；母 stop_loss/take_profit/target/论点破坏 → 执行；
- **不额外设**：子项目的 MOS/护城河/质量/最短持有期/固定周频等
  投资否决条件；这些只作为研究卡展示/审计，不改变母方向；
- **只保留执行风控**：100 股整数倍、T+1、现金、单笔/仓位、涨跌停/停牌；
  这些是账户安全，不是投资观点；
- **数据完整性闸（2026-12-13 审计后修正）**：BUY 但买入区间缺失、
  `N/A`/`unknown`/`暂无`/`无买入区间`/`不适用`/`暂不建议`/`观望` 等占位或
  否定文本、PE/PB 倍数文本 → 不交易；明确“亿/市值”口径是已声明例外
  （无法对价，只校验 signal）；价格+市值混合文本按价格部分校验；区间与
  现价偏离 >50% → 不交易并标“数据口径/单位异常”；缺失/过期/`ai_failed`
  → 不交易。这些不是投资否决，而是不拿坏数据下单；
- **买入条件单同闸**：条件单与直接买入共用 `buy_violation`；挂单时校验、
  触发时再校验；母信号转 HOLD/AVOID/分析失效时撤销已挂买入条件；
- **持续追踪**：每天读母项目最新 `ai_trade_strategy`/财务/论点；母信号、
  区间、止损/目标变化时更新计划；没有新信息不重复交易。

## 3. 与 :8080 的差异

| 项 | :8080 | :8081 |
|---|---|---|
| 任务 | 独立交易能力 | 母项目价值策略 |
| 方案 | `general`（万能型） | `mother`（母价值） |
| 选股 | 自有池/筛选/AI 提名 | 母筛选 + 母 AI 分析（权威） |
| 节奏 | AI 自主；周频仅建议 | 持续追踪母信息；不固定周频 |
| 持仓 | 通用中线/趋势/质量/RS | 完全按母信号/区间/止损/目标 |
| 依赖 | 不依赖母项目 | 依赖母库可读与信号质量 |
| 失败模式 | 自主策略无 alpha | 母信号缺失/长期空仓（如当前 99% 现金） |

## 4. 配置

- `:8081` 的 `strategy.local.yaml`：`active: mother`（已有）；
- `:8081` 的 `agent.local.yaml`（gitignored）：
  ```yaml
  agent:
    rebalance_enabled: false   # 不固定周频；持续追踪母信息
  ```
- `:8080` 不创建上述 local 覆盖，保持 `general` + 自主节奏。

## 5. 当前状态与下一步

- 2026-12-12/13：:8081 仅 002215 100 股、99.3% 现金；这是母信号没有
  足够 BUY/区间机会的结果，不是执行故障；审计见
  `docs/mother-signal-audit-20261212.md`。
- `value-cards` 会解析母 `ai_analysis` 的 verdict/MOS/price_tiers/护城河/
  管理层/信息等级/一票否决；但**只展示，不作为子项目额外否决**。
- `value-scorecard` / `value-cohort` / `value-gate` 是**研究工具**，
  不是 :8081 的投资限制；`reject` 只用于研究结论，不改变母信号执行。
- 下一步：
  1. v0.12.46 已修复母侧审计的区间解析/条件单绕过；等母侧按 tag 干净
     vendor 后更新 :8081；
  2. 继续学术文献 + 数据/偏差 + 严格回测（见 `docs/research-program.md`）；
  3. 行业上限暂不加；不以子项目研究结论否决母项目的 BUY/AVOID。
