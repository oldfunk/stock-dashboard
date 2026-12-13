# 子项目 v0.12.45 审计复核（2026-12-13）

> 状态：**暂缓 vendor**。审计提交本身不合并；等子项目修复后按新 tag 接入。
> 上游 Issue：`oldfunk/paper-trading#18`。
> 复核范围：生产本地 vendor v0.12.44/45（生产 main `491bd64`/`17fd73b`，不在 origin/main），以及子项目 `v0.12.40..v0.12.45` 累计代码。

## 1. 审计提交在哪里

- 生产 `/home/nec/stock-dashboard` 本地 main 领先 origin/main 12 个提交，包含：
  - `491bd64 vendor: paper-trading v0.12.44`
  - `17fd73b vendor: paper-trading v0.12.45`
  - 以及 v0.12.42/43 的 vendor 提交。
- 母仓本地 `paper_trading/` 仍是 **v0.12.40**；生产 `:8081` 已运行 **v0.12.45**。
- 这些 vendor 提交**未推到 origin**，也不应直接推送；母侧按 tag 重新做干净 vendor。

## 2. 结论

**不合并/vendor v0.12.45 现状。** 代码方向（:8081 遵循母方向、不加子项目投资否决）正确，但 v0.12.45 的“数据完整性闸”有两个高优先级绕过，和 release 的 fail-closed 声明不一致。

| 级别 | 问题 | 影响 |
|---|---|---|
| 高 | `buy_zone` 为 `unknown`/`N/A`/`合理区间`/`暂无` 或“价格+市值”混合文本时，`buy_violation` 放行 | 母 BUY + 占位区间可在任意价格买入 |
| 高 | 买入条件单未调用母信号闸；AVOID 也不取消已挂买入条件 | 条件单可在 HOLD/AVOID 时触发买入 |
| 中 | `parse_price_zone("PE 8-12")` 被当价格区间 | 估值文本被误当价格 |
| 低 | `_held_trading_days` 只看 30 根日线 | 若启用 `min_holding_days=120`，常规卖出会被错误锁住；:8081 当前 `rebalance_enabled=false`，未触发 |
| 文档 | release 称 `ai_analysis`（verdict/估值/风险/论点）为权威，但 :8081 上下文只注入 signal/buy_zone/stop/target/score | 文档与接线不一致；不影响买卖方向，但“完全遵循”被夸大 |

## 3. 复现（生产 v0.12.45 实测）

```python
from paper_trading.agent.mother_strategy import buy_violation

base = {"signal": "BUY", "ai_failed": False, "stop_loss": "x"}
for zone in ("", "unknown", "N/A", "合理区间", "暂无",
             "5.5-6.5元（市值50亿）", "PE 8-12"):
    refs = {"002215": {**base, "buy_zone": zone}}
    print(repr(zone), "->", buy_violation("002215", 18.27, refs))
```

结果：只有空串被拒；其余全部 `None`（放行）。`PE 8-12` 还会被 `parse_price_zone` 解析为 `(8.0, 12.0)`。

条件单路径：`AgentTrader._arm_conditions` 对 `side=buy` 只查金额/周频/健康度/重复，没有 `_mother_block`；`_mother_avoid_sells` 只补卖持仓，不取消已挂买入条件。

## 4. 复核中确认正常的部分

- v0.12.42 `probe_strategy`：`selected_for_ai=0` 不再算契约漂移，`ai_failed` 降 warning，口径正确。
- v0.12.44 方向：:8081 不额外加 MOS/护城河/最短持有期/周频否决，符合母侧边界。
- 子项目目标测试 `tests/test_mother_strategy.py` + `tests/test_mother_playbook.py` **39 passed**。
- 研究工具 `shadow-value`/`value-cohort`/`value-gate` 为只读，不进入交易路径。
- 生产 `:8081` 当前 plan #34 全 hold、`conditions=[]`，12-14 无即时触发风险。

## 5. 处置

1. 母项目**暂不 vendor v0.12.45**，不把生产本地 vendor 提交推到 origin。
2. 子项目发 v0.12.46，修复：
   - 占位/PE/混合文本的 `buy_zone` 一律 fail-closed（明确市值口径除外）；
   - `_arm_conditions` 买入条件接 `_mother_block`；
   - AVOID/非 BUY 取消或拦截已挂买入条件；
   - 回归测试覆盖上述形状。
3. 修复版发布后，母侧按 `docs/subproject-protocol.md` 从 tag 做干净 vendor，跑 vendor gate，再更新生产。
4. 生产 `:8081` 在新 tag 前保持现状；12-14 计划无 conditions，若 17:45 计划窗口前仍未修复，需在计划生成后人工只读核对 `conditions` 是否含买入条件。

## 6. 证据

- 生产 vendor 提交：`491bd64`（v0.12.44）、`17fd73b`（v0.12.45）
- 生产运行版本：`paper_trading/paper_trading/__init__.py = 0.12.45`
- 生产 plan #34：`pending`，15 actions 全 hold，`conditions=[]`
- 子项目 Issue：https://github.com/oldfunk/paper-trading/issues/18
