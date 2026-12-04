# v0.12.14 发布说明：复权回测关闭公司行为重复派发

> 发布：2026-12-04。**正确性补丁**：rqalpha 默认会按 bundle 派发现金分红/
> 拆股；但回测喂的是**前复权 bars**（母库 qfq），复权价已经把分红折进价格。
> 两者叠加就是双重计算。本版在复权 bars 下关闭框架公司行为派发。

## 问题

v0.12.12 把默认回测切到 rqalpha 后，6 个月 parity 出现 NAV 差（最早记录
256 元，复跑 931 元累计）。逐日拆账后定位：

| 除息日 | 标的 | 持仓 | 每股分红 | 多出权益 |
|---|---|---|---|---|
| 2026-07-17 | 600900 | 300 | 0.79 | **237.00** |
| 2026-08-27 | 000651 | 200 | 2.00 | **400.00** |
| 2026-09-10 | 601318 | 300 | 0.98 | **294.00** |

三次合计 931 元，与 rqalpha 权益曲线在除息日的跳变逐分吻合。
**不是“rqalpha 更完整”，是复权价上又派了一次现金分红。**

## 修复

- `RqBacktester` 新增 `corp_actions` 开关：
  - `None`（默认）：按 bars 的 `adjust` 自动判断；
  - 复权 bars（`qfq`/`hfq`/未标注）→ 关闭 rqalpha 的
    `DataProxy.get_dividend` / `get_split`；
  - 原始 bars（`adjust=raw`）→ 保留派发，与真实持仓口径一致。
- `BarSource` 给母库 bars 补 `adjust` 标签（母库契约 qfq/hfq），
  避免默认路径把复权价误判成未复权；
- 回测关闭 `sys_simulation.inactive_limit`：母库/停牌日 volume 可能为 0，
  legacy 不看 volume；保留会在“无成交量”日静默撤单，造成假 parity 差异。
  **只影响回测适配器，不影响 `rq tick` 实盘/纸盘撮合。**
- `tools/rq_backtest_parity.py` / `tools/rq_shadow.py`：rqalpha 日志重定向到
  stderr，`--json` 输出不再被 `system_log` 污染。

## 证据（2026-12-04 凌晨，生产数据）

- **6 个月（2026-06-01..11-28，10 标的）**：
  - 41 笔 vs 41 笔；价格差 0；费用 **280.45 = 280.45**；
  - 期末权益 **105817.55 = 105817.55**（差 0.00）；
  - 日 NAV 最大差 **0.02**（容差 131）。
- **3 个月（2026-09-01..11-28，10 标的）**：
  - 15 笔 vs 15 笔；价格差 0；费用 95.07 = 95.07；
  - 期末权益 102504.93 = 102504.93；NAV 差 0.01。
- **P4 影子**：11-27/11-30/12-01/12-02/12-03 用 v0.12.14 代码重跑，
  门禁 **5/5**，`only_legacy=0`、`only_rqalpha=0`、NAV 差 0.02。
- **生产路径**（`bridge.get_bars` + `rq_client` worker，主 venv 无 rqalpha）：
  6 个月 36/36 笔、费用一致、期末差 0.01、NAV 0.01。
- 全量测试：**1146 passed / 13 skipped**。

## 发布结果（2026-12-04）

- tag：`v0.12.14`（commit `b3172b7`）
- Release：https://github.com/oldfunk/paper-trading/releases/tag/v0.12.14
- `:8080` 已部署 `0.12.14`，`engine.backtest_engine: rqalpha`；
- `release-gate` GO；`ops check` 0 红 / 1 黄（qfq）；
- `engine backtest` / `engine optimize` / `strategy research` / 面板回测
  均经 worker 实测返回；
- `:8081` 仍 v0.12.8，已在母项目 issue #13 请求 vendor **v0.12.14**；
- 12-04 09:35 已排定开盘执行验证（计划 #36 / #28）。

## 12-04 开盘验证（09:35）

- **:8080 计划 #36 `done`**：BUY 400 `002192` @44.74，费 5.18，
  09:32:04 落账（fill #50）；意图 `executed`；`rq tick` 09:32 跳成功、
  随后 `idle`；`ops check` 0 红/1 黄（qfq）；`m3 daily-check` 0 红/1 黄
  （NAV 收盘前未写，预期）。
- **:8081 计划 #28 `done`**：BUY 100 `002215` @6.69（计划 6.68，开盘滑点），
  费 5.01，09:31:28 成交；basis `screening.ai_trade_strategy.*` 通过。
- **:8081 v0.12.8 的两个红是旧版假红**：
  - `quote` 在 15:00 前拿 12-04 判落后（v0.12.11 修）；
  - `m3 heartbeat engine` 在 `engine.enabled=false` 时仍要求心跳
    （v0.12.14 已 skip）。
  用 v0.12.14 只读跑 :8081 数据：`ops check` 0 红（qfq/intraday 黄）、
  `m3` 0 红（nav 黄）。vendor v0.12.14 后应转绿。
- 结论：**执行链正常，无新补丁需求**；:8081 等 vendor。

## 回滚

```yaml
engine:
  backtest_engine: legacy
```

`corp_actions` 也可单独强制：`RqBacktester(..., corp_actions=True/False)`；
生产默认不需要改。原始 bars 回测仍会自动保留分红派发。

## 边界

- 复权 bars 的“总收益”假设是**分红再投资**；与 legacy 一致（legacy 直接
  用 qfq 价格，不派现金）。如果将来要模拟“现金分红不再投资”，应改用
  原始 bars + 框架派发，而不是在复权 bars 上叠加。
- 12-04 09:30 仍是 12-02/03 指纹停摆后的首个真实执行跳，需继续验证。
- :8081 仍待母项目 vendor 最新版本。
