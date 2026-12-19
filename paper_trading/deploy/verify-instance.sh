#!/usr/bin/env bash
# 实例验收：版本 / cron / 分钟线 / 最新计划 / 面板接口。
#
# 只读，不改账本、不写状态；用于独立版 :8080 或合并树 :8081 升级后核对。
#
# 用法：
#   bash deploy/verify-instance.sh --root /home/nec/paper-trading --port 8080 --expect 0.12.2
#   bash deploy/verify-instance.sh --root /home/nec/stock-dashboard/paper_trading \
#        --port 8081 --expect 0.12.2 --allow-external-minute
#
# 退出码：0=全过；1=有 FAIL；2=参数/环境错误。
set -u

ROOT=""
PORT=""
EXPECT=""
DATA_DB=""
ACCOUNT_DB=""
ALLOW_EXTERNAL=0
while [ $# -gt 0 ]; do
    case "$1" in
        --root) ROOT="${2:-}"; shift ;;
        --port) PORT="${2:-}"; shift ;;
        --expect) EXPECT="${2:-}"; shift ;;
        --data-db) DATA_DB="${2:-}"; shift ;;
        --account-db) ACCOUNT_DB="${2:-}"; shift ;;
        --allow-external-minute) ALLOW_EXTERNAL=1 ;;
        -h|--help) sed -n '1,20p' "$0"; exit 0 ;;
        *) echo "未知参数：$1" >&2; exit 2 ;;
    esac
    shift
done

[ -n "$ROOT" ] || { echo "--root 必填" >&2; exit 2; }
[ -d "$ROOT" ] || { echo "目录不存在：$ROOT" >&2; exit 2; }
ROOT=$(cd "$ROOT" && pwd)
DATA_DB=${DATA_DB:-$ROOT/data.db}
ACCOUNT_DB=${ACCOUNT_DB:-$ROOT/paper_account.db}
TODAY=$(date +%F)

FAIL=0
ok()   { echo "[OK]   $*"; }
bad()  { echo "[FAIL] $*"; FAIL=1; }
warn() { echo "[WARN] $*"; }

echo "verify-instance root=$ROOT port=${PORT:-none} today=$TODAY"

# 1) Python / 版本
PY=""
for p in "$ROOT/venv/bin/python" "$ROOT/.venv/bin/python" python3 python; do
    if command -v "$p" >/dev/null 2>&1; then PY="$p"; break; fi
done
if [ -z "$PY" ]; then
    bad "找不到可执行的 python（venv/.venv/python3）"
else
    V=$(cd "$ROOT" && "$PY" -c 'import paper_trading; print(paper_trading.__version__)' 2>/dev/null || true)
    if [ -z "$V" ]; then
        bad "无法导入 paper_trading（CWD/安装/依赖？）"
    elif [ -n "$EXPECT" ] && [ "$V" != "$EXPECT" ]; then
        bad "版本 $V != 期望 $EXPECT"
    else
        ok "版本 $V"
    fi
fi

# 2) 关键文件
for f in "$DATA_DB" "$ACCOUNT_DB" "$ROOT/config.yaml"; do
    if [ -e "$f" ]; then ok "存在 $f"; else bad "缺少 $f"; fi
done

# 非交易日：分钟线/今日盈亏不要求（周末/节假日验收不应假红）
TRADING_DAY=1
if [ -n "${PY:-}" ]; then
    TRADING_DAY=$(cd "$ROOT" && "$PY" -c '
from datetime import date
from paper_trading.utils.trading_calendar import is_trading_day
print("1" if is_trading_day(date.today()) else "0")
' 2>/dev/null || echo 1)
fi

# 交易日开盘前（09:40 前）：分钟线/实时价还没产生，验收不应判红。
# 09:40 给 09:30 计划 + 09:36 首根 5 分钟 bar 留余量；之后仍按交易日严格判。
PREOPEN=0
if [ "$TRADING_DAY" = "1" ] && [ "$(date +%H%M)" -lt 0940 ]; then
    PREOPEN=1
fi

# 3b) 当前执行底座（rqalpha 默认；legacy 只能显式回滚）
EXECUTOR=""
# EXECUTOR_BEGIN
if [ -n "${PY:-}" ]; then
    EXECUTOR=$(cd "$ROOT" && "$PY" -c '
import sys
from paper_trading.engine.config import load_engine_config
from paper_trading.integration.rq_engine.ledger import executor_from_config
try:
    print(executor_from_config(load_engine_config(sys.argv[1])))
except Exception:
    print("unknown")
' "$ROOT/config.yaml" 2>/dev/null || true)
    [ -n "$EXECUTOR" ] && echo "[INFO] engine.executor=$EXECUTOR"
fi
# EXECUTOR_END

# 3) cron（只匹配任务特征，不绑定具体路径；rq tick 必须指向本实例根目录）
if command -v crontab >/dev/null 2>&1; then
    CRON=$(crontab -l 2>/dev/null || true)
    printf '%s\n' "$CRON" | grep -q 'agent tick' \
        && ok "cron: agent tick" || bad "crontab 缺少 agent tick"
    printf '%s\n' "$CRON" | grep -q 'calendar sync' \
        && ok "cron: calendar sync" || warn "crontab 缺少 calendar sync（周六同步）"
    if [ "$EXECUTOR" = "rqalpha" ]; then
        if printf '%s\n' "$CRON" | grep -F "cd $ROOT" | grep -q 'rq tick'; then
            ok "cron: rq tick（本实例 $ROOT）"
        else
            bad "crontab 缺少本实例 rq tick（executor=rqalpha：意图队列无人消费）"
        fi
    elif [ "$EXECUTOR" = "legacy" ]; then
        warn "executor=legacy（显式回滚底座），不要求 rq tick cron"
    else
        warn "executor 无法判定（${EXECUTOR:-empty}），跳过 rq tick cron 检查"
    fi
    if printf '%s\n' "$CRON" | grep -Fq "$ROOT/deploy/m3_minute_intraday.sh"; then
        ok "cron: 本实例 m3_minute_intraday.sh"
    elif printf '%s\n' "$CRON" | grep -Fq "PT_ROOT='$ROOT'"; then
        ok "cron: 本实例 m3_minute_intraday.sh（PT_ROOT）"
    elif printf '%s\n' "$CRON" | grep -q 'minute_sync_mother.sh'; then
        if [ "$ALLOW_EXTERNAL" = "1" ]; then
            ok "cron: 母侧 minute_sync_mother.sh（--allow-external-minute）"
        else
            warn "分钟采集走母侧脚本；确认后可加 --allow-external-minute"
        fi
    else
        bad "crontab 缺少本实例分钟采集（$ROOT/deploy/m3_minute_intraday.sh）"
    fi
else
    warn "没有 crontab 命令，跳过 cron 检查（本机非生产？）"
fi

# 4) 今日分钟线（空仓时分钟采集没有标的是正常：minute_sync_mother 只取持仓）
POS_COUNT=""
if [ -n "${PY:-}" ]; then
    POS_COUNT=$("$PY" - "$ACCOUNT_DB" <<'PY' 2>/dev/null || true
import sqlite3, sys
try:
    c = sqlite3.connect(f"file:{sys.argv[1]}?mode=ro", uri=True)
    print(c.execute("SELECT COUNT(*) FROM positions WHERE total_volume>0").fetchone()[0])
except Exception:
    print("ERR")
PY
)
    MIN=$("$PY" - "$DATA_DB" "$TODAY" <<'PY' 2>/dev/null || true
import sqlite3, sys
try:
    c = sqlite3.connect(f"file:{sys.argv[1]}?mode=ro", uri=True)
    n, mx = c.execute(
        "SELECT COUNT(*), MAX(ts) FROM minute_bars WHERE substr(ts,1,10)=?",
        (sys.argv[2],)).fetchone()
    print(f"{n}|{mx or ''}")
except Exception as exc:
    print(f"ERR|{type(exc).__name__}: {exc}")
PY
)
    N=${MIN%%|*}
    MX=${MIN#*|}
    case "$N" in
        ''|ERR|*[!0-9]*) bad "查询 minute_bars 失败：$MIN" ;;
        0) if [ "$POS_COUNT" = "0" ]; then
               warn "今日 minute_bars=0（当前无持仓，跳过分钟线检查）"
           elif [ "$TRADING_DAY" = "0" ]; then
               warn "今日 minute_bars=0（非交易日，跳过）"
           elif [ "$PREOPEN" = "1" ]; then
               warn "今日 minute_bars=0（开盘前，09:40 后再判）"
           else
               bad "今日 minute_bars=0（交易日说明采集未到）"
           fi ;;
        *) ok "今日 minute_bars=$N，最新 $MX" ;;
    esac
fi

# 5) 最新计划
if [ -n "${PY:-}" ]; then
    PLAN=$("$PY" - "$ACCOUNT_DB" <<'PY' 2>/dev/null || true
import sqlite3, sys
try:
    c = sqlite3.connect(f"file:{sys.argv[1]}?mode=ro", uri=True)
    c.row_factory = sqlite3.Row
    r = c.execute(
        "SELECT id, plan_date, status, executed_at FROM agent_plans"
        " ORDER BY id DESC LIMIT 1").fetchone()
    print(f"{r['id']}|{r['plan_date']}|{r['status']}|{r['executed_at'] or ''}"
          if r else "NONE")
except Exception as exc:
    print(f"ERR|{type(exc).__name__}: {exc}")
PY
)
    echo "[INFO] 最新计划 $PLAN（id|plan_date|status|executed_at）"
fi

# 6) 面板接口
if [ -n "$PORT" ]; then
    jget() {
        printf '%s' "$1" | "$PY" -c \
            'import sys,json; d=json.load(sys.stdin); d=d.get("data") if isinstance(d,dict) else d; print(d.get(sys.argv[1]))' \
            "$2" 2>/dev/null || true
    }
    HTTP_BASE="http://127.0.0.1:$PORT"

    INTRA=$(curl -s --max-time 8 "$HTTP_BASE/api/intraday" || true)
    if [ -z "$INTRA" ]; then
        bad "/api/intraday 无响应"
    else
        AV=$(jget "$INTRA" available)
        IE=$(jget "$INTRA" intraday_enabled)
        case "$AV" in
            True|true|1) ok "/api/intraday available=$AV" ;;
            *) if [ "$IE" = "False" ] || [ "$IE" = "false" ]; then
                   warn "/api/intraday 未启用分时采集（不是故障）"
               elif [ "$PREOPEN" = "1" ]; then
                   warn "/api/intraday available=$AV（开盘前，暂无分时）"
               else
                   bad "/api/intraday available=$AV（已启用但无数据？）"
               fi ;;
        esac
    fi

    OV=$(curl -s --max-time 8 "$HTTP_BASE/api/overview" || true)
    if [ -z "$OV" ]; then
        bad "/api/overview 无响应"
    else
        PR=$(jget "$OV" prices_ready)
        TP=$(jget "$OV" today_pnl)
        if [ "$PR" = "True" ] || [ "$PR" = "true" ]; then
            ok "/api/overview prices_ready=$PR today_pnl=$TP"
        elif [ "$TRADING_DAY" = "0" ]; then
            warn "/api/overview prices_ready=$PR today_pnl=$TP（非交易日，跳过）"
        elif [ "$PREOPEN" = "1" ]; then
            warn "/api/overview prices_ready=$PR today_pnl=$TP（开盘前，09:40 后再判）"
        else
            bad "/api/overview prices_ready=$PR today_pnl=$TP"
        fi
    fi

    HL=$(curl -s --max-time 8 "$HTTP_BASE/api/health" || true)
    if [ -z "$HL" ]; then
        bad "/api/health 无响应"
    else
        H=$(jget "$HL" healthy)
        if [ "$H" = "True" ] || [ "$H" = "true" ]; then
            ok "/api/health healthy=$H"
        else
            bad "/api/health healthy=$H"
        fi
    fi
fi

echo
if [ "$FAIL" = "0" ]; then
    echo "PASS: $ROOT"
else
    echo "FAIL: $ROOT（见上）"
fi
exit "$FAIL"
