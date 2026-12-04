# 事故：rq tick 配置指纹漂移，12-02/12-03 未成交（2026-12-03）

## 摘要

`:8080` 的 rqalpha 执行线从 **2026-12-02 09:30** 起每跳报：

```text
配置指纹漂移（存档 34288a78d4b8736f ≠ 当前 922580cef6c350a8）
```

rq tick 全程 fail-closed 拒跑，12-02/12-03 的计划买入只进 `rq_intents`
队列、没有成交；AI 计划仍标 done，摘要写“已入队待执行”。
`daily-check` 在 12-02/12-03 均 `exit=3`（红项 `intent_queue`、`init_align`），
但 21:20 的 `ops check` 因“不在应跳时段”没有报红，形成静默停摆。

## 根因

v0.12.4 给 `build_config` 加滑点参数时，把：

```python
"slippage": 0        # int
```

改成了：

```python
"slippage": float(slippage or 0.0)   # 0.0
```

`session_fingerprint` 直接 `json.dumps`：

- 旧：`"slippage": 0` → 指纹 `34288a78...`
- 新：`"slippage": 0.0` → 指纹 `922580ce...`

**配置语义没变，只有数值类型变了**，但 fail-closed 闸把它当成“换费率/换账本”，
拒绝续跑。存档 state 停在 12-01 09:32。

## 影响

- 12-02：#34 买 002192 200 入队后过期（`expired`），无成交；
- 12-03：#35 买 002192 200 仍 `queued`；盘中条件 601872/000426 也 `queued`；
- 12-02/12-03 NAV 仍正常写（持仓不变，仅盯市）；
- 12-03 15:30 `daily-check`：`red=2`（`intent_queue`、`init_align`），
  `rollback_required=true`；
- 无重复成交、无错价成交（rq tick 一笔都没执行）。

## 修复

1. **v0.12.9 指纹数值规范化**：`session_fingerprint` 把 `slippage` 的
   `0` / `0.0` 归一成同一值；实测当前指纹回到 `34288a78...`，与存档一致。
2. **rq tick 失败也写心跳**：executor/账本/`run_session` 异常都
   `heartbeat.touch("rq_tick", ok=False, detail=...)`，不再只留日志。
3. **心跳错误可见**：`heartbeat.probe` / `m3_verify.check_heartbeat` 对
   `ok=false` 的记录直接判红（24h 内），即使当前不在应跳窗口——21:20 的
   `ops check` 不会再漏掉白天停摆。
4. **状态恢复**：部署 v0.12.9 后，用
   `ledger reset-state --only rq_intent_pending rq_session_state`
   把 12-01 的旧 state 目录挪开、未决意图标 rejected；不碰风控峰值/条件单。
   下一跳从当前账本重建会话（现金/持仓/T+1 以账本为准）。

## 验证

- 指纹：`session_fingerprint` 对 `slippage=0` 与 `0.0` 返回同一哈希；
- 心跳：注入 `rq_tick ok=false` 后，`probe` 在非应跳时段仍判红；
- 状态：`session.json` 移走、`rq_intents` 无 pending/queued、钱类快照未变；
- 12-04 09:30 首跳必须成交/或按规则如实拒绝，并写 `rq_tick ok=true`。

### 实际恢复（2026-12-04 00:01）

```text
ledger backup --stamp pre-rq-reset-20261203   # 先冷备
ledger reset-state --only rq_intent_pending rq_session_state --yes \
  --reason "2026-12-02..03 rq tick fingerprint drift ..."
```

- state 移到 `var/rq_state/live.pre-reset-20261204-000128`；
- 钱类快照未变：cash 55,540.5552 / positions 4 / volume 2200；
- `rq_intents` 只剩 executed/expired/rejected，无 pending/queued；
- `rq tick` 空跑：`ok=true, idle`，心跳 `rq_tick ok=true`；
- `m3 daily-check` 12-03/12-04 均 0 红；
- `release-gate` 重跑 GO。

## 预防

- 指纹字段做数值规范化（int/float 不制造假漂移）；
- 所有 fail-closed 拒跑必须写 `ok=false` 心跳；
- `daily-check` 红要有人看：后续把 `daily_check.jsonl` 红项接入面板/告警
  （本事故 12-02/12-03 已红两天，21:20 ops 却是绿）。
