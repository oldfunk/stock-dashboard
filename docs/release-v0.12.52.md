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

- 全量：Windows 本地 **1314 passed / 15 skipped**（Linux 生产 gate **1315 passed / 14 skipped**，见下）；
- :8080 release-gate：**GO**（**1315 passed / 14 skipped**，repo hygiene PASS、ops check PASS
  red=[]/warn=`qfq`、m3 daily-check red=0、data 门禁 PASS、面板五接口 200）、
  重启后 health 200；verify-instance（expect 0.12.52）：**PASS**
  （`[INFO] engine.executor=rqalpha`、`[OK] cron: rq tick（本实例 /home/nec/paper-trading）`）；
- :8081 按 tag 干净 vendor（母仓 `6038044`，vendor squash `262ae72`/`85f9734`）：
  母 gate **1737 passed**（下限 1737）/ vendor **1315 passed / 14 skipped**
  （下限 1315）；verify-instance（expect 0.12.52）：**PASS**
  （`[INFO] engine.executor=rqalpha`、`[OK] cron: rq tick（本实例
  /home/nec/stock-dashboard/paper_trading）`、`/api/health healthy=true`）；
  重启 health 200、`m3 daily-check` red=0（warn=周末 plan_chain/heartbeat）、
  `ops check` red=[]/warn=[]、vendor 版本 0.12.52。
