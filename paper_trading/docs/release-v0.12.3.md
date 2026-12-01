# v0.12.3 发布说明

> 发布：2026-12-01。补丁版本：修复 issue #11（决策摘要与最终动作不一致），
> 并纳入引擎迁移路线与实例验收脚本。

## 问题（issue #11）

第二实例 2026-12-01 09:30 的 `agent_decisions.summary` 说“新买入兴业银锡”，
但最终只有 2 笔卖出 + 1 条持有，没有 000426 的订单/成交；同一句末尾又写
“未执行：000426”，前后矛盾。账本/成交/风控都正确，问题只在**摘要文案**。

根因：摘要来自计划阶段的 `plan.summary`；执行阶段母策略 AVOID/买入被拒后，
`agent/loop.py` 只是追加 `；未执行：...`，没有把原文“新买入 X”改成
“计划买入 X（未执行）”。

## 修复

- **一致性校验** `summary_issues()`：
  - 摘要出现“新买入/已买入/买入”完成态，但最终没有“已成交”买入 → 报问题；
  - 摘要出现“已卖出/卖出”完成态，但最终没有“已成交”卖出 → 报问题；
  - 摘要带 6 位代码时逐只核对，防止“卖了 A 说成卖了 B”；
  - “等待/计划/未执行/条件/观望”等从句不误报。
- **AI 返工** `finalize_summary()`：
  - 发现问题时，把**最终 actions + status + 成交价**交给 AI，只重写摘要；
  - 默认最多 1 次（`agent.summary_rework_attempts`，0=关闭）；
  - 返工后仍不一致，或 LLM 不可用 → 降级为**确定性摘要**（从最终动作生成）；
  - **只改文案，不回写 actions/orders/fills**；返工边界写死在函数注释里。
- **审计**：`ai:decide` / `agent_decisions.result` 增加 `summary_meta`
  （`source=llm|llm_reworked|deterministic_fallback`、`attempts`、`issues`、
  `original`），面板/回放可区分“原摘要/返工后/兜底”。
- **配置三件套**：`AgentConfig.summary_rework_attempts` +
  `utils.config.load_config` + `cli.py` 构造 + `config.yaml`（默认 1）。

## 同时纳入（不加运行时行为）

- `docs/engine-migration-rqalpha.md`：自研 L1 → rqalpha 的 P0–P6 路线；
- `deploy/verify-instance.sh`：实例版本/cron/分钟线/计划/面板一条命令验收；
- `docs/rqalpha-backtest-parity.md` 5.2：T+1 `open_auction` 实测；
- `tools/rqalpha_t1_probe.py` / `rqalpha_backtest_probe.py`：隔离探针。

## 测试

- `tests/test_agent_summary_rework.py`：10 条（误报过滤、代码逐只核对、
  AI 返工成功/失败、次数上限、无 LLM 降级、不调用 LLM 的短路）。
- 全量：**1130 passed / 13 skipped**。

## 边界

- 不改撮合、账本、策略、风控；只改决策摘要文案；
- 返工不会重新下单/改仓；出现不一致时最多多一次小 LLM 调用；
- `agent.summary_rework_attempts=0` 可完全关闭，行为回到 v0.12.2。

## 回滚

- 代码回 `v0.12.2` 并重启 dashboard；
- 或只把 `agent.summary_rework_attempts` 设为 0（保留校验日志，不改文案）；
- 本版本未改账本，不需要数据回滚。

## 发布结果（2026-12-01）

- tag：`v0.12.3`（commit `0a84c75`）
- Release：https://github.com/oldfunk/paper-trading/releases/tag/v0.12.3
- 生产 `release-gate`（含全量 pytest）：**GO**
  - 全量 **1130 passed / 13 skipped**；
  - 钱类快照前后一致：cash 55,540.5552 / 持仓 4 / fills 49 / nav 41；
  - `ops check` 0 红，`intraday=green`；`data contract` / `raw-coverage --gate`
    / `qfq-check` / `m3 daily-check` 均 PASS；面板 5 接口 200；
- 独立版 :8080：`0a84c75`，`paper_trading.__version__ = 0.12.3`；
  `verify-instance.sh` **PASS**（版本、cron、分钟线、计划、三个面板接口）；
- 母项目 :8081：仍 v0.12.1，升级单独立项（母项目 issue #13，二选一采集）。
