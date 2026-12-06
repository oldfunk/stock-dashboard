"""已知数据缺口的结构化台账（2026-12-06）。

原则：allowlist/known gap 是数据，不是散落的 if；必须有 reason/source/到期日，
报告、Q0、金丝雀、UI 共用同一份。不会因为“先跳过”就永久静默。
"""
from __future__ import annotations

from datetime import date

from src.models.database import db_conn
from src.utils import now_cn

#: 已确认停牌/退市整理、预期无新 K 线的代码。
#: until 到期后 Q0/金丝雀会重新检查，恢复交易的票不会被永久排除。
EXPECTED_NO_KLINE_SEED = [
    {"code": "002717", "reason": "*ST岭南：退市整理/停牌，末根 K 线 2026-10-12",
     "source": "name+daily_close", "until": "2027-06-30"},
    {"code": "301139", "reason": "*ST元道：退市整理/停牌，末根 K 线 2026-10-27",
     "source": "name+daily_close", "until": "2027-06-30"},
    {"code": "688121", "reason": "卓然股份：停牌/退市整理，末根 K 线 2026-10-28",
     "source": "daily_close", "until": "2027-06-30"},
    {"code": "688496", "reason": "*ST清越：停牌/退市整理，末根 K 线 2026-09-10",
     "source": "name+daily_close", "until": "2027-06-30"},
    {"code": "920305", "reason": "*ST云创：停牌，无 K 线",
     "source": "daily_close", "until": "2027-06-30"},
    # 13 只“完全无 K 线”中的退市/停牌票：allowlist 必须覆盖全部预期项，
    # 否则 B3 会把它们当未知缺口、报告长期噪声。
    {"code": "000004", "reason": "国华退：退市，无 K 线",
     "source": "name", "until": "2027-06-30"},
    {"code": "000016", "reason": "*ST康佳A：停牌/长期横盘 2.46，无 K 线",
     "source": "name+daily_close", "until": "2027-06-30"},
    {"code": "002808", "reason": "恒久退：退市，无 K 线",
     "source": "name", "until": "2027-06-30"},
    {"code": "002898", "reason": "赛隆退：退市，无 K 线",
     "source": "name", "until": "2027-06-30"},
    {"code": "300029", "reason": "天龙退：退市，无 K 线",
     "source": "name", "until": "2027-06-30"},
    {"code": "600193", "reason": "退市创兴：退市，无 K 线",
     "source": "name", "until": "2027-06-30"},
    {"code": "600608", "reason": "退市沪科：退市，无 K 线",
     "source": "name", "until": "2027-06-30"},
    {"code": "600636", "reason": "退市国化：退市，无 K 线",
     "source": "name", "until": "2027-06-30"},
    {"code": "600696", "reason": "退市岩石：退市，无 K 线",
     "source": "name", "until": "2027-06-30"},
    {"code": "601059", "reason": "信达证券：停牌/长期横盘 15.56，无 K 线",
     "source": "daily_close", "until": "2027-06-30"},
    {"code": "601198", "reason": "东兴证券：停牌/长期横盘 13.06，无 K 线",
     "source": "daily_close", "until": "2027-06-30"},
    {"code": "605081", "reason": "退市太和：退市，无 K 线",
     "source": "name", "until": "2027-06-30"},
]

KNOWN_DATA_GAPS_SEED = [
    {"gap_key": "analysis_month_2026_10",
     "scope": "stock_analysis_history/analysis_outcome",
     "reason": "2026-10 原始文本缺失，重建非 PIT；按决策不重建",
     "source": "manual", "start_date": "2026-10-01",
     "end_date": "2026-10-31"},
]


def seed_expected_no_kline() -> int:
    now = now_cn().isoformat()
    with db_conn() as conn:
        for row in EXPECTED_NO_KLINE_SEED:
            conn.execute(
                "INSERT OR REPLACE INTO expected_no_kline "
                "(code, reason, source, checked_at, until, created_at) "
                "VALUES (?,?,?,?,?,?)",
                (row["code"], row["reason"], row["source"], now,
                 row["until"], now))
        return len(EXPECTED_NO_KLINE_SEED)


def load_expected_no_kline(today: str | None = None) -> dict[str, dict]:
    today = today or date.today().isoformat()
    with db_conn() as conn:
        rows = conn.execute("SELECT * FROM expected_no_kline").fetchall()
    out = {}
    for r in rows:
        d = dict(r)
        d["expired"] = bool(d.get("until") and d["until"] < today)
        out[d["code"]] = d
    return out


def seed_known_data_gaps() -> int:
    now = now_cn().isoformat()
    with db_conn() as conn:
        for row in KNOWN_DATA_GAPS_SEED:
            conn.execute(
                "INSERT OR REPLACE INTO known_data_gaps "
                "(gap_key, scope, reason, source, start_date, end_date, "
                "status, created_at) VALUES (?,?,?,?,?,?,?,?)",
                (row["gap_key"], row["scope"], row["reason"], row["source"],
                 row["start_date"], row["end_date"], "known", now))
        return len(KNOWN_DATA_GAPS_SEED)


def load_known_data_gaps() -> dict[str, dict]:
    with db_conn() as conn:
        rows = conn.execute("SELECT * FROM known_data_gaps").fetchall()
    return {r["gap_key"]: dict(r) for r in rows}


def roe_unavailable_reason(roe_5y_avg, roe_10y_avg, roe_5y_count) -> str | None:
    """ROE 5 年为空时的可解释原因；有值时不写原因。"""
    if roe_5y_avg is not None:
        return None
    if not roe_5y_count:
        if roe_10y_avg is not None and roe_10y_avg < 0:
            return (f"近5年无ROE；10年均值{roe_10y_avg:.2f}%"
                    "（负权益/亏损，ROE 不可比）")
        return "近5年无ROE"
    return "近5年ROE样本不足"
