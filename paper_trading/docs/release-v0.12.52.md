# v0.12.52 发布说明：verify-instance 在无 venv 第二实例上的底座判断修复

> 发布：2026-12-19。v0.12.51 已修复 verify-instance 的 bash 命令替换 heredoc
> 坑，但 :8081 vendor 根没有 `venv`/`.venv`，脚本回退到系统 `python3`；
> EXECUTOR 判断块导入 `integration.rq_engine.ledger` 会经 `rq_engine/__init__.py`
> 引入 numpy，系统 python3 未装 numpy → 异常被吞后仍打印 unknown/WARN。

## 1. 修复

- `deploy/verify-instance.sh` EXECUTOR 判断块改为只导入轻量的
  `paper_trading.engine.config.load_engine_config`，按同一语义（缺省 rqalpha、
  `legacy|rqalpha` 合法，其余 unknown）判断，不依赖 numpy/rq_engine 包初始化；
- 功能回归测试注释说明（Linux 生产 gate 下执行 rqalpha/legacy 两配置）；
- 无其它行为改动。

## 2. 验证与发布结果

- 全量：<待回填>；
- :8080 release-gate：<待回填>；verify-instance（expect 0.12.52）：<待回填>；
- :8081 按 tag 干净 vendor（母仓 <待回填>）：母 gate <待回填> / vendor <待回填>；
  verify-instance（expect 0.12.52）<待回填>（应显示 `[INFO] engine.executor=rqalpha`
  与 `[OK] cron: rq tick（本实例 ...）`）。
