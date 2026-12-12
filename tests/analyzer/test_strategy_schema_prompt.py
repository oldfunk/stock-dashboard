"""S-BASE-v1 AI 输出 schema 必须出现在分析提示词（2026-12-12）。"""
from src.analyzer.ai_analyzer import ANALYSIS_PROMPT


def test_prompt_requires_s_ba_se_v1_fields():
    for key in ("S-BASE-v1", "strategy_id", "fair_value",
                "position_size_pct", "holding_period_days",
                "kill_criteria"):
        assert key in ANALYSIS_PROMPT
