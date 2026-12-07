# v0.12.23 发布说明：AI 退避可配置 + picks 预算可配置

> 发布：2026-12-05。合入母侧两个本地 hotfix 的上游实现（issue #13/#14），
> 避免下一次 vendor 覆盖后失效。默认行为保持：退避仍 30 分钟；
> picks 预算默认从 2048 提到 8192（仅 `picks_enabled=true` 时生效）。

## 变更

### #13 AI 退避时长

- `agent/loop.py`：`AI_BACKOFF_MINUTES` 从环境变量
  `PAPER_AI_BACKOFF_MINUTES` 读取，默认 30；
- 非法值回退默认、`0` 夹到 1，避免启动被脏环境变量打挂；
- 母项目 cron 可继续用 `PAPER_AI_BACKOFF_MINUTES=5`，vendor 后不再被覆盖。

### #14 picks 输出预算

- `AgentConfig.picks_max_tokens: int = 8192`；
- `_pick_extra` 用
  `min(picks_max_tokens, llm_max_tokens)`，不会超过决策预算；
- `cli.py` 从 `config.yaml` 的 `agent.picks_max_tokens` 读取；
- `config.yaml` 增加 `agent.picks_max_tokens: 8192`；
  `picks_enabled` 仍为 `false`（生产现状，不因本版改变）。

## 验收

- 新增：退避环境变量覆盖/脏值回退；picks 预算使用默认值、受
  `llm_max_tokens` 封顶；
- `tests/test_runtime.py tests/test_picks.py`：**23 passed**；
- 全量随后跑 release-gate；默认退避 30 分钟与旧版一致。

## 部署

```sh
cd /home/nec/paper-trading
git pull --ff-only
systemctl restart paper-trading-dashboard
bash deploy/verify-instance.sh --root /home/nec/paper-trading \
  --port 8080 --expect 0.12.23
```

- 不改变交易/撮合；G2-3 影子仍按 v0.12.22 口径记录；
- 若要打开 picks，同时确认 `picks_enabled=true` 与 `picks_max_tokens` 预算。
