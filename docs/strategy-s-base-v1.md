# S-BASE-v1 价值投资策略规格（草案）

> 创建：2026-12-12 · 归属：母项目 · 状态：**draft**（待 H-003/H-004 研究后定稿）
> 定位：母项目的价值投资策略单一事实源；子项目按此契约做执行/回测，不反向改母策略。
> 边界：只做纸盘/研究，不接真实账户；所有数字由代码从 PIT 数据计算，LLM 不造数。

## 1. 目标

把“价值投资”从原则/名言落成可测量、可回测、可归因的规则：

- 选什么：质量 + 估值 + 安全边际；
- 买多少：单票/行业/现金约束；
- 什么时候卖：估值到位、基本面破坏、论点证伪；
- 怎么验证：前瞻收益、超额、回撤、换手、归因。

## 2. 原则 → 可测量代理

| 原则 | 代理指标 | 数据来源 | 当前状态 |
|---|---|---|---|
| 安全边际 | PE/PB、FCF 收益率、买入区间折价 | daily_close、financial_summary | 已有 |
| 质量/护城河 | ROE/ROIC 稳定性、毛利率、净利率 | financial_summary | 已有 |
| 所有者盈余 | OCF/FCF、资本开支、现金转化 | financial_history | 已有 |
| 盈利质量 | OCF/NI、应计 | financial_summary | 已有 |
| 基本面改善 | ROE/毛利/负债变化 | financial_history | 已有 |
| 投资纪律 | 资产/股本扩张 | financial_history | 已有 |
| 周期/风险 | regime、回撤、暴露 | market_state_daily、归因 | 已有 |

原则来自 Graham/Buffett/Munger/Marks 等；具体判据以学术研究（Fama-French、Novy-Marx、QMJ、Sloan、Piotroski）和本地回测为准，不在分析正文引用名言。

## 3. 股票池与硬门

沿用当前 7 门 + 初筛，不在本规格里放宽：

- 初筛：PE 3-20、PB ≤3.5、市值 30-50000 亿、价格 ≥0.5、排除 ST/退
- 7 门：PE、ROE、OCF/NI、毛利率、净利率、负债率、FCF/现金
- 次新、停牌、退市按 allowlist/缺口清单处理，不插值

差异只体现在：**通过 7 门后的排序、仓位、卖出和 AI 判断**。

## 4. 评分（当前 5 维）

`score = ROE + PE + growth + debt + margin + consistency_bonus`

- 评分是“质量/估值综合分”，不是收益预测；
- H-004 要验证评分对 20/60/120/250 日超额的预测力；
- 若预测力不足，评分只用于排序，不单独作为买入理由。

## 5. 买入规则（草案）

必须同时满足：

1. 通过 7 门；
2. 母策略信号 = BUY；
3. 现价在 `buy_zone` 内；
4. 有明确 `fair_value` 和安全边际（现价相对 fair_value 折价 ≥ 策略阈值）；
5. 仓位未超单票/行业/现金约束；
6. 无未解决的 kill criteria。

仓位草案（待 H-003 后定）：

- 单票初始 ≤10% NAV，绝对上限 20%；
- 单行业 ≤30% NAV；
- 总仓位 ≤80%，risk_off 时现金 ≥30%；
- 单笔下单 ≤10% NAV（与纸盘 `max_single_order_pct_nav` 对齐）。

## 6. 卖出规则（草案）

任一触发：

- 母策略信号 = AVOID；
- 现价 ≥ `sell_zone` / fair_value 上沿；
- 基本面破坏：ROE/OCF/FCF 连续恶化、负债骤升、审计/治理风险；
- 论点被证伪（kill criteria 命中）；
- 止损：跌破策略止损位（按波动/基本面，不拍脑袋）；
- 持有期到期且未兑现（按策略复核，不机械卖出）。

## 7. AI 输出契约

> 2026-12-13：`ANALYSIS_PROMPT` 已接入 `strategy_id / fair_value / position_size_pct / holding_period_days / kill_criteria`，规则 15 约束；生产待部署。

AI 只输出结构化判断，不直接下单：

```json
{
  "strategy_id": "S-BASE-v1",
  "signal": "BUY | HOLD | AVOID",
  "confidence": "高 | 中 | 低",
  "fair_value": {"low": 0.0, "mid": 0.0, "high": 0.0},
  "buy_zone": {"low": 0.0, "high": 0.0},
  "sell_zone": {"low": 0.0, "high": 0.0},
  "position_size_pct": 0.0,
  "holding_period_days": 0,
  "thesis": "一句话核心逻辑",
  "catalysts": ["..."],
  "risks": ["..."],
  "kill_criteria": ["什么情况下论点失效"],
  "evidence": [
    {"field": "roe_5y_avg", "value": 0.0, "source": "financial_summary"},
    {"field": "pe", "value": 0.0, "source": "daily_close/financial_summary"}
  ],
  "unknowns": ["缺失/不可用字段"]
}
```

约束：

- `position_size_pct` 不得超过策略上限；执行层再做一次风控；
- 所有数字必须能在 `evidence` 找到出处；
- 缺数据写 `unknowns`，不补 0、不猜；
- 不输出“某某大师说”，只写原则和证据。

## 8. 数据与可复现

- PIT：财务用披露日/报告期，价格用当日收盘；不把未来数据回填到过去；
- 缺失：显式 `unknown`，不插值；
- 快照：研究前落不可变副本（R6-lite），实验从副本重跑；
- 归因：按策略/行业/个股/regime，费用/滑点单列。

## 9. 验收

1. H-003/H-004 报告：龙头偏好、评分预测力、价值+质量+规模组合；
2. 纸盘影子：AI 信号 vs 母规则 vs 前瞻收益，连续 8 周；
3. 执行质量：成交价/滑点/费用/拒单可复算；
4. 回撤/暴露在阈值内；
5. 所有结论可从快照复跑。

## 10. 版本与归属

- 母项目：策略规格、基本面数据、AI 分析、纸盘价值策略、归因；
- 子项目：执行/撮合/风控/量化策略/回测框架/实例运维；
- 子项目按本契约适配，不反向改母策略；
- 版本：`S-BASE-v1` 草案 → 研究定稿 → `v1.0`；任何阈值变更都要版本号 + 证据。

## 11. 明确不做

- 不做日内/高频；
- 不做宏观择时；
- 不用 LLM 生成数字；
- 不接真实账户，直到 Q5 门槛；
- 不因为“高分”就默认是龙头/好公司，必须过 H-003。

## 12. 待研究

- 龙头/大市值是否提升风险调整后收益（H-003）；
- 评分是否有预测力（H-004）；
- 价值+质量+规模的最佳组合（H-005）；
- A 股行业/市值中性化后的稳健性；
- 卖出阈值与持有期的最优区间。
