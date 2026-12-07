# v0.12.32 发布说明：engine.enabled=false 的实例不再假红心跳

> 发布：2026-12-07。母项目 `:8081` 的 m3 巡检出现红：
> `heartbeat: 应跳未跳 ['engine']`，但 `ops check` 心跳全绿、服务正常。
> 根因是 m3 心跳检查把 `engine` 当成所有实例都应跳，而 `:8081`
> 是 `engine.enabled=false / executor=legacy`，本来就不跑规则引擎。

## 修复

- `m3_verify.check_heartbeat` 增加 `engine_enabled`：
  - `engine_enabled is False` 时从应跳阈值里移除 `engine`，
    detail 标注“engine.enabled=false，engine 心跳不适用”；
  - `engine_enabled is True` 时保持原严格判定（engine 停了仍红）；
  - `None`（配置不可判定）保持旧行为，fail-closed。
- `verify_all` / `daily_check` / CLI `m3 verify` 贯通
  `engine.enabled`，不再只看 executor。
- 新增 `tests/test_m3_heartbeat_disabled.py`：禁用时 stale engine 不红；
  启用时 stale engine 仍红。

## 验收

- 相关测试通过；全量 **1202 passed / 13 skipped**；
- `:8081` 用修复后代码重跑 m3：heartbeat 由 red 转 green/skip，
  `ops check` 仍 0 red；
- 不改变任何交易/采集/风控逻辑。

## 边界

- 只影响“engine.enabled=false”的实例（如 :8081 legacy 看板）；
- `:8080` engine 启用，仍严格要求 engine 心跳；
- 回滚：本版无配置变更，回退即可。
