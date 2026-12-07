# v0.12.25 发布说明：m3 非交易日不再假红 NAV

> 发布：2026-12-06。v0.12.24 部署后跑 release-gate，周日因“今天没有 NAV 行”
> 被判钱类红 → NO-GO。这是**校验工具的周末假红**，不是账本断供：
> 非交易日本来就不写收盘 NAV。本版只改 m3 校验，不改交易/回测。

## 修复

- `utils/m3_verify.py::check_nav`：当天无 NAV 行时先看 `is_trading_day`；
  非交易日返回 `skip`（“非交易日，不要求 NAV 行”），交易日语义完全不变
  （未到点仍 warn，过点仍红）；
- `tests/test_m3_verify_t54.py`：测试的“今天”改为最近交易日，并新增
  非交易日 skip 用例，避免周末 CI 把收盘闸测成 skip 而掩盖真红。

## 验收

- `tests/test_m3_verify_t54.py tests/test_m3_verify_t46.py
  tests/test_t85_check_power.py`：**87 passed / 2 skipped**；
- 周日 :8080 release-gate 预期恢复 GO（NAV 由红转 skip，其余不变）；
- 交易日口径不变：缺当天 NAV / 非收盘口径 / 值复算不符仍红。

## 部署

```sh
cd /home/nec/paper-trading
git pull --ff-only
systemctl restart paper-trading-dashboard
bash deploy/release-gate.sh --root /home/nec/paper-trading
bash deploy/verify-instance.sh --root /home/nec/paper-trading \
  --port 8080 --expect 0.12.25
```

## 边界

- 只改校验工具和测试；v0.12.24 的引擎日内 parity、v0.12.23 的 AI 硬化、
  G2-3 影子统计均不变；
- 非交易日 `skip` 仍保留 `money=True` 标记，但与 `minute_feed` 同口径：
  “不该有的东西没有”不是断供。
