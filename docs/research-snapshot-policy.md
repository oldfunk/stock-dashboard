# 研究实验快照策略（Q2，2026-12-07）

> 背景：R6 要求“从 ID 可重跑、指标一致”，但 2026-12-07 审计发现 4/4 历史实验的快照校验失败：当前 snapshot 只是 manifest（表行数/日期/结构哈希），**没有不可变数据副本**；`analysis_outcome` 一变，历史实验就不可重跑。历史实验不伪造快照，标记 blocked；新实验按本策略落盘。

## 1. 目标

- 实验创建时冻结**数据副本**，而不是只记哈希；
- 从 `experiment_id` 可定位到不可变副本并重跑；
- 副本可校验、可保留、可删除，不污染生产库；
- 历史 E-H001/H-001b/E-H002/E-H002b 保持 blocked，不补假数据。

## 2. 落盘

`create_snapshot(tables, snapshot_id)`：
1. 在 `data/snapshots/` 创建 `DS-YYYYMMDD-HHMMSS.db`；
2. 用 sqlite `backup` API 把所需表复制进去（`analysis_outcome`、`daily_close`、`financial_summary`、`market_state_daily`，按实验 dataset 选择）；
3. 设只读权限；
4. manifest 记录：`snapshot_id`、文件路径、sha256、每表行数/日期/列哈希、创建时间、code_commit/config_hash；
5. 保留最近 N 份（默认 10），删除前验证不被实验引用。

## 3. 重跑

- `experiment run/sensitivity` 只读打开 `snapshot.db`，不读生产库；
- 结果写回实验表时带 `snapshot_id` 和 `snapshot_sha256`；
- 若副本 sha256 与 manifest 不一致 → `BLOCKED`，不重跑。

## 4. 验收

- 新实验 E-H003 创建后，`research_snapshot_audit --strict` 显示 `ok`；
- 从 E-H003 重跑，核心指标与首次结果一致（容差 1e-6）；
- 删除生产库变化不影响副本重跑；
- 历史 4 个实验仍显示 `missing/blocked`，不伪装通过。

## 5. 迁移

- 先做“新实验复制快照”，不改历史结果；
- 等 R6 新链跑通，再把 Q2 的“可复现”门槛写进 roadmap；
- 不在交易前夜改生产数据/实验状态。

## 6. 实现清单（2026-12-07 设计，未落地）

当前代码事实：`src/research/snapshot.py::create_snapshot` 只写 `manifest.json`（行数/日期/列哈希），`verify_snapshot` 拿生产库重算；`src/research/parquet.py` 已有 `export_snapshot` + `SnapshotReader`（Parquet + sha256），但实验 runner 没走它。下一步按顺序做，**不要半实现**：

1. `create_snapshot` 增加不可变副本：优先复用 `parquet.export_snapshot`（DuckDB 已在生产），把实验用表导出到 `data/snapshots/<id>/parquet/`；manifest 增记 `data_copy`（类型、路径、每文件 sha256、总大小）。
2. `verify_snapshot` 优先校验副本（sha256 + 行数），副本缺失才回退旧 manifest 统计；旧实验因此仍 blocked，不伪装 ok。
3. `run_experiment` / `sensitivity` 用副本读数据：把 `_load_outcomes` / `_load_close_series` / `_load_features` 的 SQL 收到一个只读仓储（`ParquetResearchRepository` 或只读 SQLite 副本），不直接读生产库；结果表带 `snapshot_id` + `snapshot_sha256`。
4. 保留策略：默认保留最近 10 份；删除前查 `research_experiment.data_snapshot_id`，被引用不删。
5. 验收：新建 E-H003 后 `research_snapshot_audit --strict` 为 ok；从 E-H003 重跑核心指标一致（1e-6）；生产库变化不影响副本；历史 4 个实验仍 blocked。

风险：`create_snapshot` 被多个测试直接调用，自动导出 Parquet 会让单测依赖 duckdb/sqlite 扩展；实现时给测试留 `copy=False` 或注入 fake exporter，避免把单测变成网络/大依赖测试。
