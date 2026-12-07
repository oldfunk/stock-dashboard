# v0.12.35 发布说明：G3-2 多基准 + 风格暴露

> 发布：2026-12-08 凌晨。日/周报补齐基准与暴露口径，全部只读、缺数据显式
> `available=false`，不填 0。

## 多基准

- 新增 `BENCHMARK_CODES = (sh000300, sh000905, sh000922)`：沪深300 / 中证500 /
  中证红利；
- 报告新增 `benchmarks` 三个基准并列（各自可用性独立）；
- 原 `benchmark` / `excess_return` **保持不动**，面板与既有消费方零变化。

## 风格暴露（`style_exposure`）

- 新增 `mother.style_snapshot(codes)`：只读母库
  `stock_snapshot(code, market_cap, pe_ttm, pe, pb, snapshot_date)`；
- 按持仓市值分桶并给权重：
  - 规模：大盘 ≥200 亿 / 中盘 50–200 亿 / 小盘 <50 亿；
  - 估值：`pe_ttm` 优先、`pe` 回退；价值 <15 / 均衡 15–35 / 成长 >35 /
    亏损 PE≤0；
- 空值/无行一律归“未知”，并给 `size_known`/`valuation_known`；
- 母库不可用时 `available=false` + `reason`，不回退、不猜；
- 动量暴露暂不做：母库无稳定动量字段，等提供后再扩（文档已标注）。

## 验收

- 新增 3 项测试（分桶/未知、不可用、桶边界）；
- 全量 **1214 passed / 13 skipped**；
- 报告为只读接口：不写账本、不改状态、不调用 LLM。

## 边界

- `market_cap` 单位以母库 `stock_snapshot` 为准（当前为亿元）；
- 行业暴露沿用 `sector_attribution`（v0.12.31 起）；
- 回滚：新字段可忽略，无配置/数据迁移。
