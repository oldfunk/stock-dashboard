# rqalpha 回测 parity（G1 / M1 架构缺口）

> 状态：**待执行**（2026-11-28 立项）。
> 目标：回答“rqalpha 能不能接管日线回测”，不是先改生产。
> 未完成前，不把 M1 称为“回测已换框架”；也不进入 G2 撮合代码。

## 1. 背景事实

- 路线图 §5 的原目标：rqalpha 接管日线回测，与旧 Backtester 做 parity。
- 现状（2026-11-28，代码事实）：
  - 实盘/模拟执行：rqalpha 队列模式（`engine --once` 入队 → `rq tick` 消费）；
  - 回测/参数网格/研究：仍是自研 `paper_trading/engine/backtest.py::Backtester`；
  - `strategy compare`、`strategy research`、`engine optimize/walkforward` 都走自研回测。
- 结论：**执行换了框架，回测没有**。这是一个显式架构缺口，不是测试数量能覆盖的。

## 2. 范围

### 做

- 同一份**冻结日线快照**（含 `bars_hash`/`days_hash`）；
- 同一套规则（`engine/rules.py` 的 Intent 语义）、费用（佣金/印花税/过户费）、
  滑点、T+1、涨跌停、最低手续费；
- 旧 `Backtester` vs rqalpha 回测入口，逐笔与汇总对照；
- 输出差异表 + 容差 + 是否可替换的书面结论。

### 不做

- 不接券商实盘、不做 tick/HFT；
- 不在 parity 未通过时改生产默认回测入口；
- 不把“收益差不多”当作 parity（必须看成交/费用/现金/持仓）。

## 3. 方法

1. **冻结数据**：选 3 个标的 × 2 个窗口（如 60/120 交易日），保存
   `bars_by_sym`、交易日列表、`data_fingerprint`；
2. **同一配置**：规则集、初始资金、费率、滑点、风控参数完全相同；
3. **旧引擎**：`Backtester(...).run(...)`；
4. **新引擎**：rqalpha `run_func` + 本地数据适配（复用/扩展现有
   `integration/rq_engine` 的 data provider，不写第二套行情读取）；
5. **逐笔对照**：
   - 成交日期/标的/方向/数量/价格；
   - 佣金/印花税/过户费；
   - 期末现金/持仓/NAV；
   - 收益、回撤、换手、成交笔数；
6. **差异归因**：每一笔不一致必须归因到以下之一：
   - 撮合时点（T+1 开盘/收盘）；
   - 价格口径（qfq/raw/滑点）；
   - 费用/最低佣金；
   - 涨跌停/停牌/一字板；
   - 规则语义（once/方向/仓位）；
   - 无法归因 ⇒ **不允许拍板替换**。

## 4. 容差（先写死，后按证据调整）

| 项 | 初版容差 | 说明 |
|---|---|---|
| 成交笔数 | 0 笔差异，或每笔书面归因 | 不接受“差不多” |
| 单笔成交价 | ≤ 0.01 元或 0.1% | 取更严 |
| 费用 | 分位一致（±0.01 元） | 最低佣金/印花税/过户费逐项 |
| 期末现金 | ±0.01 元 | 钱类 |
| 期末持仓 | 股数完全一致 | 钱类 |
| 总收益/回撤 | 差异需由逐笔差异解释 | 不设“收益容差”掩盖 |

## 5. 交付物

- 本文件填上“数据/窗口/命令/差异表/归因/结论”；
- parity 脚本或测试（可放 `tools/` 或 `tests/parity/`，不联网）；
- `docs/development-plan-20261128.md` G1 状态更新；
- `docs/WORKER.md` 交付证据；
- 若替换：开关、默认值、回滚步骤、CI 门禁；
- 若保留：`docs/founding-mandate.md` 增补显式例外（为什么 L1 回测继续自研）。

## 5.1 2026-11-30 首轮探针（G1-1）

工具：`tools/rqalpha_backtest_probe.py`（隔离脚本，不接生产）。

```bash
cd /home/nec/paper-trading
PYTHONPATH=/home/nec/paper-trading \
/home/nec/venvs/rq-engine/bin/python /tmp/rqalpha_backtest_probe.py \
  --symbol 000858 --start 2026-11-03 --end 2026-11-27 \
  --db data.db --bundle /home/nec/.rqalpha/bundle --json
```

结果（rqalpha 6.4.2 / PaperDataSource + RawDayBarStore）：

- 多日事件正常：19 个交易日 BEFORE_TRADING/AUCTION/BAR/AFTER_TRADING/SETTLEMENT 各 19 次；
- 策略首根下单产生了成交：000858.XSHE 100 股 @75.55，佣金 5.00，过户费 0.07555；
- 75.55 是 2026-11-03 收盘价（本地日线 11-03 close=75.55，11-04 open=75.54）；
- 即：`matching_type=next_bar` 在该路径下仍表现为**当根收盘成交**，与自研
  `Backtester` 的“T 收盘信号 → T+1 开盘成交”不同口径。

**结论（G1-1 部分完成）**：数据适配 + 多日回放可行；但撮合时点尚未对齐。
直接原因（rqalpha 6.4.2 源码事实）：

- `rqalpha/mod/rqalpha_mod_sys_simulation/mod.py:59-62`：
  **`frequency == '1d'` 时 `next_bar` 会被强制改成 `current_bar`**，
  即日线回测只能在当根收盘成交；
- 自研 `Backtester` 是“T 收盘信号 → T+1 开盘成交”，两者不是同一语义。

下一步 G1-2 必须先解决/记录：
1. 是否接受“日线回测改为当根收盘”的语义变化（大概率不可接受，会改变收益/回撤）；
2. 或在 rqalpha 策略层用 `before_trading`/下一交易日下单模拟 T+1 开盘；
3. 或改走 rqalpha 分钟回测（需要分钟数据覆盖）；
4. 若都不行，G1-3 必须书面决定“保留自研回测”的立项偏差例外，不能默认。

## 5.2 2026-12-01 T+1 开盘探针（G1-2）

工具：`tools/rqalpha_t1_probe.py`（隔离脚本，不接生产）。

**做法（不改 rqalpha 的 `matching_type`）**：策略层把 `handle_bar` 的下单
延后到下一交易日 `open_auction`：

- `handle_bar` 只记录信号（信号日/收盘价），不下单；
- 下一交易日 `open_auction` 里调用 `order_shares`；
- rqalpha 把该单放进 `_open_auction_orders`，BAR 事件用
  `open_auction=True` 撮合，成交价取 `get_open_auction_bar().open`
  （`BaseDataSource.get_open_auction_bar` 默认回落到日线 `open`）。

```bash
cd /tmp/pt-g1   # 或任意 G1 分支 checkout（不接生产）
/home/nec/venvs/rq-engine/bin/python tools/rqalpha_t1_probe.py \
  --symbol 000858 --start 2026-11-03 --end 2026-11-27 \
  --db /home/nec/paper-trading/data.db \
  --bundle /home/nec/.rqalpha/bundle --mode defer --json
```

实测结果（rqalpha 6.4.2 / 本地日线）：

| mode | 信号日 / close | 下单日 | 成交时间 / 价格 | T+1 开盘？ |
|---|---|---|---|---|
| `defer` | 2026-11-03 / 75.55 | 2026-11-04 | 2026-11-04 00:00 / **75.54** | ✅ |
| `immediate`（对照） | 2026-11-03 / 75.55 | 2026-11-03 | 2026-11-03 15:00 / 75.55 | ❌（当根收盘） |

`defer` 的 checks 全为 true：`trade_day_is_order_day`、
`order_day_after_signal`、`fill_near_auction_open`（75.54 = 11-04 开盘价，
买入无额外滑点；佣金 5.00、过户费 0.07554 与 G1-1 一致）。

**结论（G1-2 完成）**：日线 T+1 开盘**不需要**给 rqalpha 打补丁，也不需要
分钟回测；策略层 wrapper（信号日只记录，下一交易日 `open_auction` 下单）
即可复现自研 `Backtester` 的“T 收盘信号 → T+1 开盘成交”。

G1-3 仍需书面拍板并补边界用例：

1. 开盘涨停/跌停/停牌时 `open_auction` 的拒单/部分成交是否与自研撮合一致；
2. 最后交易日信号没有下一日时，pending 必须丢弃（不得顺延到窗口外）；
3. 组合级信号（多标的同日调仓）的卖→买顺序与现金约束；
4. 通过后再决定“替换 / 保留自研”，未拍板前 G1 分支不合并、不部署。

## 5.3 2026-12-01 P1：单标的引擎 parity（7/7 通过）

工具：`tools/rq_backtest_parity.py`（`--source raw`，自研与 rqalpha 用同一份
raw 日线，隔离数据口径差异）。

```bash
cd /tmp/pt-g1
/home/nec/venvs/rq-engine/bin/python tools/rq_backtest_parity.py \
  --symbols 600036,601899,000792,603979,000848,002648,603998 \
  --start 2026-09-01 --end 2026-11-28 \
  --db /home/nec/paper-trading/data.db \
  --bundle /home/nec/.rqalpha/bundle --source raw --json
```

结果（MA5/20，58 个交易日）：

| 标的 | 成交笔数（旧/新） | 期末权益差 | 价格差 | 判定 |
|---|---|---|---|---|
| 600036 | 1 / 1 | 2.00 | 0.01 | 通过 |
| 601899 | 2 / 2 | 6.00 | 0.01 | 通过 |
| 000792 | 2 / 2 | 8.00 | 0.01 | 通过 |
| 603979 | 0 / 0 | 0 | 0 | 通过 |
| 000848 | 4 / 4 | 45.99 | 0.01×4 | 通过（滑点累积容差 46） |
| 002648 | 0 / 0 | 0 | 0 | 通过 |
| 603998 | 7 / 7 | 62.99 | 0.01×7 | 通过 |

判定口径：
- 成交的 **日期/方向/股数完全一致**；
- 价格差 ≤0.01：rqalpha 集合竞价成交价=open，**不叠加**固定滑点；自研在
  open 上 ±0.01；
- 日 NAV 差 ≤ `max(1 元, 0.01% × 初始资金, 总成交股数 × 0.01)`；
- 费用逐笔一致（差异 ≤0.01）。

## 5.4 2026-12-01 P2：组合 parity（通过）

同一工具加 `--symbols`，5 标的组合、初始资金 35,000（现金约束）：

- 旧/新均 10 笔，`only_legacy=0`、`only_rqalpha=0`；
- 期末权益 33,361.81 vs 33,436.80，差 74.99 ≤ 滑点容差 75；
- 跳单原因一致（空仓/T+1），费用一致。

组合边界仍待补：涨跌停/停牌/公司行为/多规则同日卖出优先。当前结论是
**撮合、费用、T+1、现金约束在同一数据上可对齐**。

## 5.5 2026-12-01 P3：优化/网格 parity（通过）

`grid_search(..., engine="rqalpha")` 已接线（`optimize.py` P3）。同一份 raw
数据、`ma_cross` 网格、2 标的、top5：

| 排名 | 旧（legacy） | 新（rqalpha） | 收益差 |
|---|---|---|---|
| 1 | 5-20 600036 | 5-20 600036 | +0.01pp |
| 2 | 20-30 600036 | 20-30 600036 | 0 |
| 3 | 10-20 600036 | 10-20 600036 | +0.01pp |
| 4 | 5-30 601899 | 5-30 601899 | +0.01pp |
| 5 | 5-20 601899 | 5-20 601899 | +0.02pp |

**排序与参数完全一致**；收益差来自 0.01 滑点，不改变结论。

## 5.6 已知数据口径差异（P2 待办）

`603998` 在 2026-11-11 有一处 >0.01 的价格差：

- 本地 `daily_bars`（qfq）11-11 open=10.10，close=10.01；
- `daily_bars_raw` 11-11 open=10.20，close=10.11；
- 自研 qfq 引擎买 10.11（10.10+0.01），rqalpha raw 买 10.20，差 0.09。

这不是撮合差异，是**复权数据源差异**（本地 qfq vs bundle/raw）。P1/P2 的
引擎 parity 用 `--source raw` 隔离了它；P3 之前必须决定回测统一用哪套
复权序列，并把这个差异纳入 `data qfq-check`/快照。

## 5.7 2026-12-04 v0.12.14：复权 bars 分红双重计算修复（通过）

6 个月（2026-06-01..11-28，10 标的，qfq/母库同源）最初出现 NAV 差 256
（复跑累计 931）。逐日拆账后确认不是撮合差异，而是 rqalpha 在**前复权
bars** 上又按 bundle 派发了一次现金分红：

| 除息日 | 标的 | 持仓 | 每股分红 | 权益跳变 |
|---|---|---|---|---|
| 2026-07-17 | 600900 | 300 | 0.79 | +237.00 |
| 2026-08-27 | 000651 | 200 | 2.00 | +400.00 |
| 2026-09-10 | 601318 | 300 | 0.98 | +294.00 |

v0.12.14 在复权 bars（qfq/hfq）下关闭 `DataProxy.get_dividend/get_split`，
raw bars 保留派发；同时关闭回测 `inactive_limit`（母库 volume=0 会假撤单）。
修复后：

- 6 个月：**41/41 笔**，价格差 0，费用 **280.45=280.45**，
  期末权益 **105817.55=105817.55**，日 NAV 最大差 **0.02**；
- 3 个月：**15/15 笔**，价格差 0，费用 95.07=95.07，
  期末权益 102504.93=102504.93，NAV 差 0.01；
- 生产路径（`bridge.get_bars` + `rq_client` worker）：36/36 笔，
  费用一致，期末差 0.01，NAV 0.01。

结论：**复权序列上不再重复派发公司行为；未解释差异 = 0。**

## 5.8 2026-12-06 v0.12.24：日内规则 parity（通过）

P2/P3 最后一块 `frequency=1m` 日内路径补齐：rqalpha 用 1m 会话，
`_on_minute_bar` 只在**新源 bar**（5 分钟库）上判一次，成交价 = 该 bar
close ±0.01；日线规则在 `AFTER_TRADING` 判定、次日 `OPEN_AUCTION` 执行。

验证数据：生产库 `data.db`，2026-11-27..12-04（6 个交易日），4 标的
（002192/000333/600036/002709），费用/滑点同 config。

| 场景 | 成交 | 价格差 | 费用 | 期末权益 | 日 NAV 最大差 |
|---|---|---:|---:|---:|---:|
| `minute_ma_cross`（2/5） | 17/17 | 0 | 112.52=112.52 | 101990.47=101990.48 | 0.01 |
| `vwap_dev`（0.3%/5 根） | 16/16 | 0 | 115.56=115.56 | 101665.45=101665.44 | 0.01 |
| 日线 buy + `intraday_pullback` 卖 | 7/7 | 0 | 48.93=48.93 | 99865.07=99865.07 | 0 |
| 日线 `ma_cross` + 日内 `minute_ma` 混合 | 13/13 | 0 | 83.58=83.59 | 101395.41=101395.41 | 0.01 |

网格/前向：
- `grid_search`（同一 6 天）：`minute_ma` 与 `vwap_dev` 的 top5 参数、收益、
  成交数与 legacy **完全一致**；
- `walk_forward`：生产分钟库当前只有 15 天（<20 天门槛），改用 25 个真实
  交易日构造的分钟快照验证，`minute_ma` / `vwap_dev` 的
  `in_best_oos_params / in_best_oos_excess_pct / n_tested / n_oos_positive /
  overfit_gap_pct` 与 legacy **完全一致**；生产分钟积累到 20 天后可直接补跑。

边界：日线估值统一按调用方日线序列（legacy `px_last` 同口径），避免
qfq 日线 + raw 分钟造成 NAV 假差；qfq/raw 本身的差异仍按 5.6 用
`--source raw` 隔离。

## 6. 决策模板（G1-3）

```text
结论：替换 / 保留（二选一）
依据：差异表 + 归因 + 容差
风险：
回滚：
生效版本：
```

**未填此模板 = G1 未完成。**
