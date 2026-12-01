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
syms="$(sqlite3 paper_account.db \
  'select group_concat(symbol) from positions where total_volume>0' 2>/dev/null)"
[ -n "$syms" ] || exit 0
exec "$PY" -m paper_trading.cli minute sync --intraday \
  --symbols $syms --json >> logs/minute.log 2>&1
