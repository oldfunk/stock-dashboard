# 子项目 v0.12.45 审计复核（2026-12-13）

> 状态：**已解决（2026-12-13）**。子项目 v0.12.46 修复后按 tag 干净 vendor；
> 详见 §7。审计提交本身不直接合并，复核证据保留在 §1-§6。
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

## 7. 解决记录（2026-12-13 晚）

子项目发布 **v0.12.46**（tag `v0.12.46`，commit `e3f8e3f`），母侧按 tag
`git subtree pull --prefix=paper_trading paper-upstream v0.12.46 --squash`，
不再沿用生产本地 v0.12.44/45 vendor 提交。

逐条关闭：

- **占位/PE/混合 buy_zone**：`classify_buy_zone` 三分类；`N/A`/`暂无`/
  `不适用`/`暂不建议`/`观望`/`PE 8-12`/`PB 2.5-2.8` 等一律 fail-closed；
  价格+市值混合文本按价格部分校验；明确“亿/市值”为已声明例外（只校验
  signal）。生产 386 种历史 buy_zone 文本已离线扫过：216 种按价格校验、
  52 种市值口径、118 种无效/否定/占位。
- **买入条件单绕过**：`_arm_conditions` 接 `buy_violation`；`ConditionRunner`
  触发时再校验；母信号转非 BUY 时撤销已挂买入条件（即使本批没有新条件）。
- **持有期窗口**：30 根日线覆盖不到建仓日时按 `min_holding_days` 补取；
  仍覆盖不到才放弃闸门。
- **文档口径**：执行以 `ai_trade_strategy` 为准；`ai_analysis`（verdict/
  MOS/护城河）只用于研究卡，不额外作为子项目否决。

验证：

- 子项目全量 **1281 passed / 14 skipped**；:8080 release-gate **GO**、
  `verify-instance --expect 0.12.46` **PASS**；
- 母仓 vendor gate（生产 worktree `bd2a4a4`）：母 **1716 passed**（下限 1716）、
  vendor **1281 passed / 14 skipped**（记录，下限 1219）；提交卫生 954 文件通过；
- 生产 :8081 重启后 `verify-instance --expect 0.12.46` **PASS**
  （plan #34 pending、health healthy；非交易日 minute/prices 两条 WARN）；
  `m3 verify` red=0、`m3 daily-check` red=0 / warn=3 / rollback_required=false；
- 过期条件单 #2（002215 sell，expiry 12-10）已用子项目 `expire_due` 标
  `expired`，不再常亮 armed；
- v0.12.45 的暂缓状态解除，Issue `paper-trading#18` 在 vendor 验证后关闭。

## 8. 母侧独立复核（2026-12-13 晚）

- 子项目全量：在 `/tmp/pt-v01246`（tag `v0.12.46`）独立跑 **1281 passed / 14 skipped**（3:55），与 release 一致。
- 母仓 vendor gate（生产 worktree `9484951`）：母 **1716 passed**、vendor **1281 passed / 14 skipped**；提交卫生 954 文件通过。
- 生产 `:8081`：`verify-instance --expect 0.12.46` **PASS**（非交易日 minute/prices 两条 WARN）；`m3 verify` red=0/warn=3；`m3 daily-check` red=0/warn=3/ok=true；条件单 #2 已 `expired`。
- 独立扫 533 种历史 `buy_zone`：16 种含 `PE\d`、8 种含 `PB\d`，均同时带明确价格或市值口径；未观察到“无空格 PE/PB-only”形状。
- 残余（低）：`classify_buy_zone("PE8-12")`/`("PB2.5-2.8")` 仍被当价格；`PE8-12元` 也先命中价格正则。已开 `paper-trading#19`，不阻断 v0.12.46。
- 决策：**保留 v0.12.46**，不回退；生产已运行。审计直接推 main 记为流程反模式（`docs/subproject-protocol.md` §7.5），后续审计提交先走 review 分支 + gate/verify 证据，再由母侧合并。

## 9. v0.12.47 残余收口（2026-12-13 晚）

子项目发布 **v0.12.47**（tag `e34c6b3`），专门修 §8 的残余：

- `_VALUATION` 去掉 `\b`，`PE8-12`/`PE8~12`/`PB2.5-2.8`/`8-12倍` 识别为估值；
- 价格表达式命中后检查紧邻 PE/PB/市盈率/市净率前缀与“倍”后缀，
  `PE8-12元` 不再被当价格；
- 保护“远处估值 + 近处价格”：`PE低于6倍，对应股价约15元以下` 仍解析
  `≤15`、`PB<1.5或PE<8对应约14元以下` 仍解析 `≤14`、带市值/PE 注脚的
  明确价格区间仍按价格校验；
- 子项目全量 **1291 passed / 14 skipped**；母仓按 tag vendor v0.12.47，
  vendor gate **1291 passed / 14 skipped**（基线 1281→1291）；
- 生产 :8081 升级后 `verify-instance --expect 0.12.47` **PASS**、
  `m3 verify`/`daily-check` red=0；Issue `paper-trading#19` 关闭。
