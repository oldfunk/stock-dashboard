# 数据源运维与金丝雀（2026-12-05）

> 创建：2026-12-05 · 目的：避免再用单样本/单市场推出永久能力边界；把“报告里的数字”升级成可执行门禁与定期探针。

## 1. 分层

| 层 | 作用 | 落点 |
|---|---|---|
| L1 回归门禁 | 代码/测试回归 | `scripts/gate.sh` |
| L2 覆盖不变量 | 按前缀/板块检查系统性缺口 | `scripts/q0_acceptance.py` |
| L3 源能力探针 | 多市场、多代码探测数据源能力 | `scripts/ops_source_probe.py` |
| L4 板块金丝雀 | 每个板块一只样本走数据链路 | `scripts/ops_board_canary.py` |
| L5 变更复盘 | 源能力变化/失败趋势/白名单 | 本文件 + iteration-log |

## 2. Q0 前缀级不变量

- K 线 stale >30 日：某前缀 ≥10 只 → **FAIL**；单只停牌/退市允许。
- `financial_summary` 缺失：某前缀 ≥10 只 → **FAIL**。
- `daily_close` 最近交易日缺失：某前缀 ≥10 只 → **FAIL**。
- `sector` NULL：某前缀 ≥10 只 → **WARN**（当前源覆盖缺口，不插值）。
- 输出 `stale_by_prefix` / `fin_missing_by_prefix` / `dc_missing_by_prefix` / `sector_null_by_prefix`，便于定位。

## 3. 源能力矩阵探针

```bash
python scripts/ops_source_probe.py            # 人类可读
python scripts/ops_source_probe.py --json     # 机器可读
python scripts/ops_source_probe.py --strict   # 预期 ok 失败则 exit 1
```

- 样本：SH 600519、SZ 000001、GEM 300750、STAR 688981、BJ 920156、BJ 停牌 920305。
- 探测：东财/腾讯/新浪日 K、同花顺财务摘要、沪深300/中证红利指数（东财/腾讯/新浪）。
- 判定：
  - `ok`：有数据；
  - `unsupported`：单只结构性空壳（如 920305 停牌）；
  - `empty`/`error`：上游空/失败；
  - `variable`：本机网络不稳定（东财 push2his）不据此判全市场。
- `EXPECTED` 明确 920156 新浪必须 ok、920305 新浪必须 unsupported；如果 920305 变成 ok，会 WARN“能力改善，需复评”，不会继续套旧结论。
- **只看行数不够**：探针同时比较末根日期与最近交易日；`index_sina/sh000922` 实测只到 2019-01-30，必须标 `stale`，不能因为“有 5 行”判 ok。
- **akshare 空壳**：`akshare.utils.demjson.JSONDecodeError` 不是标准 `json.JSONDecodeError`，也要按单只空壳处理；探针首次跑就抓到了这个漏判（920305 显示 error 而非 unsupported），已修。
- 2026-12-05 实测矩阵：东财全部断连（variable）；腾讯 600519/000001/300750/688981 ok、BJ unsupported；新浪 4 只沪深 ok、920156 ok、920305 unsupported；THS 财务 6/6 ok；指数腾讯 12-04 ok，新浪 sh000300 ok、sh000922 stale(2019)。

## 4. 板块金丝雀

```bash
python scripts/ops_board_canary.py
python scripts/ops_board_canary.py --json
python scripts/ops_board_canary.py --strict
```

每个板块一只样本：SH 600519、SZ 000001、GEM 300750、STAR 688981、BJ 920156。

检查：
- `stock_snapshot` 存在；
- 最近交易日 `daily_close` 有值；
- `kline_daily` 末根 ≤30 日（否则 WARN）；
- `financial_summary` 存在；
- `sector` 非空（否则 WARN）；
- 最近一轮 `run_log` completed、screening=20、`daily_close` 覆盖 ≥98%。

## 5. 开盘前预检

```bash
python scripts/preflight_trading_day.py --date 2026-12-07
python scripts/preflight_trading_day.py --strict
```

检查：目标日是否交易日、纸盘日历是否覆盖、pending plan 是否存在、plan `asof` 是否等于最近 `daily_close`、卖出量 ≤ 可用持仓、买入 100 股整数倍、现金/未终态订单、纸盘 health、三端口、两项服务、cron 16 条。只读，不下单。

## 6. 调度

`scripts/install_mother_agent_cron.sh` 由 11 条增为 **16 条**：

- `10 8 * * 1-5`：板块金丝雀 → `logs/ops_canary.log`
- `20 8 * * 1-5`：开盘前预检（计划/持仓/服务/cron）→ `logs/preflight.log`
- `30 8 * * 6`：源能力探针 → `logs/ops_probe.log`
- `15 21 * * *`：母库 SQLite 备份 + integrity + 保留 14 份 → `logs/backup_mother.log`（实测 3.6G/份，磁盘 350G 可用）
- `30 21 * * 5`：每周研究归因 + 漂移检测（上一期结束后 → 最新 NAV 日，fail-closed）→ `logs/research_attrib.log`

改 crontab 后必须跑 `bash scripts/install_mother_agent_cron.sh --check`。

## 7. 2026-12-05 基线

- 北交所 K 线：920xxx 320/321 到 12-04；`920305` 停牌无 K 线。
- 财务：`financial_summary` 5527/5527；688520 `roe_5y_avg` 空值保留（负 ROE）。
- 行业：`sector` NULL 280，其中 275 BJ；新浪 S8 覆盖 74 BJ、申万 0 BJ、东财/雪球不可用；WARN 不插值。
- 4 只非 BJ stale：002717/301139/688121/688496，均停牌/退市整理。
- 2026-12-05 生产实测：源探针 `--strict` **PASS**（920305 unsupported、`index_sina/sh000922` stale 到 2019、`index_tx/sh000922` 12-04）；板块金丝雀 `--strict` **PASS**（5 板块/pipeline 12-04/screening 20/5527）；cron 15 条（备份 `~/crontab-backup-20261205-212901.txt`）；Q0 `dc_missing_by_prefix={}`。2026-12-07 增至 **16 条**（加周五研究归因）。
