# v0.12.18 发布说明：AI 计划 symbol 归一 + 周末 m3 假红

> 发布：2026-12-05。**周一 12-07 计划的前置修复**：NVIDIA 模型在计划里把
> `symbol` 写成 `融捷股份(002192)`，旧代码按原字符串匹配持仓/行情闸，
> 导致 `ops quote` 红、执行层找不到标的。本版统一抽成 6 位代码。

## 修复

1. **AI 计划 symbol 归一**（`utils/markets.py::ai_symbol`）：
   - 支持 `002192` / `融捷股份(002192)` / `002192.SZ` / `920156.BJ`；
   - 应用于 `agent/loop.py` 的 `_plan` 保存、`_execute_plan` 读取、
     `ops_status._plan_action_symbols`、`mother_strategy.clean_mother_actions`；
   - 已把现有 **plan #37** 的 `actions`/`conditions` symbol 批量归一
     （备份 `/tmp/plan37.before.json`），`ops quote` 从红转绿。
2. **周末 m3 假红**：`check_minute_feed` 在非交易日返回 `skip`
   （“非交易日，不要求分钟线”），不再把周六/节假日的 0 行判红；
   原有“盘中无当天线红/收盘后 warn”的交易日语义不变。

## 验证

- 新增 `tests/test_ai_symbol_normalization.py` 2 项 + 周末 minute_feed 1 项；
- 全量：**1169 passed / 13 skipped**；
- :8080 实测：plan #37 归一后 `ops check` **0 红**（qfq 黄）；
  m3 周末不再因 minute_feed 红；
- 12-07 计划：:8080 #37（卖 002192/300390/002709，其余 hold，现金不足不新买）；
  :8081 #29（母策略 AVOID 卖 000848 200）。

## 边界

- `:8081` 仍 v0.12.16（按用户要求暂不处理）；其 plan #29 symbol 是 6 位码，
  本次不受影响；后续 vendor v0.12.18 可同步该归一。
- :8080 已切 NVIDIA Nemotron、`picks_enabled=false`、context 32k；
  provider 切换备份 `secrets.local.json.bak-20261205-1015`。
