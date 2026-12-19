#!/bin/sh
# 第二实例的 AI 交易员 cron 安装/核对（2026-11-19）。
#
# 为什么有这个脚本：一个"面板活着"的实例不等于"交易员活着"。某次部署把合并树
# 当只读面板用，三条 cron 只存在于机器的 crontab 里；后来一次 crontab 重写把
# 它们全部丢掉——面板继续 200，agent_plans 却停在三周前，全程没有任何告警。
# 把"该有哪些行"写进仓库，才能在重写之后一条命令核对回来。
#
# 只装六件（其余由实例自行决定）：
#   09:30-10:00  开盘执行窗口：只消费当天 pending 计划，无计划静默
#   16:30-18:30  收盘计划窗口：数据定稿到今天才做下一交易日计划
#   周六 10:00   交易日历同步（母库 trading_calendar 优先）
#   盘中分钟线   09:00-15:59 每 15 分钟（面板分时/盘中估算用；MINUTE=0 可关）
#   rq tick      09:00-15:59 每 5 分钟消费意图队列（executor=rqalpha 默认必须；
#                rq tick 需 rq-engine venv，用 RQ_PYTHON 指定；显式 legacy 才可 RQ_TICK=0）
#   全池 raw     08:40/15:40/20:40 拉全 stock_pool 的 raw 日线（rqalpha raw_gate 需要；
#                只采持仓会让 raw_gate 红；RAW_TICK=0 可关，仅 legacy 回滚）
# 第二实例与主实例的账本、var/、日志目录必须完全隔离（各自目录 CWD）。
#
# 用法：
#   INSTANCE_DIR=/srv/pt2 PYTHON=/srv/pt2/venv/bin/python \
#   RQ_PYTHON=/home/nec/venvs/rq-engine/bin/python \
#   SCHEME=mother POOL_FROM=screening POOL_LIMIT=15 MINUTE=1 \
#   sh deploy/install-instance-cron.sh
#
#   ... --check    # 只核对；缺行 exit 1（可放进部署后检查或 daily-check）
#   MINUTE=0       # 不安装盘中分钟采集（面板会显示“未启用分时采集”）
#   RQ_TICK=0      # 仅显式 legacy 回滚底座时关闭 rq tick cron
#
# 默认值取脚本所在仓库的根目录，即"给当前这份 clone 装 cron"。
set -u

DIR=${INSTANCE_DIR:-$(cd "$(dirname "$0")/.." && pwd)}
PY=${PYTHON:-$DIR/venv/bin/python}
SCHEME=${SCHEME:-}
POOL_FROM=${POOL_FROM:-}
POOL_LIMIT=${POOL_LIMIT:-}
MINUTE=${MINUTE:-1}
RQ_TICK=${RQ_TICK:-1}
RAW_TICK=${RAW_TICK:-1}
RQ_PYTHON=${RQ_PYTHON:-/home/nec/venvs/rq-engine/bin/python}
CHECK=0
[ "${1:-}" = "--check" ] && CHECK=1

if ! command -v crontab >/dev/null 2>&1; then
    echo "!! 没有 crontab：本脚本只在 Linux 生产机使用"
    exit 2
fi
if [ ! -x "$PY" ]; then
    echo "!! 找不到可执行的 python：$PY（用 PYTHON=/path/to/python 指定）"
    exit 2
fi
if [ "$RQ_TICK" = "1" ] && [ ! -x "$RQ_PYTHON" ]; then
    echo "!! rq tick 需要 rq-engine venv：$RQ_PYTHON（用 RQ_PYTHON=... 指定；仅显式 legacy 用 RQ_TICK=0）"
    exit 2
fi

# --scheme 是全局参数，必须放在子命令之前；--pool-* 属于 agent tick
TICK="agent tick --json"
if [ -n "$SCHEME" ]; then TICK="--scheme $SCHEME $TICK"; fi
if [ -n "$POOL_FROM" ]; then TICK="$TICK --pool-from $POOL_FROM"; fi
if [ -n "$POOL_LIMIT" ]; then TICK="$TICK --pool-limit $POOL_LIMIT"; fi

TICK_CMD="cd $DIR && $PY -m paper_trading.cli $TICK >> logs/agent.log 2>&1"
CAL_CMD="cd $DIR && $PY -m paper_trading.cli calendar sync --json >> logs/calendar.log 2>&1"
MINUTE_CMD="cd $DIR && PT_ROOT='$DIR' PT_PY='$PY' PT_DATA_DB='$DIR/data.db' bash $DIR/deploy/m3_minute_intraday.sh"
RQ_CMD="cd $DIR && $RQ_PYTHON -m paper_trading.cli rq tick --json >> rq_tick.log 2>&1"
RAW_CMD="cd $DIR && $PY -m paper_trading.cli --data-db data.db --account-db paper_account.db --lock-file var/fetch.lock data fetch-raw --symbols \$(sqlite3 data.db \"SELECT symbol FROM stock_pool ORDER BY symbol\") --days 60 --json >> logs/raw_fetch.log 2>&1"

OPEN_LINE="30,35,40,45,50,55 9 * * 1-5 $TICK_CMD"
PLAN_LINE="*/5 16-18 * * 1-5 $TICK_CMD"
CAL_LINE="0 10 * * 6 $CAL_CMD"
MINUTE_LINE="6,21,36,51 9-15 * * 1-5 $MINUTE_CMD"
RQ_LINE="2-59/5 9-15 * * 1-5 $RQ_CMD"
RAW_LINE="40 8,15,20 * * 1-5 $RAW_CMD"

mkdir -p "$DIR/logs"
cur="$(crontab -l 2>/dev/null || true)"

missing=""
for line in "$OPEN_LINE" "$PLAN_LINE" "$CAL_LINE"; do
    if ! printf '%s\n' "$cur" | grep -Fxq "$line"; then
        missing="$missing$line
"
    fi
done
if [ "$MINUTE" = "1" ]; then
    if ! printf '%s\n' "$cur" | grep -Fxq "$MINUTE_LINE"; then
        missing="$missing$MINUTE_LINE
"
    fi
fi
if [ "$RQ_TICK" = "1" ]; then
    if ! printf '%s\n' "$cur" | grep -Fxq "$RQ_LINE"; then
        missing="$missing$RQ_LINE
"
    fi
fi
if [ "$RAW_TICK" = "1" ]; then
    if ! printf '%s\n' "$cur" | grep -Fxq "$RAW_LINE"; then
        missing="$missing$RAW_LINE
"
    fi
fi

if [ -z "$missing" ]; then
    echo "OK 任务齐全：$DIR（MINUTE=$MINUTE）"
    exit 0
fi
if [ "$CHECK" = "1" ]; then
    echo "!! 缺少任务（实例 $DIR）："
    printf '%s' "$missing" | sed 's/^/   /'
    exit 1
fi

BACKUP="$HOME/crontab-backup-$(date +%Y%m%d-%H%M%S).txt"
printf '%s\n' "$cur" > "$BACKUP"
{
    [ -n "$cur" ] && printf '%s\n' "$cur"
    printf '%s' "$missing"
} | crontab -

echo "OK 已补任务（原 crontab 备份：$BACKUP）："
printf '%s' "$missing" | sed 's/^/   /'
