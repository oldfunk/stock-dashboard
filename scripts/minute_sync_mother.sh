#!/usr/bin/env bash
# 母侧纸盘（:8081）盘中分钟线采集（2026-12-01）
# 只取当前持仓，写入 paper_trading/data.db，供 /api/intraday 与实时估值使用。
# engine/trade 不参与；失败只记日志，不影响主站。
set -uo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PT="$ROOT/paper_trading"
PY="${PAPER_PY:-$ROOT/.venv/bin/python}"
cd "$PT" || exit 1
mkdir -p logs
# 2026-12-07 修复：`--symbols` 是 nargs="*"，group_concat 默认逗号会把
# 多只持仓拼成一个伪代码 "000848,002215"（symbols=1、永远取不到 bar）。
# 用空格分隔，未加引号的 $syms 才会拆成多个参数。
syms="$(sqlite3 paper_account.db \
  'select group_concat(symbol, char(32)) from positions where total_volume>0' 2>/dev/null)"
[ -n "$syms" ] || exit 0
exec "$PY" -m paper_trading.cli minute sync --intraday \
  --symbols $syms --json >> logs/minute.log 2>&1
