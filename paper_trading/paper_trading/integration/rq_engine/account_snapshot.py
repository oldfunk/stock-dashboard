"""rqalpha 账户快照采集（Phase L2，只读框架对象，不含 rqalpha import）。

`mod_entry.py` 在 POST_SETTLEMENT 时调用本模块，把框架结算后的现金/持仓/
可卖数量（T+1 closable）/最新价写入 evidence 的 `account_snapshot`；
`ledger.post_session` 再以这张快照写入 SQLite 账本镜像，避免自研公式
重新计算持仓/现金/T+1 可卖量。
"""
from __future__ import annotations

import math


def stock_account_snapshot(env, today: str = "", *, long_key=None) -> dict:
    """读取 rqalpha 的 stock_account，返回可 JSON 序列化的权威快照。

    - 现金：`stock_account.cash`；冻结现金/总资产一并带出便于审计；
    - 持仓：只取 LONG 方向，`quantity`、`closable`（缺省用 quantity -
      non_closable）、`avg_price`（框架成本口径，仅参考）、`last_price`。
    - 任何结构缺失/数值非法向调用方抛异常（由 mod_entry 写进 evidence 的
      error 字段，post_session 侧 fail-closed，不静默）。
    """
    portfolio = getattr(env, "portfolio", None)
    acct = getattr(portfolio, "stock_account", None)
    if acct is None:
        raise RuntimeError("框架账户缺失（portfolio.stock_account is None）")

    def _num(v, label: str) -> float:
        try:
            f = float(v or 0.0)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{label} 非数值：{v!r}") from exc
        if not math.isfinite(f):
            raise ValueError(f"{label} 非有限数：{v!r}")
        return f

    positions: dict[str, dict] = {}
    raw_positions = dict(getattr(acct, "_positions", {}) or {})
    for ob, dirs in raw_positions.items():
        if not isinstance(dirs, dict):
            continue
        if long_key is not None:
            pos = dirs.get(long_key)
        else:
            pos = next(iter(dirs.values()), None)
        if pos is None:
            continue
        qty = int(_num(getattr(pos, "quantity", 0), f"{ob}.quantity"))
        if qty <= 0:
            continue
        closable = getattr(pos, "closable", None)
        if closable is None:
            closable = qty - int(_num(getattr(pos, "_non_closable", 0),
                                      f"{ob}.non_closable"))
        closable = max(0, min(int(_num(closable, f"{ob}.closable")), qty))
        positions[str(ob)] = {
            "quantity": qty,
            "closable": closable,
            "avg_price": round(_num(getattr(pos, "avg_price", 0.0),
                                    f"{ob}.avg_price"), 6),
            "last_price": round(_num(getattr(pos, "last_price", 0.0),
                                     f"{ob}.last_price"), 6),
        }
    cash = round(_num(getattr(acct, "cash", 0.0), "cash"), 4)
    total_value = round(_num(getattr(acct, "total_value", 0.0), "total_value"), 4)
    return {
        "asof_event": "POST_SETTLEMENT",
        "date": str(today or "")[:10],
        "cash": cash,
        "frozen_cash": round(_num(getattr(acct, "frozen_cash", 0.0), "frozen_cash"), 4),
        "total_value": total_value,
        "market_value": round(total_value - cash, 4),
        "positions": positions,
    }
