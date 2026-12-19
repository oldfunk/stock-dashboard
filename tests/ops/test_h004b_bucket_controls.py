"""H-004b 分档控制：run 内 rank 与固定效应回归（2026-12-19）。"""
import math

import pytest

from scripts import h004b_bucket_controls as h


def test_rank_features_within_run_and_missing():
    rows = [
        {"run_date": "2026-12-01", "pe": 10, "pb": 1, "roe": 5,
         "gross_margin": 20, "net_margin": 5, "debt_ratio": 50},
        {"run_date": "2026-12-01", "pe": 20, "pb": 2, "roe": 15,
         "gross_margin": 40, "net_margin": 10, "debt_ratio": 30},
        {"run_date": "2026-12-01", "pe": None, "pb": 3, "roe": None,
         "gross_margin": 30, "net_margin": 8, "debt_ratio": None},
    ]
    h._rank_features(rows)
    assert rows[0]["_rank_ep"] == 1.0  # 1/10 > 1/20
    assert rows[1]["_rank_ep"] == 0.0
    assert rows[2]["_rank_ep"] is None
    assert rows[0]["_rank_roe"] == 0.0
    assert rows[1]["_rank_roe"] == 1.0
    assert rows[0]["_rank_low_debt"] == 0.0  # -50 < -30


def test_fit_recovers_bucket_effects():
    effects = {"<70": 0.0, "70-80": 0.01, "80-90": -0.05, ">=90": 0.02}
    scores = {"<70": 60, "70-80": 75, "80-90": 85, ">=90": 95}
    rows = []
    for di, day in enumerate(("2026-01-05", "2026-02-02", "2026-03-02")):
        for si, sector in enumerate(("A", "B")):
            for bi, (label, eff) in enumerate(effects.items()):
                for j in range(2):
                    cap = 100 + 10 * ((bi * 7 + di * 3 + si * 5 + j) % 11)
                    rows.append({
                        "run_date": day, "sector": sector,
                        "score": scores[label], "market_cap": cap,
                        "excess_20": eff + 0.01 * di + 0.02 * si
                        + 0.001 * ((bi + j) % 3),
                    })
    fit = h._fit(rows, 20, [])
    assert fit["labels"] == ["70-80", "80-90", ">=90"]
    assert fit["bucket_coef"]["80-90"] == pytest.approx(-0.05, abs=0.005)


def test_fit_with_rank_control_runs():
    import random
    rnd = random.Random(42)
    rows = []
    for i in range(48):
        day = ("2026-01-05", "2026-02-02", "2026-03-02")[i % 3]
        rows.append({
            "run_date": day, "sector": "A" if rnd.random() < 0.5 else "B",
            "score": (60, 75, 85, 95)[i % 4],
            "market_cap": 100 + rnd.random() * 500,
            "pe": 8 + rnd.random() * 30, "pb": 0.8 + rnd.random() * 4,
            "roe": -5 + rnd.random() * 30,
            "gross_margin": 10 + rnd.random() * 50,
            "net_margin": -5 + rnd.random() * 30,
            "debt_ratio": 15 + rnd.random() * 60,
            "excess_20": rnd.gauss(0, 0.05),
        })
    rows = h._rank_features(rows)
    fit = h._fit(rows, 20, ["ep", "bp", "roe", "gross", "net", "low_debt"])
    assert fit is not None
    assert fit["n"] == 48
    assert math.isfinite(fit["bucket_coef"].get("80-90", 0.0))
