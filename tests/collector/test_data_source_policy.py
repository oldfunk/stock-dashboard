"""数据源回退策略（2026-12-05）：市场/源决策只有一张表。"""
from src.data_source_policy import kline_chain


def test_bj_uses_sina_not_tencent():
    chain = kline_chain("920156")
    assert chain == ("em", "sina")
    assert "tx" not in chain, "腾讯 fqkline 不支持北交所，不能进 BJ 链"


def test_sh_sz_keep_em_tx_chain():
    assert kline_chain("600519") == ("em", "tx")
    assert kline_chain("000001") == ("em", "tx")
    assert kline_chain("300750") == ("em", "tx")
    assert kline_chain("688981") == ("em", "tx")


def test_old_bj_ranges_also_use_sina_chain():
    for code in ("830799", "871981", "430139"):
        assert kline_chain(code) == ("em", "sina")


def test_non_qfq_uses_raw_chain():
    assert kline_chain("920156", adjust="") == ("em", "sina")
    assert kline_chain("600519", adjust="hfq") == ("em", "tx")
