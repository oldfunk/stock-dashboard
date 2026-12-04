# v0.12.15 发布说明：修掉每日假红（分钟心跳 / 休市 error）

> 发布：2026-12-04。**可观测性正确性补丁**：今天两套纸盘都正常成交（4 笔），
> 但 `daily_check` / `health.log` 从下午起持续报红，引擎日志每分钟刷
> `error: 非交易时段`——看起来像“引擎报错 + 停摆”，实际是**判据把正常的
> 源缺口/休市当成了故障**。本版修正判据和日志语义。

## 今天到底发生了什么

- 4 笔成交都正常：09:32 `002192` 400@44.74、10:42 `300390` 200@34.47、
  10:42 `002192` 200@43.39、11:22 `002709` 400@24.59。
- 引擎和 `rq tick` **全天都在跑**：13:00–14:59 的 engine JSON 有 120 条
  （11 个报价/轮，规则 `ma-600036` 因 12-01 已卖出而持续 skip），
  `rq tick` 心跳 15:57 正常、队列空。
- 但 15:30 `daily_check` exit=1，`red_ids=["heartbeat"]`；`health.log`
  从 13:00 到 18:10 每 10 分钟报 `minute 应跳未跳`。
- 根因：北交所 `920156` 当天源缺一根 `11:15` bar。采集器实际写了 47 根，
  却因为 `res["errors"]` 非空把整轮心跳记成 `ok=false`；看门狗看到
  `ok=false` 就判失败（即使年龄 539s < 900s），于是红了一下午。
- 次因：引擎休市时写 `out["error"]="非交易时段"`，每个交易日 15:00 后
  要刷 60 条/小时；心跳 detail 也带这个“错误”，看起来像引擎坏了。

## 修复

1. **分钟心跳按“硬失败”判**（`data/minute.py::intraday_run_ok`）：
   - 源缺口（`源无这些 bar`，且该标的本轮有返回）→ 心跳 `ok=true`，
     detail 写 `written=47 gaps=920156`；
   - 拉取抛错/读库失败/源对缺料标的一行都没返回 → `ok=false`；
   - 缺口仍由 `minute:gap` 流水和 ops 黄灯暴露，不静默。
2. **休市是 skip，不是 error**（`engine/runner.py`）：非交易时段
   `out["skipped"].append({"why": "not-trading-session"})`，不再写
   `error`；engine.log 不再每天刷 540 行假报错。
3. **心跳告警话术**（`utils/heartbeat.py`）：`ok=false` 报
   “最近一次执行失败：<detail>”，不再套用“应跳未跳（539s 前，阈值 900s）”
   这种自相矛盾的年龄话术。
4. **LLM 429/1305 退避 + 计划窗口延长**：
   - 今天 16:30–18:30 收盘计划窗口每 5 分钟重试，命中模型限流
     （1302/1305）24 次（:8080）+ 14 次（:8081），12-07 计划未生成；
   - `agent/loop.py` 失败后写 `var/ai_backoff.json`，30 分钟内不再问模型；
     成功后清除；
   - `PLAN_WINDOW` 从 16:30–18:30 延到 **16:30–20:30**，cron 从
     `*/5 16-18` 延到 `*/5 16-20`，给源恢复留重试机会；
   - 这是“减少无效重试 + 留后手”，不改变计划日（仍是下一交易日）。

## 验证

- 全量：**1150 passed / 13 skipped**；
- 新增用例：源缺口 vs 硬失败、休市 skip、心跳告警话术、LLM 退避；
- 部署后手动跑 `minute sync --intraday`：心跳 `ok=true`、
  `written=287 gaps=920156`；
- `ops check`：0 红（qfq 黄，只监控）；`m3 daily-check`：0 红；
  `health show`：healthy；
- 12-04 的 4 笔成交/持仓/NAV 不受影响。

## 边界

- 单根源缺口仍会在 ops/`minute:gap` 里留痕，不会假装“数据齐全”；
  如果要补 920156 的 11:15，需要源端/母库补数，不在本补丁范围。- `:8081` 仍 v0.12.8；其 `quote` / `m3 engine heartbeat` 两个红是旧版
  判据假红（v0.12.11 / v0.12.14 已修），等母项目 vendor v0.12.15。
- **母项目 12-04 数据契约红（外部）**：`screening_result`
  `run_id=20261204_153017` 的 `ai_trade_strategy` 20/20 为空，
  3 只 `ai_failed=分析失败`；已提母项目 issue **#15**。
  这条会让 `data contract` / release-gate 红，子项目无法自行补数；
  12-03 同一接口 20/20 有值，属于母侧本轮 AI 分析未产出。
- 今天 15:30 已写入的 `daily_check.jsonl` 红行是历史事实，不篡改；
  下一交易日 15:30 应为 0 红。

## 发布结果（2026-12-04）

- tag：`v0.12.15`；`:8080` 已部署 `0.12.15`；
- `release-gate`：**除 `data contract` 外全部 PASS**；
  `data contract` 红是母项目 12-04 `screening_result.ai_trade_strategy`
  20/20 空（母侧 issue **#15**），不是子项目代码/数据问题；
- `ops check` 0 红（qfq 黄）；`m3 daily-check` 0 红；`health` healthy；
- crontab `agent tick` 已从 `*/5 16-18` 延到 `*/5 16-20`
  （备份 `/home/nec/crontab.bak-*`）；19:00/19:30/20:00 会按 30 分钟
  退避重试 12-07 计划；
- `:8081` 仍 v0.12.8，等母项目 vendor v0.12.15。
