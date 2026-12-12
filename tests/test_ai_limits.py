"""每日批次限速：读取/保存/边界（2026-12-07）。"""
import yaml

import pytest

from src import llm_config


def _write_local(path, ai):
    path.write_text(yaml.safe_dump({"ai": ai}, allow_unicode=True),
                    encoding="utf-8")


def test_get_daily_limits_defaults(tmp_path):
    lp = tmp_path / "local.yaml"
    got = llm_config.get_daily_limits(lp, base_ai={})
    assert got == {"daily_concurrency": 2,
                   "daily_interval_seconds": 3,
                   "llm_timeout": 300,
                   "rpm_limit": 40,
                   "max_retries": 4}


def test_local_overrides_and_clamps(tmp_path):
    lp = tmp_path / "local.yaml"
    _write_local(lp, {"daily_concurrency": 99,
                      "daily_interval_seconds": -1,
                      "llm_timeout": 9999,
                      "rpm_limit": 9999,
                      "max_retries": 99,
                      "model": "m"})
    got = llm_config.get_daily_limits(lp, base_ai={"daily_concurrency": 2})
    assert got == {"daily_concurrency": 10,
                   "daily_interval_seconds": 0,
                   "llm_timeout": 600,
                   "rpm_limit": 600,
                   "max_retries": 10}


def test_set_daily_limits_roundtrip_preserves_other_ai_keys(tmp_path):
    lp = tmp_path / "local.yaml"
    _write_local(lp, {"model": "nvidia/x", "concurrency": 3})
    got = llm_config.set_daily_limits(5, 2, 40, lp, max_retries=6,
                                      llm_timeout=360)
    assert got == {"daily_concurrency": 5,
                   "daily_interval_seconds": 2,
                   "llm_timeout": 360,
                   "rpm_limit": 40,
                   "max_retries": 6}
    saved = yaml.safe_load(lp.read_text(encoding="utf-8"))["ai"]
    assert saved["model"] == "nvidia/x"
    assert saved["concurrency"] == 3
    assert saved["daily_concurrency"] == 5
    assert saved["daily_interval_seconds"] == 2
    assert saved["rpm_limit"] == 40
    assert saved["max_retries"] == 6
    assert saved["llm_timeout"] == 360


@pytest.mark.parametrize("kwargs, msg", [
    ({"daily_concurrency": 0}, "每日并发"),
    ({"daily_concurrency": 11}, "每日并发"),
    ({"daily_interval_seconds": -1}, "下发间隔"),
    ({"daily_interval_seconds": 61}, "下发间隔"),
    ({"rpm_limit": -1}, "进程 RPM"),
    ({"rpm_limit": 601}, "进程 RPM"),
    ({"llm_timeout": 29}, "单次超时"),
    ({"llm_timeout": 601}, "单次超时"),
    ({"max_retries": 0}, "最大重试次数"),
    ({"max_retries": 11}, "最大重试次数"),
])
def test_set_daily_limits_rejects_out_of_range(tmp_path, kwargs, msg):
    lp = tmp_path / "local.yaml"
    with pytest.raises(llm_config.LLMSetupError, match=msg):
        llm_config.set_daily_limits(local_path=lp, **kwargs)
    assert not lp.exists()
