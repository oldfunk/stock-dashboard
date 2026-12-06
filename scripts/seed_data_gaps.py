#!/usr/bin/env python3
"""初始化 expected_no_kline / known_data_gaps 台账（幂等，2026-12-06）。"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.data_gaps import seed_expected_no_kline, seed_known_data_gaps  # noqa: E402
from src.models.database import init_database  # noqa: E402


def main() -> int:
    init_database()
    n1 = seed_expected_no_kline()
    n2 = seed_known_data_gaps()
    print({"expected_no_kline": n1, "known_data_gaps": n2})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
