# v0.12.36 发布说明：G4-3 写口令轮换工具

> 发布：2026-12-08 凌晨。安全治理收尾：把 `admin_token` 的轮换做成可执行、
> 可验证的本地命令，并补外部身份/脚本权限复核。

## 新增 `security rotate-token`

```bash
python -m paper_trading.cli security rotate-token --json
```

- 生成新的 `admin_token`（`token_urlsafe(32)`，长度 ≥32）并写回 secrets 文件，
  保留 provider 配置与 Key；
- 旧口令**立即失效**：面板 `_admin_ok` 下一请求即拒绝旧值；
- 返回值含新口令原文，仅用于本机终端一次性显示；不写账本/`op_log`/日志；
- `--secrets` 支持对临时副本演练；`security audit` 的子参数改用
  `argparse.SUPPRESS`，全局 `--secrets` 不再被子解析器默认值覆盖。

## 复核与演练

- `docs/security-review.md` 增加“写口令轮换”步骤与安全注意；
- 生产演练在 `/tmp` 副本上做：轮换后旧口令 `_admin_ok=False`、新口令
  `True`、provider Key 未丢、副本权限仍 0600；
- 外部身份复核：两台服务均以 `nec` 用户运行，secrets 均 `-rw------- nec nec`；
- `security audit`：:8080 0 fail / 1 warn；:8081 0 fail / 2 warn（非 git 仓库 /
  默认监听，均已知）。

## 验收

- 新增 2 项测试（函数级轮换 + CLI 子进程）；
- 全量 **1216 passed / 13 skipped**；
- 生产不做强制轮换（会打断用户浏览器口令），由用户按文档在需要时执行。

## 边界

- 轮换只影响面板写口令；provider API Key 仍在面板“设置”里更换；
- 命令输出是敏感信息，禁止进入聊天/工单/日志；
- 回滚：旧 secrets 备份可原样恢复，但旧口令被浏览器缓存时需重填。
