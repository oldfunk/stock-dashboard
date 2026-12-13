#!/usr/bin/env python3
"""仓库卫生检查：禁止把本地数据/密钥/运行时产物提交进 git。

发布门禁与日常提交前都可跑：
    python scripts/repo_hygiene.py
    python scripts/repo_hygiene.py --strict   # 有未提交改动也失败

检查的是“git 已跟踪文件”，不删除本地文件；本地数据只要被 .gitignore
忽略就可以继续放在工作区。
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MAX_TRACKED_BYTES = 5 * 1024 * 1024

#: 路径正则：命中即视为不该跟踪
FORBIDDEN = [
    (r"(^|/)secrets\.local\.json$", "本地密钥文件"),
    (r"(^|/)secrets\.json$", "本地密钥文件"),
    (r"(^|/)secrets\.local\.json\..*$", "密钥备份"),
    (r"\.(db|sqlite|sqlite3)$", "账本/行情数据库"),
    (r"(^|/)logs?/", "日志目录"),
    (r"(^|/)backups?/", "备份目录"),
    (r"(^|/)var/", "运行时状态目录"),
    (r"\.log$", "日志文件"),
    (r"(^|/)config\.local\.yaml$", "本机配置"),
    (r"(^|/)strategy\.local\.yaml$", "本机策略配置"),
    (r"(^|/)agent\.local\.yaml$", "本机 agent 配置"),
    (r"(^|/)engine\.local\.yaml$", "本机引擎配置"),
    (r"\.bak($|[-.])", "备份文件"),
    (r"\.tmp$", "临时文件"),
    (r"(^|/)__pycache__/", "Python 缓存"),
    (r"(^|/)\.pytest_cache/", "pytest 缓存"),
    (r"(^|/)node_modules/", "node 依赖"),
]

#: 允许的“名字像敏感文件但不是”的源码路径
ALLOW = {
    "paper_trading/llm/secrets.py",
}

#: 明显的密钥原文模式（只报高置信度）
SECRET_RE = re.compile(r"(sk-[A-Za-z0-9]{20,}|admin_token\s*[:=]\s*['\"][A-Za-z0-9_-]{20,})")


def _git(*args: str) -> str:
    p = subprocess.run(["git", *args], cwd=str(ROOT),
                       capture_output=True, text=True)
    if p.returncode != 0:
        raise RuntimeError((p.stderr or p.stdout or "git failed").strip())
    return p.stdout


def _tracked() -> list[str]:
    return [x for x in _git("ls-files", "-z").split("\0") if x]


def check() -> dict:
    errs: list[dict] = []
    warns: list[dict] = []
    files = _tracked()
    for f in files:
        if f in ALLOW:
            continue
        for pat, why in FORBIDDEN:
            if re.search(pat, f):
                errs.append({"check": "forbidden_path", "path": f, "why": why})
                break
        try:
            size = (ROOT / f).stat().st_size
            if size > MAX_TRACKED_BYTES:
                errs.append({"check": "large_tracked_file", "path": f,
                             "size": size})
        except OSError:
            pass
        try:
            text = (ROOT / f).read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        if f.endswith((".py", ".md", ".yaml", ".yml", ".json", ".sh")):
            m = SECRET_RE.search(text)
            if m:
                errs.append({"check": "secret_pattern", "path": f,
                             "match": m.group(0)[:12] + "…"})
    # 工作区是否有未提交的已跟踪改动
    dirty = [x for x in _git("status", "--porcelain").splitlines()
             if x.strip() and not x.startswith("??")]
    if dirty:
        warns.append({"check": "dirty_tracked", "detail": dirty[:20]})
    if not (ROOT / ".gitignore").exists():
        errs.append({"check": "missing_gitignore"})
    return {"ok": not errs, "tracked": len(files),
            "errors": errs, "warnings": warns,
            "note": "只检查 git 跟踪文件；本地数据在 .gitignore 下可保留"}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--strict", action="store_true",
                    help="有未提交的已跟踪改动也失败")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    out = check()
    if args.strict and out["warnings"]:
        out["ok"] = False
    if args.json:
        print(json.dumps(out, ensure_ascii=False, indent=2))
    else:
        for e in out["errors"]:
            print(f"[FAIL] {e}")
        for w in out["warnings"]:
            print(f"[WARN] {w}")
        print("OK" if out["ok"] else "NOT-CLEAN")
    return 0 if out["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
