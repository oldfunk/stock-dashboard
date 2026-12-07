# v0.12.22 发布说明：影子参考量只取执行日之前的完整日线

> 发布：2026-12-05。v0.12.21 的 G2-3 影子统计在 AI 计划执行路径用
> `bars[-1]` 作参考量；执行时 `sync_data` 可能已抓到**当日未完成日线**，
> 导致影子参考量偏小、误报“本应拒”。本版只修正参考量选取，不改变成交。

## 修复

- `agent/loop.py`：AI 计划下单/影子判定取 `timestamp.date() < 执行日` 的
  最后一根日线（盘中通常为 T-1）；只有没有任何更早 bar 时才回退到
  `bars[-1]`（新股/数据缺口，记录里仍带实际 `ref_volume`）。
- 正式闸门仍默认 `max_volume_participation=0.0`，成交行为不变；
  `max_volume_participation_shadow=0.05` 仍只写 `op_log[matching:shadow]`。

## 验收

- 新增 `PaperBroker.log_matching_shadow()` 公共入口测试（rqalpha 路径
  与 legacy 共用）；`tests/test_matching_refinement.py` 共 21 项；
- `tests/test_matching_refinement.py tests/test_m3_takeover.py
  tests/test_agent.py`：**123 passed**；
- v0.12.21 的 release-gate 已 GO（1179 passed / 13 skipped）；本版只改
  参考量选取，随后在 :8080 重跑 release-gate + verify-instance。

## 部署

```sh
cd /home/nec/paper-trading
git pull --ff-only
systemctl restart paper-trading-dashboard
bash deploy/verify-instance.sh --root /home/nec/paper-trading \
  --port 8080 --expect 0.12.22
```

观察 `op_log[matching:shadow]` 时，`ref_volume` 应为执行日前一交易日的
完整成交量；若看到当日部分量，先查 `sync_data` 的日线来源。
