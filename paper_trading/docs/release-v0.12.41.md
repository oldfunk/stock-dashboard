# v0.12.41 发布说明：双实例分工 + 价值手册 + 价值研究卡

> 发布：2026-12-12。两实例**同一份代码**，只差方案与本机配置：
> - :8080 独立/万能型 AI 自主交易；
> - :8081 母项目价值策略，按价值纪律中期持有。

## 1. :8080：保持 AI 自主

- 发布版 `config.yaml` 的 `agent.rebalance_enabled` 默认 **false**；
- 周频只作为“节奏建议（非强制）”进 prompt；
- 不创建 `agent.local.yaml`，不强制周频，保持自主选股与节奏。

## 2. :8081：母项目价值策略

- 新增 `strategy/mother_playbook.py::MOTHER_VALUE_RULES` 并接入 `mother` 方案：
  - 买入：母 `signal == BUY` + 现价在 `buy_zone` + 安全边际 + 质量
    （ROE/OCF/负债率）+ 母分析未过期；
  - 区间与现价偏离 >50% 标 `buy_zone_suspect`，不硬套；
  - 仓位：单票 ≤25%、总仓 ≤90%、现金 ≥10%、最多 5 只、首笔 1/3–1/2、
    禁止补跌；
  - 持有 10–30 个交易日；常规调仓周频；非调仓日只做止损/止盈/论点破坏；
  - 卖出：母 AVOID / stop_loss / take_profit / target / 论点破坏 /
    30 日时间止损；不参考 MA。
- :8081 的本机 `agent.local.yaml`（gitignored）开启
  `rebalance_enabled=true / rebalance_weekday=0 / min_holding_days=10`；
  这是价值纪律，不是“实验”。

## 3. 实例级配置覆盖

- `load_config` 读取与 `config.yaml` 同目录的 `agent.local.yaml`
  （gitignored），只覆盖 `agent` 段；支持 `agent:` 或顶层键；
- 两实例代码同一份，差异只允许 `strategy.local.yaml` / `agent.local.yaml` /
  `engine.local.yaml`；禁止 fork 代码。

## 4. 价值研究卡（只读）

- 新增 `python -m paper_trading.cli strategy value-cards --symbols ... --json`：
  - 现价、PE/PB、ROE、股息率、行业；
  - PE/PB **当前筛选池横截面分位**（不是历史分位）；
  - 买入区间位置/偏离、目标价折价（安全边际）；
  - 质量标记（ROE<8、负债率>70、OCF≤0、财务不可用）；
  - 数据缺口/`ai_failed`/`buy_zone_suspect` 显式标；
- :8081 的 AI 上下文自动附带 `value_cards`（只读证据，不直接下单）；
- 不写账本、不改配置。

## 5. 审计与测试

- 母信号审计 `docs/mother-signal-audit-20261212.md`：最新一轮 27 只中
  BUY 1、空信号 9、5 只买入区间与现价差 1.5 倍以上；:8081 高现金首先是
  输入质量问题，不是执行故障；
- 新增 `test_mother_playbook.py` 3 项、`test_value_cards.py` 2 项、
  `test_agent_local_override.py` 2 项、契约探针 1 项；
- 全量 **1231 passed / 13 skipped**；
- 周末顺手修 `test_liquidation_safety` 的墙钟假红（+1 天 → +7 天）。

### 契约探针修正（后续 v0.12.42）

- `data contract` 不再把 `selected_for_ai=0` 行的空 `ai_trade_strategy`
  当成形状漂移（母项目本来就不送这些行去 AI）；`ai_failed` 改为 warning，
  不再阻断发布；选中行为空仍是 error。
- 原因：12-11 母库 27 行里 7 行未送 AI、2 行 AI 失败，旧探针把它们当契约红，
  释放门禁 NO-GO；这是口径问题，不是代码接口漂移。详见 `release-v0.12.42.md`。

## 6. 部署

- :8080 与 :8081 同 tag/v0.12.41；
- :8080 不创建 `agent.local.yaml`，保持自主；
- :8081 创建 `agent.local.yaml` 开启价值纪律周频；
- 发布前清理旧买入条件（只留卖出止损/止盈）；
- 回滚：删除 :8081 的 `agent.local.yaml` 即停止周频；代码可整体回退 tag。
