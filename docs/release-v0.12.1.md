# v0.12.1 发布说明

> 发布：2026-11-30。补丁版本：修复第二实例 `engine.enabled=false` 时
> `/api/health` / `ops check` 交易日 09–15 假红（issue #8）。

## 修复

- `heartbeat.probe()` 新增 `engine_enabled`：
  - `false` → engine 标 `disabled`，不要求心跳、不计入 `unhealthy`；
  - `true/None` → 保持 fail-closed（应跳未跳仍红）。
- `/api/health`、`ops check`、`health check` 都读取 `engine.enabled`
  （含 `engine.local.yaml` 覆盖），三者口径一致。
- 第二实例未装 engine cron 不再假红；真正 engine 故障仍会红。

## 测试

- `engine.enabled=false` + 无心跳 → healthy；
- `engine.enabled=true` + 无心跳 → stale/red；
- `/api/health` 与 `ops check` 都传递同一个 `engine_enabled`。
- 全量测试：**1111 passed / 13 skipped**。

## 边界

- 不改撮合、不改账本、不改默认策略；
- `engine.enabled` 仍由本机配置决定，发布版 `config.yaml` 保持 `false`；
- 母项目 vendor 需重新 `subtree pull v0.12.1`。
