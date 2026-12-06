# B3 全市场数据复核（2026-12-06）

> 创建：2026-12-06 · 数据：生产库 latest=2026-12-04 · 脚本：`scripts/b3_full_market_review.py --strict`

## 1. 按前缀覆盖

| 前缀 | 总数 | daily_close | financial | sector | K线新鲜 | stale | 无K线 | allowlist |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 000 | 413 | 413 | 413 | 413 | 411 | 0 | 2 | 2 |
| 001 | 119 | 119 | 119 | 119 | 119 | 0 | 0 | 0 |
| 002 | 921 | 921 | 921 | 919 | 918 | 1 | 2 | 3 |
| 003 | 42 | 42 | 42 | 42 | 42 | 0 | 0 | 0 |
| 300 | 937 | 937 | 937 | 937 | 936 | 0 | 1 | 1 |
| 301 | 461 | 461 | 461 | 460 | 460 | 1 | 0 | 1 |
| 302 | 1 | 1 | 1 | 1 | 1 | 0 | 0 | 0 |
| 600 | 751 | 751 | 751 | 751 | 747 | 0 | 4 | 4 |
| 601 | 225 | 225 | 225 | 224 | 223 | 0 | 2 | 2 |
| 603 | 614 | 614 | 614 | 614 | 614 | 0 | 0 | 0 |
| 605 | 113 | 113 | 113 | 112 | 112 | 0 | 1 | 1 |
| 688 | 609 | 609 | 609 | 609 | 607 | 2 | 0 | 2 |
| 920 | 321 | 321 | 321 | 320 | 320 | 0 | 1 | 1 |

结论：**daily_close / financial 每个前缀 100%；sector 320/321 BJ；K 线 13 只无 + 4 只 stale 全部在 17 只 allowlist 内，没有未知系统性缺口。**

## 2. 缺口分类

- **13 只无 K 线**：9 只退市/退市整理 + 000016/601059/601198/920305 停牌；全部进 `expected_no_kline`，不补假数据。
- **4 只 stale**：002717/301139/688121/688496，同样在 allowlist。
- **sector**：275 只 BJ 用 CNInfo `stock_profile_cninfo` 补 `sector_csrc`（274/275 成功，920305 停牌为空），不覆盖 S8/SW `sector`；全市场 sector 缺失降到 6。
- **688520**：`roe_5y_avg=NULL`，`roe_unavailable_reason` 已写明“近5年无ROE；10年均值-207.26%（负权益/亏损，ROE 不可比）”，不插值。
- **成交量**：库内为“股”（`amount/volume≈close`）；BJ 12-04 `volume` **320/320**，新浪直接写入，不做 /100。
- **2026-10**：`known_data_gaps` 已登记，报告标注“不重建”。

## 3. 历史深度（不追全量）

`backfill_progress`：

| task | status | n |
|---|---|---:|
| price_history | done | 5514 |
| qfq_anchor | done | 5513 |
| price_depth | no_data | 2911 |
| price_depth | done | 2602 |
| em_deep_gap | no_data | 388 |
| em_deep_gap | done | 751 |
| em_full_gap | done | 199 |

`price_depth no_data` 主要是上市晚/源无早段/退市，不代表当前不可交易；不追求 100% 历史深度，B3 以“当前可交易 + 可复现”为准。

## 4. 验收

- `b3_full_market_review.py --strict`：**PASS**。
- Q0：**PASS**；`financial_missing=0`、`kline_missing=13`、`stale_by_prefix={}`、`dc_missing_by_prefix={}`、`sector_null=6`。
- 板块金丝雀：**PASS**（5 板块/pipeline 12-04/screening 20/5527）。
- 源探针：**PASS**（BJ K 线/财务/指数/行业矩阵，920305 unsupported/empty 符合预期）。

## 5. 后续

- 每天 08:10 板块金丝雀、每周 08:30 源探针继续跑；allowlist 到期自动复检。
- sector 320/321（920305 停牌）已达到结构目标；若未来有 BJ 行业新源，再扩 `sector_csrc`。
- 2026-10 保持缺失；B3 不把历史深度当当前缺口。
