"""P4 影子门禁：检查最近 N 个交易日是否全部 `ok=true`。

只读 `var/shadow/rqalpha-*.json`；用于 P5 切换前的机械判据。
用法：
    python tools/rq_shadow_gate.py --root /home/nec/paper-trading --days 5 --json
退出码：0=通过；1=未通过/不足 N 天。
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default="/home/nec/paper-trading")
    ap.add_argument("--days", type=int, default=5)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    d = Path(args.root) / "var" / "shadow"
    by_day: dict[str, dict] = {}
    for p in sorted(d.glob("rqalpha-*.json")) if d.exists() else []:
        try:
            rec = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        # 用报告里的数据末日（range[-1]）而不是文件日期：同一天重复跑不会
        # 把“同一个数据日”冒充成两个影子交易日。
        rng = rec.get("range") or []
        day = str(rng[-1]).replace("-", "") if rng else ""
        if len(day) != 8:
            day = p.name.split("-")[1] if "-" in p.name else ""
        if len(day) != 8:
            continue
        by_day[day] = rec
    days = sorted(by_day)[-max(1, int(args.days)):]
    failures = []
    for day in days:
        rec = by_day[day]
        if not rec.get("ok"):
            failures.append({"day": day, "report": rec.get("report", ""),
                             "diff": rec.get("diff")})
    out = {
        "ok": len(days) >= int(args.days) and not failures,
        "required": int(args.days),
        "found": len(days),
        "days": days,
        "failures": failures,
    }
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0 if out["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
