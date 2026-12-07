# v0.12.26 发布说明：卖出清仓不受买入单笔金额上限

> 发布：2026-12-06 深夜（12-07 开盘前）。盘前 dry-run 发现计划 #37 的
> `sell 002192 600` 被“超单笔上限 20000 元”拒绝——600×41.64≈2.5 万。
> 单笔金额上限本意是控制**新增买入敞口**，不应拦住清仓/止损卖出。

## 修复

- `agent/loop.py::_execute_actions`：
  - 单笔金额上限判断从“所有动作”改为 **仅买入**：
    `act == "buy" and vol * px > max_order_value`；
  - 卖出仍受可用持仓、100 股整数倍、单轮笔数、日预算、风控/涨跌停约束；
  - 买入超额仍拒绝，行为不变。
- `tests/test_agent.py`：新增清仓卖出（2000 股×12.9≈2.58 万）dry-run
  必须通过的用例；原买入超额拒绝用例保留。

## 盘前证据

- 计划 #37：sell 002192 600 / 300390 200 / 002709 400；
  T+1 冻结 12-07 解冻后可用量分别为 600/200/400，数量匹配；
- 修复前 dry-run：`sell 002192 600 => 拒绝：超单笔上限20000元`；
- 修复后 dry-run：三笔卖出均为 `试运行通过（未下单）`（见 WORKER T163）。

## 验收

- `tests/test_agent.py`：**56 passed**；全量 **1186 passed / 13 skipped**；
- `:8080` 已部署 v0.12.26：release-gate **GO**（1186 passed / 13 skipped），
  verify-instance **PASS**（非交易日 2 WARN）；
- plan #37 三笔卖出 dry-run 全部 `试运行通过（未下单）`；
- 生产账本副本全链路排练：`unfreeze_t1('2026-12-07')` → 可用量 600/200/400，
  非 dry-run 把三笔 SELL 全部写入 `rq_intents(queued)`，副本未新增 orders/fills；
- 仅改 AI 执行层的卖出金额闸，不影响 rqalpha 撮合/回测/账本。

## 部署

```sh
cd /home/nec/paper-trading
git pull --ff-only
systemctl restart paper-trading-dashboard
bash deploy/release-gate.sh --root /home/nec/paper-trading
bash deploy/verify-instance.sh --root /home/nec/paper-trading \
  --port 8080 --expect 0.12.26
```

回滚：本版无新配置开关；回退到 v0.12.25 即可（大额卖出会重新被金额上限拦住）。
