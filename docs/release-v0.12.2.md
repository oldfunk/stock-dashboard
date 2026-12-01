# v0.12.2 发布说明

> 发布：2026-12-01。补丁版本：修复第二实例（合并树 `:8081`）没有分时/盘中
> 盈亏的部署缺口（母项目 issue #9）。

## 问题

第二实例有交易记录、持仓、成交，但：

- `/api/intraday` 返回 `available=false`、`series=[]`；
- `/api/overview` 的 `today_pnl=null`、`prices_ready=false`。

根因不是行情源（`/api/quotes` 有当日实时价），而是**盘中分钟线没有入库**：

- `deploy/m3_minute_intraday.sh` 写死独立实例 `/home/nec/paper-trading`
  与 `rq-engine` venv，第二实例无法直接复用；
- `deploy/install-instance-cron.sh` 只装三条 cron（开盘/收盘/日历），
  不装分钟采集；
- 面板/巡检把"未启用分时采集"和"已启用但今日无数据"混成同一个提示，
  看起来像交易故障。

## 修复

- **脚本实例化**：`m3_minute_intraday.sh` 支持 `PT_ROOT` / `PT_PY` /
  `PT_DATA_DB` / `PT_SYMBOLS`，默认仍为独立实例；第二实例一条命令即可用。
- **cron 安装器**：`install-instance-cron.sh` 增加第 4 条分钟采集
  （`MINUTE=1` 默认安装，`MINUTE=0` 关闭），`--check` 一并核对；缺行
  `exit 1`。
- **配置显式化**：`data.intraday_enabled`（`auto`/`true`/`false`，默认
  `auto`）。`auto` = 有 minute 心跳或本地分钟线存量为启用；`false` 表示
  主动不装。
- **面板区分**：`/api/intraday` 与 `/api/overview` 增加
  `intraday_enabled`，未启用时提示"未启用分时采集……这不是交易故障"，
  不再和"采集失败"混在一起。
- **巡检**：`ops check` 新增 `intraday` 项：
  - `false`/未检出 → `skip`（不判红、不当作故障）；
  - `true` 但心跳缺失/超阈值 → `warn`（非 `red`，不阻断交易）；
  - 非采集时段显示 `已启用（当前非采集时段）`。
- **文档**：`docs/second-instance.md` 改为"四条 cron（最小集）"，补充
  分时采集的安装、核对与关闭方式。

## 第二实例安装（母项目合并树）

```sh
cd /home/nec/stock-dashboard/paper_trading
PT_ROOT=$PWD PT_PY=../.venv/bin/python PT_DATA_DB=$PWD/data.db \
  bash deploy/m3_minute_intraday.sh

# 或让安装器一起补第 4 条 cron
INSTANCE_DIR=$PWD PYTHON=../.venv/bin/python MINUTE=1 \
  sh deploy/install-instance-cron.sh
sh deploy/install-instance-cron.sh --check
```

验证：

```sh
curl -s http://127.0.0.1:8081/api/intraday | head -c 300   # available=true
curl -s http://127.0.0.1:8081/api/overview  | head -c 300   # prices_ready=true
```

## 测试

- `tests/test_intraday_config_t136.py`：6 项（配置 true/false/auto、
  存量分钟线自动识别、未启用/已启用但无数据的提示口径）。
- `tests/test_ops_t126.py`：新增 3 项（未启用 → skip、启用但心跳过期 →
  warn、启用且正常 → green）。
- `tests/test_security_t120.py`：fixture 在 POSIX 上补 `0600`，修复 Linux
  `release-gate` 暴露的平台差异（Windows 只 warn，Linux 要求 0600）。
- 全量测试：**1120 passed / 13 skipped**。

## 边界

- 不改撮合、账本、策略与交易路径；
- 分时缺失**不阻断**交易，只影响面板"今日分时/盘中估算"；
- 发布版 `config.yaml` 默认 `intraday_enabled: auto`，第二实例不装
  也不会假红；
- 母项目 vendor 需重新 `subtree pull v0.12.2`，并在第二实例补第 4 条 cron。

## 发布结果（2026-12-01）

- tag：`v0.12.2`（commit `752d0d3`）
- Release：https://github.com/oldfunk/paper-trading/releases/tag/v0.12.2
- PR：#10（已 squash 合入 main；#4 的部署脚本/文档已并入并关闭 #4）
- 独立版 :8080：`752d0d3`，`paper_trading.__version__ = 0.12.2`；
  dashboard active；`/api/intraday` `available=true`、`/api/overview`
  `intraday_enabled=true`/`prices_ready=true`、`ops check` `intraday=green`
- `release-gate`（生产 :8080，含全量 pytest）：**GO**
  - 全量 **1120 passed / 13 skipped**；
  - 钱类快照前后一致：cash 55,540.5552 / 持仓 4 / fills 49 / nav 41；
  - `ops check` 0 红；`data contract` / `raw-coverage --gate` / `qfq-check`
    / `m3 daily-check` 均 PASS；面板 5 个接口 200
- 顺带修复：`release-gate.sh` 在未装 `pytest-timeout` 的环境不再 NO-GO；
  `test_security_t120` 在 POSIX 上补 `0600` fixture
- 母项目 :8081：待母项目 `subtree pull v0.12.2` + 安装第 4 条 cron（子项目
  不直接改母库）。母侧当前已有临时 `scripts/minute_sync_mother.sh`（12-01
  09:59 创建），今天的分钟线已恢复；升级 v0.12.2 后二选一即可，**不要同时跑**
  两套采集（会重复写 `minute_bars`）。

## 回滚

- 代码：生产 `git checkout v0.12.1` 并重启 dashboard；分时缺失只影响面板，
  不阻断交易；
- cron：删掉 `6,21,36,51 9-15 * * 1-5 ... m3_minute_intraday.sh` 一行；
- 账本不回滚（本版本未改交易/账本代码）。
