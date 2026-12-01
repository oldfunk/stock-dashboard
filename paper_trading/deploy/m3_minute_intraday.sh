#!/usr/bin/env bash
# M3 盘中分钟采集：补当日分钟线（tick 有 bar 可用；幂等）。
#
# 独立版默认：
#   ROOT=/home/nec/paper-trading  PY=$ROOT/venv/bin/python
# 第二实例（合并树/任意目录）：
#   PT_ROOT=/srv/pt2 PT_PY=/srv/pt2/venv/bin/python \
#     bash deploy/m3_minute_intraday.sh
#
# cron 示例（与 rq tick 的 5 分钟节奏错开）：
#   6,21,36,51 9-15 * * 1-5 bash <实例>/deploy/m3_minute_intraday.sh
set -u

ROOT=${PT_ROOT:-${1:-/home/nec/paper-trading}}
if [ -n "${PT_PY:-}" ]; then
  PY=$PT_PY
elif [ -x "$ROOT/venv/bin/python" ]; then
  PY=$ROOT/venv/bin/python
elif [ -x "$ROOT/.venv/bin/python" ]; then
  PY=$ROOT/.venv/bin/python
else
  PY=python3
fi
DATA_DB=${PT_DATA_DB:-$ROOT/data.db}
SYMS=${PT_SYMBOLS:-$(sqlite3 "$DATA_DB" "SELECT symbol FROM stock_pool ORDER BY symbol")}
mkdir -p "$ROOT/logs"
cd "$ROOT" || exit 1

"$PY" -m paper_trading.cli minute sync \
    --intraday --symbols $SYMS --json >> logs/minute_intraday.log 2>&1
