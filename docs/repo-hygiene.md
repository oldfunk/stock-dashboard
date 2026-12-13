# 仓库提交卫生（2026-12-12）

> 目标：远端仓库只放**代码、测试、文档、部署脚本**。本地数据/密钥/运行时产物
> 永远不进 git；发布前自动检查。

## 1. 绝不提交（必须被 `.gitignore` 覆盖）

| 类别 | 例子 |
|---|---|
| 密钥 | `secrets.local.json`、`*.bak` 密钥、`admin_token`、API Key |
| 账本/行情库 | `data.db`、`paper_account.db`、`*.sqlite` |
| 日志 | `logs/`、`*.log` |
| 备份 | `backups/`、`*.bak`、`*.bak-*` |
| 运行时状态 | `var/`、状态目录、锁文件 |
| 本机配置 | `config.local.yaml`、`strategy.local.yaml`、`agent.local.yaml`、`engine.local.yaml` |
| 缓存 | `__pycache__/`、`.pytest_cache/`、`.ruff_cache/`、`node_modules/` |

例外：`paper_trading/llm/secrets.py` 是源码（密钥管理），不是密钥文件。

## 2. 提交前检查

```bash
python scripts/repo_hygiene.py --strict
```

- 无输出 `OK` 才能提交；
- `--strict` 同时要求“没有未提交的已跟踪改动”；
- 发布门禁 `deploy/release-gate.sh` 已内置该检查，失败即 NO-GO。

## 3. 远端分支/标签

- 已合并进 `main` 的 `worker/*`、`nightly/*` 等历史分支可删除；
- 未合并分支（可能有未完成工作）保留；
- 版本标签只增不改；发布用 `vX.Y.Z` tag + GitHub Release；
- 子项目与母项目同版本；母项目 vendor 用同一个 tag。

## 4. 本地信息怎么放

- DB/日志/备份/`var/` 放工作区，`.gitignore` 忽略即可，不需要删除；
- 实例差异放 `strategy.local.yaml` / `agent.local.yaml` / `engine.local.yaml`；
- 不要把“本机能跑”的配置提交成默认配置；
- 默认 `config.yaml` 只放可复现的默认策略。

## 5. 发布流程（固定）

1. `python scripts/repo_hygiene.py --strict` 通过；
2. `git status` 干净；
3. 全量测试；
4. `bash deploy/release-gate.sh` GO；
5. bump 版本 + 写 release notes；
6. tag + push；GitHub Release；
7. vendor 母项目 + 两实例 verify；
8. 发布后观察一个交易日。

## 6. 2026-12-12 清理记录

- 子项目远端已合并的 43 个历史分支已删除；保留未合并的 3 个；
- 本地 `secrets.local.json`、`data.db`、`paper_account.db`、`logs/`、
  `backups/`、`var/`、`run_t104b.txt` 等均已被 `.gitignore` 忽略，
  不在 `git ls-files`；
- 无密钥历史提交（`git log --all -- secrets.local.json` 为空）；
- 当前 `git ls-files` 457 个文件，最大 1.4MB（文档截图），无 >5MB 文件。
