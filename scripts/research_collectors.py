"""研究证据采集器（2026-12-19）。

- H-006 Phase 0：直接调用只读诊断脚本产出真实 JSON（快，可日常同步）；
- H-003 / H-004b：接受脚本 `--json` 输出文件解析（重研究可离线跑完后导入）；
- 动作种子：把计划中的下一步固定成可跟踪条目，状态由 CLI done 推进，
  同步不会把已完成动作重置回 open。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

# 动作种子（幂等插入；状态变化通过 research_ledger.py done/update 推进）
ACTION_SEEDS: tuple[dict, ...] = (
    {
        "id": "ACT-H006-P11", "program_id": "H-006", "priority": 1,
        "title": "P1-1 字段新鲜度：修复 _find_latest_yjbb_date 报告期选择并回归验证",
        "evidence_ids": ["EV-H006-P0"], "owner": "mother",
        "notes": "先单测/评审；不改 S-BASE-v1 阈值/评分/仓位",
    },
    {
        "id": "ACT-H006-P12", "program_id": "H-006", "priority": 2,
        "title": "P1-2 建 PIT 全市场面板与不可变快照（含退市/估值/小盘基准/停牌涨跌停）",
        "evidence_ids": ["EV-H006-P0"], "owner": "mother",
        "notes": "见 docs/h-006-a-share-potential.md Phase 1；缺失显式标注，不重建 2026-10",
    },
    {
        "id": "ACT-H006-P13", "program_id": "H-006", "priority": 2,
        "title": "P1-3 精读 ≥2 篇 A/B + 1 份 C 材料并预注册 H-006a-d 口径/样本/检验/成本",
        "evidence_ids": ["EV-H006-P0"], "owner": "mother",
        "notes": "investment-research-library.md H-006 条目当前均待读；Phase 2 前冻结",
    },
    {
        "id": "ACT-H004-PIT", "program_id": "H-004", "priority": 2,
        "title": "H-003/H-004b：PIT 总回报、全市场对照与样本外复核",
        "evidence_ids": ["EV-H003", "EV-H004B"], "owner": "mother",
        "notes": "120/250 日窗口需 2027；先补退市样本与 PIT 数据",
    },
    {
        "id": "ACT-H006-P2", "program_id": "H-006", "priority": 2,
        "title": "Phase 2 复核：补退市样本/PIT 行业/历史 ST 后复跑；按预注册判定 shadow/reject/继续",
        "evidence_ids": ["EV-H006-P2"], "owner": "mother",
        "notes": "当前快照仅 active（survivorship bias）；不改 S-BASE-v1，不接真实账户",
    },
)


def _num(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _pp(value: Any) -> str:
    return f"{float(value) * 100:+.2f}pp" if _num(value) else "NA"


def _ci(value: Any) -> str:
    if (isinstance(value, (list, tuple)) and len(value) == 2
            and all(_num(v) for v in value)):
        return f"[{float(value[0]) * 100:+.2f},{float(value[1]) * 100:+.2f}]pp"
    return "NA"


def _horizon(rep: dict, key: str, horizon: int) -> dict:
    block = rep.get(key) or {}
    if not isinstance(block, dict):
        return {}
    val = block.get(str(horizon))
    if val is None:
        val = block.get(horizon)
    return val if isinstance(val, dict) else {}


def _top_date(pairs: Any) -> str:
    if isinstance(pairs, (list, tuple)) and pairs:
        first = pairs[0]
        if isinstance(first, (list, tuple)) and len(first) >= 2:
            return f"{first[0]}({first[1]})"
    return "NA"


def h006_conclusion(rep: dict) -> str:
    funnel = rep.get("funnel") or {}
    val = rep.get("validation") or {}
    sector = rep.get("sector") or {}
    vintage = rep.get("vintage") or {}
    failures = funnel.get("first_failure") or {}
    top_fail = next(iter(failures.items()), None)
    sens = vintage.get("latest_field_sensitivity") or {}
    parts = [
        f"H-006 Phase 0 只读漏斗诊断：初筛 {rep.get('prefilter_passers')} → "
        f"7门通过 {funnel.get('passed')}（{funnel.get('pass_rate_pct')}%）；"
        f"与生产一致性 exact={val.get('exact')}"
        f"（{val.get('matched')}/{val.get('screening_result_rows')}）",
        (f"首个失败门最多：{top_fail[0]} {top_fail[1]}"
         if top_fail else "首个失败门：无数据"),
        f"行业前5占比 {sector.get('candidates_top5_share_pct')}%→"
        f"{sector.get('passers_top5_share_pct')}%",
        f"字段期间 {_top_date(vintage.get('matched_report_dates_top'))} vs "
        f"最新披露 {_top_date(vintage.get('latest_report_dates_top'))}；"
        f"最新期敏感性通过 {sens.get('passed')}（仅诊断）",
        "仅诊断，不改 S-BASE-v1 阈值/评分/仓位。",
    ]
    return "；".join(parts)


def collect_h006(db_path: str | Path, asof: str | None = None,
                 config: dict | None = None,
                 config_path: str | Path | None = None) -> dict:
    from scripts import h006_funnel_diagnostics as h006
    kwargs: dict[str, Any] = {}
    if asof:
        kwargs["asof"] = asof
    if config is not None:
        kwargs["config"] = config
    if config_path is not None:
        kwargs["config_path"] = config_path
    rep = h006.run_diagnostics(Path(db_path), **kwargs)
    cmd = f"python scripts/h006_funnel_diagnostics.py --db {db_path}"
    if rep.get("asof"):
        cmd += f" --asof {rep['asof']}"
    if config_path is not None:
        cmd += f" --config {config_path}"
    return {
        "id": "EV-H006-P0", "program_id": "H-006",
        "kind": "funnel-diagnostic", "asof": rep.get("asof"),
        "status": "diagnostic", "conclusion": h006_conclusion(rep),
        "metrics": rep,
        "script": "scripts/h006_funnel_diagnostics.py",
        "command": cmd, "data_source": str(db_path),
        "artifacts": ["docs/h-006-a-share-potential.md",
                      "docs/h-006-phase0-20261219.md"],
        "next_action_ids": ["ACT-H006-P11", "ACT-H006-P12", "ACT-H006-P13"],
    }


def h004b_conclusion(rep: dict) -> str:
    vq20 = _horizon(rep.get("models", {}).get("value_quality", {}),
                    "horizons", 20)
    vq60 = _horizon(rep.get("models", {}).get("value_quality", {}),
                    "horizons", 60)
    c20 = (vq20.get("bucket_coef") or {}).get("80-90")
    ci20 = (vq20.get("bucket_ci95") or {}).get("80-90")
    c60 = (vq60.get("bucket_coef") or {}).get("80-90")
    ci60 = (vq60.get("bucket_ci95") or {}).get("80-90")
    return (
        "H-004b 完整控制（EP/BP/ROE/毛利/净利/低负债+规模/行业/日期）"
        f"80-90 档：20日 {_pp(c20)}（CI {_ci(ci20)}）、"
        f"60日 {_pp(c60)}（CI {_ci(ci60)}）；非估值/质量代理，"
        "样本内线索，不改 S-BASE-v1。"
    )


def collect_h004b_json(rep: dict, source_path: str = "") -> dict:
    if not isinstance(rep, dict) or not rep.get("models"):
        raise ValueError("H-004b JSON 缺少 models")
    return {
        "id": "EV-H004B", "program_id": "H-004", "kind": "control-study",
        "asof": None, "status": "inconclusive",
        "conclusion": h004b_conclusion(rep),
        "metrics": rep,
        "script": "scripts/h004b_bucket_controls.py",
        "command": "python scripts/h004b_bucket_controls.py --json"
                   + (f"  # source={source_path}" if source_path else ""),
        "data_source": rep.get("db") or source_path or "study snapshot",
        "artifacts": ["docs/h-004b-20261219.md"],
        "next_action_ids": ["ACT-H004-PIT"],
    }


def h003_conclusion(rep: dict) -> str:
    corr = rep.get("correlations") or {}
    nd20 = _horizon(rep, "neutralized_date_fe", 20)
    bn20 = _horizon(rep, "bucket_neutral", 20)
    coefs = bn20.get("coef") or {}
    return (
        "H-003/H-004 初步：评分与20/60日超额相关 "
        f"{corr.get('score_excess_20')}/{corr.get('score_excess_60')}；"
        "日期FE中性后20日 score beta/SD="
        f"{nd20.get('score_beta_per_sd')} CI={nd20.get('score_ci95')}；"
        f"分桶80-90(20日)={coefs.get('80-90')}；"
        "样本内线索，不改 S-BASE-v1。"
    )


def collect_h003_json(rep: dict, source_path: str = "") -> dict:
    if not isinstance(rep, dict) or "score_buckets" not in rep:
        raise ValueError("H-003 JSON 缺少 score_buckets")
    return {
        "id": "EV-H003", "program_id": "H-003", "kind": "backtest",
        "asof": None, "status": "inconclusive",
        "conclusion": h003_conclusion(rep),
        "metrics": rep,
        "script": "scripts/value_strategy_study.py",
        "command": "python scripts/value_strategy_study.py --json"
                   + (f"  # source={source_path}" if source_path else ""),
        "data_source": rep.get("db") or source_path or "study snapshot",
        "artifacts": ["docs/h-003-preliminary-20261213.md"],
        "next_action_ids": ["ACT-H004-PIT"],
    }


def _pct(v) -> str:
    return f"{float(v) * 100:+.2f}%" if _num(v) else "NA"


def _ci_pct(ci) -> str:
    if isinstance(ci, (list, tuple)) and len(ci) == 2 \
            and all(_num(x) for x in ci):
        return f"[{float(ci[0]) * 100:+.2f}%,{float(ci[1]) * 100:+.2f}%]"
    return "NA"


def h006_study_conclusion(rep: dict) -> str:
    verdicts = rep.get("verdicts_250d") or {}
    parts = []
    for key, label in (("H-006a", "小盘(剔微盘)-大盘"), ("H-006b", "深回撤-浅回撤"),
                       ("H-006c", "小盘内质量价值多空")):
        p = (((rep.get("results") or {}).get(key) or {})
             .get("portfolio") or {}).get("250") or {}
        parts.append(
            f"{key} {label} 250日 {_pct(p.get('diff'))}"
            f"（CI95 {_ci_pct(p.get('ci95'))}，两半 {p.get('halves')}；"
            f"{verdicts.get(key, 'NA')}）")
    return (
        "H-006 Phase 2 首轮 PIT 面板（active-only，survivorship bias）："
        + "；".join(parts)
        + "；均不改 S-BASE-v1/不 adopt，需补退市/PIT 行业/历史 ST 后复核。"
    )


def _study_evidence_status(verdicts: dict) -> str:
    vals = list((verdicts or {}).values())
    if vals and all(str(v).startswith("rejected") for v in vals):
        return "rejected"
    if any(str(v).startswith("shadow_candidate") for v in vals):
        # 仍带 survivorship bias，不写成 supported；保留研究候选状态。
        return "diagnostic"
    return "inconclusive"


def collect_h006_study_json(rep: dict, snapshot_path: str = "") -> dict:
    if not isinstance(rep, dict) or "results" not in rep \
            or "verdicts_250d" not in rep:
        raise ValueError("H-006 study JSON 缺少 results/verdicts_250d")
    snap = rep.get("snapshot") or {}
    src = snapshot_path or snap.get("path") or "h006-pit snapshot"
    return {
        "id": "EV-H006-P2", "program_id": "H-006", "kind": "pit-study",
        "asof": None, "status": _study_evidence_status(rep.get("verdicts_250d")),
        "conclusion": h006_study_conclusion(rep),
        "metrics": rep,
        "script": "scripts/h006_pit_study.py",
        "command": (f"python scripts/h006_pit_study.py --snapshot {src} --json"
                    if snapshot_path else "python scripts/h006_pit_study.py --json"),
        "data_source": src,
        "artifacts": ["docs/h-006-a-share-potential.md",
                      "docs/h-006-phase0-20261219.md"],
        "next_action_ids": ["ACT-H006-P2"],
    }


def load_json(path: str | Path) -> dict:
    with Path(path).open(encoding="utf-8") as f:
        return json.load(f)


def seed_actions(ledger) -> dict:
    inserted, existing = [], []
    for spec in ACTION_SEEDS:
        row, new = ledger.seed_action(dict(spec))
        (inserted if new else existing).append(row["id"])
    return {"inserted": inserted, "existing": existing}
