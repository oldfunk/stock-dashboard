# 仓库提交卫生与本地/远端边界（2026-12-12）

> 目的：提交前判断“什么该进远端、什么只能留本地”，并定期整理已提交内容。
> 结论：当前 tracked 文件里**没有真实密钥、运行库、备份、日志**；已补齐 `.gitignore` 缺口。历史提交中也未发现 `.env` / `secrets.local.json` / `config/local.yaml` / DB 文件。

## 1. 审计记录（2026-12-12）

检查命令：

```bash
git status --short
git ls-files | grep -Ei 'secret|\.env|local\.yaml|\.db$|backups/|logs/|var/|\.key$|deploy\.local'
git log --all --name-only --diff-filter=A | grep -Ei ...
git grep -nE 'nvapi-|sk-[A-Za-z0-9]{16,}'
git ls-tree -r -l HEAD | sort -k4 -n | tail
```

结果：

- tracked 里只有 `.env.example`（占位）和 `paper_trading/paper_trading/llm/secrets.py`（密钥管理代码，不含 Key）；
- 历史新增文件里没有 `.env`、`secrets.local.json`、`config/local.yaml`、`deploy.local.md`、`paper_account.db`、`data.db`、`stock_dashboard.db`；
- `git grep` 仅命中测试占位 `nvapi-NEW-KEY` / `nvapi-BAD`，不是真实 Key；
- 最大的 tracked 文件是截图/代码（1.4MB 图片、~200KB 代码），没有 DB/备份；
- `paper_trading/` 子目录 `.gitignore` 已覆盖 `data.db`、`paper_account.db`、`*.db`、`var/`、`logs/`、`secrets.local.json`。

## 2. 提交边界

| 类型 | 例子 | 远端 |
|---|---|---|
| 源码/测试/脚本/模板 | `src/`、`tests/`、`scripts/`、`config/config.yaml`、`config/strategies.yaml` | 提交 |
| 文档/研究备忘录 | `docs/`、`README`、release notes | 提交 |
| 示例配置 | `.env.example`、`config` 模板 | 提交 |
| 真实密钥/令牌 | `.env`、`secrets.local.json`、`admin_token`、API Key | **绝不** |
| 本机配置覆盖 | `config/local.yaml`、`paper_trading/config.yaml` 运行时覆盖、`deploy.local.md` | **绝不** |
| 运行库/账本 | `data/db/*.db`、`paper_trading/data.db`、`paper_account.db` | **绝不** |
| 备份/日志/临时 | `backups/`、`paper_trading/backups/`、`logs/`、`var/`、`*.bak-*` | **绝不** |
| 大文件/生成物 | 数据导出、缓存、`__pycache__`、`.venv` | **绝不** |

## 3. 提交前检查清单

1. `git status --short`：确认没有运行库/备份/本地配置混入；
2. `git diff --cached --name-only`：逐项看路径；
3. `python scripts/precommit_check.py`：路径/密钥/大文件闸；
4. `git diff --cached --check`：空白/冲突标记；
5. 涉及策略：先有 `docs/strategy-research-protocol.md` 的研究备忘录；
6. 推送前确认远端/本地分支：`git status -sb`，不要从生产机 push。

## 4. 已提交内容的整理原则

- 发现本地文件被 tracked：先 `git rm --cached <path>` + 加入 `.gitignore` + 提交；**不删除本地文件**。
- 发现真实密钥被提交：先**轮换密钥**，再评估是否重写历史；历史重写需用户明确同意，不能静默做。
- 发现大文件/生成物：评估是否需要在历史中保留；必要时用 `git filter-repo`（需用户同意）。
- 当前没有需要重写历史的情况；`.hermes/plans/...` 是计划文档，保留。

## 5. 本次 `.gitignore` 补齐

- `/backups/`
- `/paper_trading/backups/`
- `/config/*.bak-*`
- `/paper_trading/config.yaml.bak-*`
- `/paper_trading/secrets.local.json.bak-*`
- `/data.db`

## 6. 生产与远端的分叉

生产 `:8081` 现在有子项目本地 v0.12.42（双实例分工/价值手册），与母项目 `origin/main` 分叉。按 2026-12-12 边界：

- 子项目代码/策略由子项目管理，母侧不强行 reset；
- 母侧只维护 vendor tag、只读桥契约、verify/health 接口；
- 母项目文档/研究仍从本地开发机 push；生产拉取前先确认分叉，不能在生产机上 `git reset` 掉子项目工作。
