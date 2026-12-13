# v0.12.43 发布说明：交易策略优化阶段 + 仓库卫生

> 发布：2026-12-12。正式进入交易策略优化阶段：把“母项目做分析、子项目做策略，
> 周验证/月归因/季评策略”的论点写进文档并落到代码；两实例统一 v0.12.43。

## 1. 策略优化

### :8080（独立/万能型）
- `general` 手册明确“风格自主”：趋势/价值/事件/均值回归由 AI 选择；
- 每条买卖声明 `style`（trend/value/event/mean_reversion/other）并进审计；
- 仍不强制周频，`rebalance_enabled=false`。

### :8081（母项目价值）
- 持有周期改为 **6–12 个月起、可 3–5 年**；去掉 30 日时间止损，改为
  季度复核、连续 1–2 年无进展才考虑时间止损；
- 周频只做复盘，不强制每周交易；最短持有期下一版配置为 120 个交易日；
- 新增 `mother.analysis_reports` 解析母 `ai_analysis`：
  `verdict`、`margin_of_safety`、`price_tiers`、护城河/管理层/信息等级/
  一票否决/镜像测试/反向思考；
- `strategy value-cards` 输出 `analysis` 块与 flags（负安全边际、护城河弱、
  信息 C、veto、镜像失败）；
- 新增 `strategy value-scorecard`：母 BUY/HOLD/AVOID 前向 20/60/120 日
  超额/胜率，按 confidence/verdict 分组，用于周验证。

## 2. 纲领文档

- 新增 `docs/trading-strategy-doctrine.md`：母子边界、三个时钟、
  “周验证不是周交易”、快速证明/长期证明的区分；
- `docs/value-strategy-8081.md`、`docs/default-strategy.md`、
  `docs/strategy-cadence-weekly.md` 同步。

## 3. 仓库卫生

- 新增 `scripts/repo_hygiene.py`：禁止跟踪 secrets/DB/logs/backups/var/
  本地配置/缓存；检查 >5MB 文件与高置信度密钥串；
- `deploy/release-gate.sh` 内置 `repo_hygiene --strict`，发布前自动 NO-GO；
- 文档 `docs/repo-hygiene.md`；AGENTS 增加提交卫生硬规则；
- 子项目远端已删除 43 个已合并历史分支，保留未合并分支；
- 无密钥历史提交；当前 454 个跟踪文件，最大 1.4MB。

## 4. 验收

- 全量 **1234 passed / 13 skipped**；
- release-gate 目标 GO；两实例同 tag v0.12.43；
- :8080 保持自主；:8081 价值 + `agent.local.yaml`
  `rebalance_enabled=true / min_holding_days=120`；
- 发布后观察：周验证信号成绩单、月归因、季度策略评审。

## 5. 发布结果

- :8080 release-gate **GO**（repo hygiene PASS、tests 1234）、verify **PASS**；
- :8081 vendor v0.12.43（母本地 commit `755443d`）、m3 red=0、verify **PASS**；
- :8081 `agent.local.yaml`：`rebalance_enabled=true / weekday=0 /
  min_holding_days=120`；价值手册 6–12 月/3–5 年；`value_cards.analysis` 可用；
- `strategy value-scorecard` 实测：769 条 outcome，按 BUY/AVOID/HOLD 分组；
  最新信号 27 只（1 BUY/5 HOLD/12 AVOID/9 空）。
