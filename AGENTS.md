# AGENTS.md

AI 驱动的 A 股价值投资选股看板。工作日 15:30 后自动跑完全市场约 5500 只股票，经 7 条门规筛选输出候选池 ≤20 只（AI 分析用用户自带 Key 在面板触发：`/llm` 配置 + 队列执行，详见账本 M5）。生产实例部署于生产服务器（端口 9527，部署目标见本地 `deploy.local.md`，该文件不入库）。

## 运行

```bash
python -m src.main serve    # Web + 内置调度器（默认）
python -m src.main run      # 执行一次采集 + 筛选（不含 AI 分析）
```

测试门禁：**本机不跑 pytest**（只做编辑/commit/文本扫描）；全仓验证在生产 worktree 跑 `bash scripts/gate.sh`（见 `docs/development-workflow.md`）。**分层**：母项目用例权威强制，vendor 用例记录不阻塞；基线只升不降，下限记录 `scripts/gate-baseline.txt` / `scripts/gate-baseline-vendor.txt` 由 gate.sh 自动强制。

## 技术栈

Python 3.10+ · FastAPI + Jinja2 · SQLite (WAL) · AKShare + 腾讯行情 · AI 分析用用户自带 Key（`/llm` 页配置模型；免费通道已死；外部程序兼容见 `docs/agent-api.md`）· 内置 scheduler daemon 线程。

## 架构

`src/` 分层：`collector/`（数据采集）→ `screener/`（7 门规筛选 + 五维打分）→ `analyzer/`（本地分析代码，pipeline 已停用触发，仅手动脚本可用）→ `web/`（FastAPI 展示）；另有 `outcome_service.py`（周六基准/前向收益维护）。模块边界禁令见 `docs/architecture.md` §3。数据源注册表 S1–S10 及三条铁律见 `docs/architecture.md` §5。

## 硬规则

- 零 emoji（仅允许 → ↑ ↓ ✓ 排版符号）
- 每次迭代只做一件小而实的事，禁止改多个无关模块
- `collector/` `screener/` `analyzer/` 改动必须附单测
- 全仓 pytest 零失败（基线只升不降）
- 开发与测试分离：本机只做编辑、commit、文本扫描，不跑 pytest；全仓验证一律在生产服务器 `gate.sh` 执行
- 禁删 S1–S10 适配函数（除非替代 + 单测同 commit）
- 提交信息中文，写清「改了什么 + 为什么」
- 投资策略/因子/仓位/卖出规则改动前必须有研究备忘录（`docs/strategy-research-protocol.md`）：至少 2 篇 A/B 级研究 + 可测量代理 + PIT/回测计划；C/D 级（书籍/名言/媒体）只能提假设，不能直接进自动交易。策略版本变更（如 `S-BASE-v1`）必须留证据。
- 提交前必须运行 `python scripts/precommit_check.py`。真实密钥/`.env`/`secrets.local.json`/`config/local.yaml`/`deploy.local.md`/DB/备份/日志/`var/` 一律不得进远端；发现已 tracked 先 `git rm --cached` + 加 `.gitignore`，真实密钥先轮换，历史重写需用户明确同意。
- 子项目边界：母项目拥有价值策略、分析、报告；子项目按契约做 `:8081` 执行/适配；母侧不代调子项目策略、不追每个 tag，只维护 vendor tag/只读桥/verify 接口。
- 验证声明必须精确：手动分步验证 ≠ live 验证通过。任何"验证通过"必须附带实际执行的命令和输出作为证据，不能夸大验证范围。主动验证所有风险点，而非选择性验证。
- 任务颗粒度必须细化到"单一可验证步骤"：复合任务必须拆分为独立子任务，每个子任务有明确的完成标准和验证命令。
- 所有任务完成后必须自动执行收尾流程（无需用户提醒）：1) 推送 nightly 分支；2) 生产 worktree 跑 `bash scripts/gate.sh` 全绿（母项目权威 + vendor 记录）；3) 更新 handoff.md；4) 更新迭代日志。**发布期**（每周一次，或一个功能完成时）才执行 `bash scripts/deploy.sh`（推 nightly → 生产 worktree 门禁，绿了才合 main → 生产同步 + 按需重启 + 健康检查；部署目标读本地 `deploy.local.md` 的 KEY=VALUE 块）。见 `docs/development-workflow.md`。
- 环境差异必须验证：PC 上测试通过 ≠ 生产服务器上能跑。涉及生产服务器的改动必须在生产服务器上实际执行验证，不能只在 PC 上跑测试就声称完成。
- 文档更新是交付物的一部分：交接文档和迭代日志必须与代码同步更新，不能作为可选步骤。

## 开工与交接

开工前必须先读 `docs/handoff.md` + `docs/iteration-log.md`（索引）+ 最新月账本 `docs/iteration-log/YYYY-MM.md` + `docs/architecture.md`；历史按月查，不整本加载；预算 ≤120KB / handoff ≤100 行（`python scripts/check_context_budget.py`）。

收工后：重写 `docs/handoff.md` 三段（最后状态 + 下一步方向 + 已知隐患；历史交接追加到 `docs/handoff-archive-2026.md`），在 `docs/iteration-log/YYYY-MM.md` 当前月追加当日条目（日期标题 + 改了什么 / 为什么 / 验证）。

## Git 工作流

1. `git fetch origin && git rebase origin/main` 拉平上游
2. 在 `nightly/YYYYMMDD` 分支上 commit
3. `git push origin HEAD`（先推 nightly 分支留痕）
4. 合并：ff 合并入 main 并 `git push origin main`（2026-09-27 起用户长期授权直接合并/推送，无需逐次批准）；多日累积在同一 nightly 分支，审计时 `git log origin/main..HEAD --stat`
5. 子项目更新（单向 tag 流，详见 `docs/subproject-protocol.md`）：`git subtree pull --prefix=paper_trading paper-upstream <tag> --squash`（只跟 tag，不跟 main；`paper_trading/` 内文件绝不手改，hotfix 例外见协议 §5）。接缝 bug 母修、域内 bug 提 Issue 等 tag。
   **发布权归子方**：不推 `paper-trading` 的 main、不打 tag、不发 GitHub Release、不改它的版本号；母方只提 feature 分支 + PR（2026-11-23 越权教训）。

**绝不**：在本地 main 上直接 commit（合并的 ff 前进除外）；手改 `paper_trading/` 内任何文件（上游漂移则以后 pull 冲突）。合并后同步生产服务器并验证运行（`git pull` + gate + 改 routes/模板/采集则重启 `stock-dashboard.service` + 确认运行正常）。

**推送一律从本地开发机发起**（用户约定，2026-11-17）：生产服务器 nec **只 `git pull`、绝不 push**（它虽有 origin 的 push 权限，但推送到远端只会从本地做，更干净、可审计）。nec 上不得留未提交改动——那会挡住 `git pull`（曾因手动 scp 改动静默失败，导致部署没生效）；pull 后必须核对 `git log --oneline -1` 确认真的前进。

## 冒烟测试

改完代码后在生产服务器冒烟（本地环境不全，验证以生产服务器为准；改动先同步到生产服务器；目标值见 `deploy.local.md`）：`ssh <生产服务器> "cd <部署目录> && .venv/bin/python -c 'import 改动的模块'"` 确认无 import 错误。

## 文档

单一事实源：docs/architecture.md（架构真相源）、docs/iteration-log.md（月账本索引）+ docs/iteration-log/YYYY-MM.md（迭代进程账）、docs/roadmap.md（总路线）。

### 文档约定

0. **先看 `docs/README.md` 的文档地图**：真相源 / 规程 / 设计 / 快照报告四类；引用报告里的数字前先确认它属于哪一类。
1. 文档放 `docs/`，文件名英文小写连字符（如 agent-api.md）
2. 格式跟随现有文档（参考 architecture.md），勿自创版式：`> 创建：日期 · 上游：来源 · 状态：…` 头部元信息行 + `## N.` 编号章节；表格、代码块按需
3. 新文档先在 `nightly/*` 分支起草，长期授权下可直接合并（历史要求用户批准的写法已废止）
4. 不重复维护：同一信息只写一处，其他文件引用链接
