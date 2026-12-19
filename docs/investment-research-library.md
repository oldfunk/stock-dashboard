# 投资研究资料库（2026-12-12；2026-12-19 增 H-006）

> 用途：为 `S-BASE-v1` 和 H-003/H-004/H-005 提供可追溯的研究来源；H-006 小盘/错杀研究线使用同一证据分级（进入 Phase 2 前补齐 A/B+C 精读）。
> 规则：只有 A/B 级研究能作为策略主依据；C/D 级只用于提出假设/解释制度。
> 状态：`待读` / `已读` / `已测试` / `不适用`。

## 1. 价值与估值

| 来源 | 类型 | 核心思想 | 用途 | 状态 |
|---|---|---|---|---|
| Graham & Dodd, *Security Analysis* | 书籍 | 安全边际、资产/盈利估值 | 价值原则与估值框架 | 待读 |
| Graham, *The Intelligent Investor* | 书籍 | 市场先生、防御型/进取型 | 风险态度与买入纪律 | 待读 |
| Fama & French (1992, 1993) | A | 价值/规模因子（HML/SMB） | 价值/规模基线 | 待读 |
| Fama & French (2015) | A | 五因子：盈利/投资 | 质量/投资代理 | 待读 |
| Damodaran, *Investment Valuation* | 书籍 | 现金流/相对估值 | fair_value 方法 | 待读 |
| Penman, *Financial Statement Analysis* | 书籍 | 报表重构、ROE 分解 | 质量与估值口径 | 待读 |

## 2. 质量、盈利与应计

| 来源 | 类型 | 核心思想 | 用途 | 状态 |
|---|---|---|---|---|
| Novy-Marx (2013), gross profitability | A | 毛利/资产预测收益 | 质量因子 | 待读 |
| Asness, Frazzini & Pedersen (2019), QMJ | A | 质量-minus-junk | 质量组合 | 待读 |
| Sloan (1996), accruals | A | 应计异象 | OCF/NI、盈利质量 | 待读 |
| Piotroski (2000), F-score | A | 基本面改善 | 基本面动量 | 待读 |
| Greenblatt, *The Little Book That Beats the Market* | D | 质量+便宜（magic formula） | 假设来源，不作主依据 | 待读 |

## 3. 风险、周期与行为

| 来源 | 类型 | 核心思想 | 用途 | 状态 |
|---|---|---|---|---|
| Marks, *The Most Important Thing* / memos | D | 周期、风险优先、逆向 | 风险框架/假设 | 待读 |
| Kahneman & Tversky 前景理论 | A | 损失厌恶/框架效应 | 行为偏差解释 | 待读 |
| Barberis & Thaler,行为金融综述 | A | 行为因子 | 解释价值/动量 | 待读 |

## 4. A 股与制度

| 来源 | 类型 | 核心思想 | 用途 | 状态 |
|---|---|---|---|---|
| Liu, Stambaugh & Yuan (2019), Size and value in China, JFE | A | A 股 size/value 等因子 | A 股因子适配（H-003/H-006 因子口径/基准） | 待读 |
| 中证指数公司 methodology | C | 指数编制/行业分类 | 基准/行业口径 | 待读 |
| 申万行业分类 | C | 行业归属 | 行业中性化 | 待读 |
| 交易所停牌/退市/ST 规则 | C | 交易制度 | 数据清洗/回测 | 待读 |
| 中金/中信/华泰等行业研究 | C | 行业/会计背景 | 解释假设 | 待读 |

### 4.1 H-006 小盘/非龙头/错杀（2026-12-19 启动，全部待读）

| 来源 | 类型 | 核心思想 | 用途 | 状态 |
|---|---|---|---|---|
| De Bondt & Thaler (1985), *Does the Stock Market Overreact?*, Journal of Finance | A | 长期过度反应/反转 | H-006b 错杀回撤假设（对照，不预设方向） | 待读 |
| Jegadeesh & Titman (1993), *Returns to Buying Winners and Selling Losers*, Journal of Finance | A | 动量/反转对照 | H-006 收益分解与动量控制 | 待读 |
| Amihud (2002), *Illiquidity and Stock Returns*, Journal of Financial Markets | A | 非流动性溢价 | 小盘流动性/冲击成本/容量 | 待读 |
| 交易所股票上市规则/退市规则、T+1/涨跌停/ST 制度文件 | C | A 股交易与退市制度 | 可执行性、壳/退市陷阱、数据清洗 | 待读 |
| 中证指数公司中证500/1000/2000等小盘指数方法 | C | 小盘基准编制 | 小盘基准与风格对照 | 待读 |

> 规则：H-006 进入 Phase 2 实证前至少完成 2 篇 A/B + 1 份 C 的精读记录（结论/适用边界/本地复现方式）；当前均待读，因此 Phase 0 只做诊断，不形成策略结论。

## 5. 书籍/实践（原则来源）

| 来源 | 类型 | 用途 |
|---|---|---|
| Buffett 致股东信（owner earnings） | D | 所有者盈余框架 |
| Munger, *Poor Charlie's Almanack* | D | 逆向/多元思维 |
| Fisher, *Common Stocks and Uncommon Profits* | D | 成长/调研 |
| Lynch, *One Up on Wall Street* | D | 可理解生意 |
| Klarman, *Margin of Safety* | D | 安全边际/催化剂 |

## 6. 使用规则

1. 每条策略规则必须能指向至少一个来源或明确写“内部假设”；
2. 引用论文写作者/年份/期刊，不抄结论当证据；复现后再进策略；
3. 书籍/名言只进“假设/原则”，不进 AI 分析正文；
4. 任何 C/D 级来源支持的规则，只能先 shadow，不能直接自动交易；
5. 资料库随研究更新，不把未读资料标成已读。
