# Stock Dashboard — 迭代进程账（索引）

> 真相源已按月拆分。**开工只读本索引 + 最新月账本 + `docs/handoff.md` + `docs/architecture.md`**；
> 更早月份按需查阅。每次迭代追加到当前月账本（新月份时新建文件并在本索引补一行）。

## 最新月账本

- [2026-12](iteration-log/2026-12.md)（当前，必读）

## 历史月份

- [2026-11](iteration-log/2026-11.md)
- [2026-10](iteration-log/2026-10.md)
- [2026-09](iteration-log/2026-09.md)
- [2026-08](iteration-log/2026-08.md)

## 序言与历史约定

- [preface](iteration-log/preface.md)：2026-09 的项目定位、目标框架、旧 backlog 与工程约定（历史保留，当前事实以 handoff 为准）

## 阅读与体量约定

- 必读总量（本索引 + 最新月账本 + handoff + architecture）预算 ≤120KB，handoff ≤100 行；
  检查脚本：`python scripts/check_context_budget.py`。
- 不再把全部历史条目塞回本文件；历史查询用上面的月链接。
