# Q1 数据可信验收（2026-12-07）

> 创建：2026-12-07 · 范围：Q1（2026-12-01–12-19）· 数据：生产库 · 结论：**通过（含已归类缺口）**

## 1. 验收项

| 验收项 | 目标 | 实测 | 结论 |
|---|---|---|---|
| A2 三日 freshness | ≥0.8、持仓不 stale | #29 1.0 / #28 1.0 / #27 0.8667，holdings_stale={} | PASS |
| F1 五日 | 可解释，不静默 | 12-04/03/02/01 ok；11-30 degraded（历史 text_failed） | PASS（1 历史 WARN） |
| B1 服务/端口/cron | active、200、14 条 | 两项服务 active，三端口 200，cron 14 条 | PASS |
| daily_close | 近 60 日 ≥99.5% | 表 2026-10-30 建立；26 日 **99.66%** | PASS（建表前不计） |
| K 线 | 无未知系统性缺口 | 920xxx 320/321；13 无 + 4 stale 全在 allowlist | PASS |
| 财务 | 全市场 summary | 5527/5527，缺 0 | PASS |
| 行业 | BJ ≥95% | BJ 320/321；全市场 NULL 6 | PASS |
| 2026-10 | 可解释缺口 | `known_data_gaps` 已登记“不重建” | PASS |
| B3 | 报告 + 阈值 | `b3_full_market_review.py --strict` PASS | PASS |

## 2. 已归类缺口（不伪造、不阻塞）

- daily_close 建表前（2026-10-30 之前）不参与 60 日覆盖率；报告已按建表日统计，避免假红。
- 建表后 3 天低于 5527：10-30 5126、11-10 5447、11-12 5520；合计覆盖率仍 99.66%，属首日铺设/源延迟，未重建。
- 13 只无 K 线 + 4 只 stale：退市/停牌，`expected_no_kline` **17 只** allowlist。
- 920305 停牌：无 K 线/行业；CNInfo 也为空。
- 688520：`roe_5y_avg=NULL`，原因“负权益/ROE 不可比”。
- 行业剩余 6 只 NULL：5 只退市/停牌 + 920305；CNInfo 无数据，不插值。
- 2026-10 分析缺口：无原始文本、非 PIT，不重建。

## 3. G1 门（Q1 → Q2）

- 数据覆盖 ≥99%：**99.66%**；
- A2 3 日：1.0 / 1.0 / 0.8667；
- 未知系统性缺口：0（全部有 allowlist/known-gap 证据）。

**G1 PASS。Q2（12/08 起）可进入，同时保留 allowlist 到期复检与运维探针。**

## 4. 证据命令

```bash
cd /home/nec/stock-dashboard
.venv/bin/python scripts/q0_acceptance.py
.venv/bin/python scripts/b3_full_market_review.py --strict
.venv/bin/python scripts/preflight_trading_day.py --date 2026-12-07 --strict
.venv/bin/python scripts/data_quality_report.py --days 60
```
