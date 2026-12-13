# v0.12.44 发布说明：:8081 完全遵循母项目 + 研究启动

> 发布：2026-12-13。修正 :8081 的定位：它不是“子项目价值策略”，而是
> **完全遵循 Stock Dashboard 分析的执行实例**；子项目不额外加投资限制。
> 同时启动学术/数据研究计划，研究结论不反过来限制 :8081。

## 1. :8081 完全遵循母项目

- `MOTHER_VALUE_RULES` 重写：
  - 母 `ai_trade_strategy`（signal/buy_zone/stop_loss/target_price/
    take_profit）与 `ai_analysis`（verdict/估值/风险/论点）是权威；
  - 子项目不额外加 MOS/护城河/质量/最短持有期/固定周频等投资否决；
  - 只保留账户执行风控：100 股整数倍、T+1、现金、单笔/仓位、
    涨跌停/停牌；
  - 持续追踪母分析更新；没有新信息不重复交易。
- `mother_scheme` 描述/离场说明、`MOTHER_RULES`、AGENTS 同步。
- :8081 `agent.local.yaml` 改为 `rebalance_enabled=false`（不再固定周频）。
- `value-cards` / `value-scorecard` / `value-cohort` / `value-gate`
  只是研究/展示工具，不改变母信号执行。

## 2. 研究启动（不是结论）

- 新增 `docs/research-program.md`：文献→数据/偏差→因子/样本外→影子/纸盘→
  :8080 通用策略验证；
- 新增 `docs/literature-review-value-20261213.md`：初步检索
  Liu-Stambaugh-Yuan (2019) 中国 EP/剔除最小30%、Asness QMJ、
  Novy-Marx 毛利率、Piotroski F-score、Sloan 应计、Jegadeesh-Titman 动量；
- 明确：**摘要级调研，尚未全文复现/完整回测**；不因文献直接扩大暴露；
- 现有内部证据：60日同日 BUY−全池 -0.04pp、90日 -4.71pp，
  说明“相对沪深300 的超额”主要是池子 beta；研究继续。

## 3. 验收

- 全量 **1235 passed / 13 skipped**；
- 两实例同 tag v0.12.44；
- :8080 保持通用/自主（默认 `rebalance_enabled=false`）；
- :8081 完全遵循母项目、`rebalance_enabled=false`、持续追踪；
- release-gate / vendor / 两实例 verify 见发布记录。

## 4. 边界

- 本次不改变母项目代码/数据库；
- 研究工具不拥有投资否决权；
- 研究未完成前，不宣称策略有效，不扩大价值暴露。

## 5. 发布结果

- :8080 release-gate **GO**（repo hygiene PASS、1235 tests）、verify **PASS**；
- :8081 vendor v0.12.44（母本地 commit `491bd64`）、m3 red=0、verify **PASS**；
- :8081 `agent.local.yaml`：仅 `rebalance_enabled=false`；
  scheme=mother、规则“完全遵循母项目”、`value_cards.analysis` 可用；
- 研究：文献初步 + 因子 IC 初测完成；全市场/长样本/点时/成本/样本外
  仍在 `docs/research-program.md` 进行中。
