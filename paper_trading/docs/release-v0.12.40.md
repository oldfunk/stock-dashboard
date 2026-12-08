# v0.12.40 发布说明：rq worker 超时可用环境变量放大

> 发布：2026-12-08 凌晨。真实日内研究时，8 只票的 `minute_ma` 优化在
> 硬编码 600s 处被截断（`TimeoutExpired`），研究无法完成——不是策略失败，
> 是工具上限。

## 修改

- `rq_client._worker_timeout()`：读 `PT_RQ_WORKER_TIMEOUT`（秒，下限 30），
  默认仍 600；非法值回退 600；
- 仅研究/优化用该环境变量放大；交易 `rq tick` 不依赖放大值。

## 验收

- 新增 `test_worker_timeout_env_override`（默认/1800/下限/非法）；
- 全量 **1219 passed / 13 skipped**；
- 不改变交易路径、不写配置。

## 边界

- 放大上限意味着主进程等待更久；仍由最外层 cron/终端 timeout 兜底；
- 研究失败/超时不得写生产结论，边界同 `docs/research-process.md`。
