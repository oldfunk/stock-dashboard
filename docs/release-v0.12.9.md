# v0.12.9 发布说明

> 发布：2026-12-03。补丁版本：修复 rqalpha 配置指纹的 int/float 假漂移，
> 以及 rq tick 失败不写心跳导致的静默停摆。

## 问题

`:8080` rq tick 从 12-02 09:30 起每跳报：

```text
配置指纹漂移（存档 34288a78d4b8736f ≠ 当前 922580cef6c350a8）
```

12-02/12-03 计划买入只进 `rq_intents`、没有成交；`daily-check` 12-02/12-03
均 exit=3，但 21:20 `ops check` 因不在应跳时段没有报红。

根因：v0.12.4 把 `build_config` 的 `slippage` 从 int `0` 改成 float `0.0`；
`session_fingerprint` 直接 JSON 序列化，`0` 与 `0.0` 哈希不同，被 fail-closed
闸当成“换账本”。

## 修复

- `session_fingerprint`：`slippage` 做 int/float 规范化，`0` 与 `0.0`
  返回同一指纹；当前指纹回到存档 `34288a78...`。
- `rq tick`：executor/账本/`run_session` 异常都写
  `heartbeat.touch("rq_tick", ok=False, detail=...)`；成功/失败都有心跳。
- `heartbeat.probe` / `m3_verify.check_heartbeat`：最近 24h 内 `ok=false`
  直接判红，即使不在应跳窗口；21:20 `ops check` 能看见白天停摆。
- 状态恢复：部署后用
  `ledger reset-state --only rq_intent_pending rq_session_state`
  挪走 12-01 旧 state、未决意图标 rejected；不碰风控峰值/条件单。

## 测试

- 指纹 `slippage=0` vs `0.0` 同哈希；
- `rq_tick ok=false` 在非应跳时段仍红；
- 全量：**1142 passed / 13 skipped**。

## 事故记录

`docs/incident-2026-12-03-rq-fingerprint.md`

## 回滚

- 回 `v0.12.8` 并重启 dashboard；指纹仍会漂移（不推荐）。
- 状态目录已备份为 `var/rq_state/live.pre-reset-*`，可人工恢复。

## 发布结果（2026-12-04）

- tag：`v0.12.9`（commit `73f1f3c`）
- Release：https://github.com/oldfunk/paper-trading/releases/tag/v0.12.9
- 生产 `release-gate`：**GO**（状态恢复后重跑；1142 passed / 13 skipped）；
- 状态恢复：`ledger reset-state --only rq_intent_pending rq_session_state`
  于 2026-12-04 00:01 执行；旧 state 移到
  `var/rq_state/live.pre-reset-20261204-000128`；钱类快照未变
  （cash 55,540.5552 / positions 4 / volume 2200）；
- `rq tick` 手动空跑：`ok=true, idle`，心跳 `rq_tick ok=true`；
- `m3 daily-check` 12-03/12-04：**0 红**（12-03 15/2/0，12-04 11/4/0）；
- 12-04 09:30 首跳仍待验证（新 state 从账本重建 + 计划 #36）。
