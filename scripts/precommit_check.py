#!/usr/bin/env python3
"""提交卫生检查（2026-12-12）。

默认检查 staged 文件；`--all-tracked` 检查全部 tracked 文件（供 gate 使用）。
拦截：密钥/本地配置/运行库/备份/日志/生成物/超大文件。

用法：
  python scripts/precommit_check.py
  python scripts/precommit_check.py --all-tracked
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MAX_BYTES = 5 * 1024 * 1024

_SECRET_RE = re.compile(
    r"(nvapi-[A-Za-z0-9_-]{20,}|sk-[A-Za-z0-9]{20,}|"
    r"ghp_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16}|"
    r"-----BEGIN (?:RSA |OPENSSH |EC )?PRIVATE KEY-----)"
)
_FORBIDDEN_BASENAMES = {
    ".env", "secrets.local.json", "local.yaml", "deploy.local.md",
    "environment.json",
}
_FORBIDDEN_SEGMENTS = {"backups", "logs", "var", "__pycache__", ".venv", "venv"}
_ALLOW = {".env.example"}


def forbidden_reason(path: str) -> str | None:
    # 只去掉 ./ 前缀，不能 lstrip("./")：那会把 .env 变成 env。
    p = path.replace("\\", "/")
    while p.startswith("./"):
        p = p[2:]
    p = p.lstrip("/")
    name = p.rsplit("/", 1)[-1]
    if p in _ALLOW or name in _ALLOW:
        return None
    if name in _FORBIDDEN_BASENAMES and (
            name != "local.yaml" or p.endswith("config/local.yaml")):
        return f"本地配置/密钥文件：{p}"
    if name.endswith((".db", ".sqlite", ".sqlite3", ".db-wal", ".db-shm",
                      ".db-journal", ".bak")):
        return f"运行库/备份：{p}"
    if "config.yaml.bak-" in name or "secrets.local.json.bak-" in name:
        return f"本地配置备份：{p}"
    parts = p.split("/")
    if any(part in _FORBIDDEN_SEGMENTS for part in parts[:-1]):
        return f"运行时目录：{p}"
    return None


def secret_hits(text: str) -> list[str]:
    return sorted(set(m.group(0) for m in _SECRET_RE.finditer(text)))


def _git(*args: str) -> str:
    return subprocess.check_output(["git", *args], cwd=ROOT, text=True)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="提交卫生检查")
    ap.add_argument("--all-tracked", action="store_true")
    args = ap.parse_args(argv)

    if args.all_tracked:
        paths = [p for p in _git("ls-files").splitlines() if p.strip()]
    else:
        paths = [p for p in _git(
            "diff", "--cached", "--name-only", "--diff-filter=ACMR"
        ).splitlines() if p.strip()]
    if not paths:
        print("提交卫生检查：没有待检查文件")
        return 0

    errors = []
    for path in paths:
        reason = forbidden_reason(path)
        if reason:
            errors.append(reason)
            continue
        try:
            if args.all_tracked:
                raw = (ROOT / path).read_bytes()
            else:
                raw = subprocess.check_output(
                    ["git", "show", f":{path}"], cwd=ROOT)
                if raw is None:
                    raw = b""
            if len(raw) > MAX_BYTES:
                errors.append(f"超大文件（>{MAX_BYTES // 1024 // 1024}MB）：{path}")
            text = raw.decode("utf-8", errors="ignore")
            hits = secret_hits(text)
            if hits:
                errors.append(f"疑似密钥：{path} -> {', '.join(hits[:3])}")
        except (OSError, subprocess.CalledProcessError):
            errors.append(f"无法读取：{path}")

    if errors:
        print("提交卫生检查失败：")
        for e in errors:
            print("  -", e)
        return 1
    print(f"提交卫生检查通过：{len(paths)} 个文件")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
