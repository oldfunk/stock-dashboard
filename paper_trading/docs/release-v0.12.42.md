# v0.12.42 发布说明：契约探针口径修正（补 v0.12.41 发布门禁）

> 发布：2026-12-12。v0.12.41 的 release-gate 被 `data contract` 判 NO-GO：
> 母库 `screening_result` 里 `selected_for_ai=0` 的行本来就不送 AI，
> `ai_trade_strategy` 为空是正常形状；旧探针把这些行当“契约漂移”。
> v0.12.42 只修这一个门禁口径，交易策略/代码行为与 v0.12.41 一致。

## 修改

- `integration/probes.py::probe_strategy`：
  - 读取 `selected_for_ai`（若母库有该列）；`selected_for_ai=0` 的行跳过，
    计入 `shape.skipped_unselected`，不再产生 `empty` error；
  - `ai_failed=1` 的行从 error 改为 **warning**（上游 AI 失败不是接口形状漂移）；
  - 选中行（`selected_for_ai=1`）空策略仍是 error，保持 fail-closed；
  - `shape` 增加 `skipped_unselected` 计数。
- 新增 1 项测试：未选中空行不算漂移；选中空行仍报错。

## 背景（母信号审计）

- 2026-12-11 母库 27 行：9 行空策略，其中 7 行 `selected_for_ai=0`，
  2 行 `ai_failed=1`；旧探针把 7 行未选中当成契约红。
- 真正的信号质量问题在 `docs/mother-signal-audit-20261212.md`：
  1 个 BUY、5 个买入区间与现价差 1.5 倍以上；这是母侧研究问题，
  不在本版用“放宽门禁”掩盖。

## 验收

- 全量 **1231 passed / 13 skipped**；
- release-gate 目标 GO；
- 两实例同 tag v0.12.42；:8080 自主、:8081 价值周频。

## 边界

- 不改交易/风控/撮合；
- 不修改母库；
- 不改 `selected_for_ai` 的生成逻辑（母项目职责）。
