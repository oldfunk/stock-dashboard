# v0.12.24 发布说明：引擎迁移补齐日内规则（rqalpha 1m）

> 发布：2026-12-06。P2/P3 最后一块缺口——**日内规则/日内网格的 rqalpha 路径**
> 已补齐。引擎迁移 P0–P6 全部完成，不再保留“日内规则只能走 legacy”的待办。
> 默认行为不变：`engine.backtest_engine=rqalpha`；`legacy` 仍是一键回滚。

## 变更

- `engine/rq_backtest.py`
  - `frequency=1m`：按 5 分钟源 bar 逐根判定 `vwap_dev` /
    `intraday_pullback` / `minute_ma_cross`，成交价=该 bar close ± 固定滑点；
  - 日线规则在 `AFTER_TRADING` 判定、次日 `OPEN_AUCTION` 执行（与 legacy 的
    T 收盘→T+1 开盘同口径），支持日线+日内混合规则；
  - 估值按调用方日线序列盯市（legacy `px_last` 同口径），避免 qfq 日线 +
    raw 分钟造成 NAV 假差；`intraday_days`、分钟指纹正常输出；
  - 日内规则无分钟线时写 skipped，不静默。
- `integration/rq_engine/store.py`
  - `RawMinuteBarStore.first_date()`：`available_data_range` 撑开回测区间；
  - 回测可传内存分钟线（`minute_bars_override`），不依赖 data.db 落盘。
- `integration/rq_engine/data_source.py`
  - 日内模式可传 `day_store`：1d 查询用调用方日线，1m 仍用分钟 bar。
- `engine/optimize.py` / `rq_client.py` / `rq_worker.py`
  - `minutes_by_day` 贯通 backtest / optimize / walkforward / worker；
  - 删除“rqalpha 只支持日线”的两处 fail-closed。
- `cli.py` / `dashboard.py` / `strategy/research.py`
  - 日内回测/网格/研究统一路由到 rqalpha，不再提示切 legacy。
- `engine/backtest.py`
  - 修复 legacy 日内费用被最终覆盖为 0 的报告 bug（`total_fees` 含日内费用）。
- `tools/rq_backtest_parity.py`
  - 新增 `--intraday`，可直接对照日内规则。

## 验收

- 全量本地测试：**1184 passed / 13 skipped**；
- 生产库真实分钟线 parity（2026-11-27..12-04，4 标的）：

| 场景 | 成交 | 价格差 | 费用 | 期末权益 | NAV 差 |
|---|---|---:|---:|---:|---:|
| minute_ma | 17/17 | 0 | 112.52=112.52 | 101990.47=101990.48 | 0.01 |
| vwap_dev | 16/16 | 0 | 115.56=115.56 | 101665.45=101665.44 | 0.01 |
| pullback+日线买 | 7/7 | 0 | 48.93=48.93 | 99865.07=99865.07 | 0 |
| 日线+日内混合 | 13/13 | 0 | 83.58=83.59 | 101395.41=101395.41 | 0.01 |

- `grid_search` 日内网格 top5 参数/收益/成交数与 legacy 完全一致；
- 生产路径（主 venv → rq-engine worker）分钟回测通过，指纹含
  `minutes_hash`、`matching=open_auction+minute`；
- 冒烟：CLI rqalpha vs legacy 同一规则 4 笔，费用 29.00 vs 29.01、期末差 0.01。

## 部署

> 部署时若在非交易日跑 gate，需先升 **v0.12.25**（m3 非交易日不再假红 NAV）；
> 交易日可直接按下面步骤。

```sh
cd /home/nec/paper-trading
git pull --ff-only
systemctl restart paper-trading-dashboard
bash deploy/release-gate.sh --root /home/nec/paper-trading
bash deploy/verify-instance.sh --root /home/nec/paper-trading \
  --port 8080 --expect 0.12.24
```

## 边界 / 回滚

- 日内规则仍需要分钟线；没有分钟线时明确 skipped，不假装跑过；
- `walk_forward` 生产分钟库存量当前 15 天（<20 天门槛），已用 25 个真实交易日
  构造的分钟快照验证样本内外指标与 legacy 完全一致；积累到 20 天后可直接补跑；
- qfq/raw 数据源差异仍按 `--source raw` 隔离（见 parity 文档 5.6）；
- 回滚：`engine.backtest_engine=legacy`；实盘 executor 不受本版影响。
