#!/usr/bin/env python3
"""开工必读上下文预算检查（只读，2026-12-19）。

预算：
- `docs/handoff.md` ≤ 100 行
- `handoff.md` + `docs/iteration-log.md`（索引）+ 最新月账本 + `docs/architecture.md` ≤ 120KB

用法：python scripts/check_context_budget.py [--json]
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MAX_TOTAL_BYTES = 120 * 1024
MAX_HANDOFF_LINES = 100


def _latest_month(root: Path) -> Path | None:
    d = root / "docs" / "iteration-log"
    if not d.is_dir():
        return None
    months = sorted(p for p in d.iterdir()
                    if p.is_file() and re.fullmatch(r"\d{4}-\d{2}\.md", p.name))
    return months[-1] if months else None


def check_budget(root: Path = ROOT) -> dict:
    root = Path(root)
    handoff = root / "docs" / "handoff.md"
    index = root / "docs" / "iteration-log.md"
    arch = root / "docs" / "architecture.md"
    latest = _latest_month(root)
    files = [handoff, index, arch] + ([latest] if latest else [])
    missing = [str(p.relative_to(root)) for p in files if not p.is_file()]
    sizes = {}
    for p in files:
        if p.is_file():
            sizes[str(p.relative_to(root))] = p.stat().st_size
    total = sum(sizes.values())
    handoff_lines = (len(handoff.read_text(encoding="utf-8").splitlines())
                     if handoff.is_file() else 0)
    failures = []
    if missing:
        failures.append(f"缺少必读文件: {', '.join(missing)}")
    if handoff_lines > MAX_HANDOFF_LINES:
        failures.append(f"handoff {handoff_lines} 行 > {MAX_HANDOFF_LINES}")
    if total > MAX_TOTAL_BYTES:
        failures.append(f"必读总量 {total} B > {MAX_TOTAL_BYTES} B")
    return {
        "ok": not failures,
        "handoff_lines": handoff_lines,
        "max_handoff_lines": MAX_HANDOFF_LINES,
        "total_bytes": total,
        "max_total_bytes": MAX_TOTAL_BYTES,
        "latest_month": str(latest.relative_to(root)) if latest else None,
        "files": sizes,
        "failures": failures,
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="开工必读上下文预算检查")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    rep = check_budget()
    if args.json:
        print(json.dumps(rep, ensure_ascii=False, indent=2))
    else:
        print(f"handoff={rep['handoff_lines']}行(≤{rep['max_handoff_lines']}) "
              f"必读总量={rep['total_bytes']}B(≤{rep['max_total_bytes']}) "
              f"latest={rep['latest_month']}")
        for p, n in rep["files"].items():
            print(f"  {p}: {n} B")
        if rep["failures"]:
            print("FAIL: " + "; ".join(rep["failures"]))
        else:
            print("PASS")
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
