"""CNInfo 行业兜底适配器（S3，hermetic）。"""
import pandas as pd

from src.collector.cninfo_sector import fetch_cninfo_sector


def test_fetch_cninfo_sector_ok():
    class FakeAk:
        @staticmethod
        def stock_profile_cninfo(symbol):
            assert symbol == "920000"
            return pd.DataFrame([{"所属行业": "汽车制造业"}])

    row = fetch_cninfo_sector("920000", ak_module=FakeAk)
    assert row == {"code": "920000", "sector_csrc": "汽车制造业",
                   "source": "cninfo_csrc", "level": "csrc大类"}


def test_fetch_cninfo_sector_empty_or_error():
    class Empty:
        @staticmethod
        def stock_profile_cninfo(symbol):
            return pd.DataFrame([{"所属行业": None}])

    class Broken:
        @staticmethod
        def stock_profile_cninfo(symbol):
            raise RuntimeError("network down")

    assert fetch_cninfo_sector("920305", ak_module=Empty) is None
    assert fetch_cninfo_sector("920305", ak_module=Broken) is None
