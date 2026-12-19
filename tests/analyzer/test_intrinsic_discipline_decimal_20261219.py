"""终值纪律：非数值 intrinsic_value/坏财务字段不能杀掉整只 AI 分析（2026-12-19）。

生产 12-14..12-18 自选池 000504/002582/600418 多次在 LLM 返回后抛
`InvalidOperation: [<class 'decimal.ConversionSyntax'>]`；根因是
`_enforce_intrinsic_discipline` 对“数据不足/估值参考性有限/约15亿”等文本直接
调用 Decimal。这里锁住 fail-safe 行为：跳过 C1/C2 标注，不抛异常。
"""
from src.analyzer.ai_analyzer import _enforce_intrinsic_discipline

STOCK = {
    "code": "000504", "name": "南华生物",
    "roic_5y_avg": -8.98, "fcf_5y_sum": 83855460.86,
    "market_cap": 22.77, "current_price": 6.9,
}


def test_non_numeric_intrinsic_text_does_not_raise():
    result = {"intrinsic_value": {
        "conservative": "数据不足，估值参考性有限",
        "base_case": "数据不足，估值参考性有限",
        "optimistic": "数据不足，估值参考性有限",
    }}
    out = _enforce_intrinsic_discipline(result, STOCK)
    assert out is result
    assert out["intrinsic_value"]["base_case"] == "数据不足，估值参考性有限"


def test_malformed_financial_fields_skip_without_raise():
    for stock in ({**STOCK, "roic_5y_avg": "N/A"},
                  {**STOCK, "fcf_5y_sum": "—"}):
        result = {"intrinsic_value": {"base_case": "20"}}
        out = _enforce_intrinsic_discipline(result, stock)
        assert out is result
        assert out["intrinsic_value"]["base_case"] == "20"


def test_numeric_intrinsic_still_gets_c1_c2_note():
    result = {"intrinsic_value": {
        "conservative": 15, "base_case": 20, "optimistic": 25}}
    out = _enforce_intrinsic_discipline(result, STOCK)
    assert out.get("_intrinsic_note")
