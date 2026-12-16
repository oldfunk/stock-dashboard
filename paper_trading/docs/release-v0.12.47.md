# v0.12.47 发布说明：无空格 PE/PB 区间残余收口

> 发布：2026-12-13。上游：母侧对 v0.12.46 的独立复核（Issue
> `oldfunk/paper-trading#19`）。这是 v0.12.46 的低风险残余，不改变策略方向。

## 1. 问题

`classify_buy_zone` 的估值标签正则用了 `\bPE\b`/`\bPB\b`；`PE8-12` 的
`E` 与 `8` 都是 word char，没有词边界 ⇒ 未识别为估值，落到裸区间分支被
当价格 `(8,12)`；`PE8-12元` 则先命中带“元”的价格正则。极端情况下
`buy_zone=PE8-12` 且现价在 8-12 会绕过价格校验。

## 2. 修复

- `_VALUATION` 去掉 `\b`：`PE8-12`、`PE8~12`、`PB2.5-2.8`、`8-12倍`
  都能识别为估值倍数（invalid）；
- 价格表达式命中后增加**紧邻标签**检查：匹配串前 6 字符以 PE/PB/市盈率/
  市净率结尾，或匹配串后紧跟“倍” ⇒ invalid；这样 `PE8-12元` 也被拒绝；
- 只查紧邻位置，保留真实价格：`PE低于6倍，对应股价约15元以下` 仍解析
  `≤15`、`PB<1.5或PE<8对应约14元以下` 仍解析 `≤14`、
  `60-65元（对应市值…PB约1.5倍）` 仍解析 `60-65`。

## 3. 测试

- 新增无空格 PE/PB、带元 PE 区间、`8-12倍` 的拒绝用例；
- 新增“远处估值 + 近处价格”保护用例，防止修过头；
- 全量 **1291 passed / 14 skipped**。

## 4. 边界

- 历史 533 种 buy_zone 文本中，`PE\d`/`PB\d` 形状都同时带明确价格或市值
  口径；本版只收口无空格 PE/PB-only 的残余，不改变 :8081 现有计划；
- 仍不添加 MOS/护城河/质量/持有期/周频等子项目投资否决。

## 5. 发布结果

- 两实例同 tag v0.12.47；
- :8080 release-gate **GO**（1291 passed / 14 skipped；repo hygiene PASS）、
  `verify-instance --expect 0.12.47` **PASS**；
- :8081 按 tag 干净 vendor（母仓 `25aaf28`）：母 gate **1716 passed**、
  vendor **1291 passed / 14 skipped**；重启后 `verify-instance --expect
  0.12.47` **PASS**、`m3 verify` red=0、`m3 daily-check` red=0；
- Issue `paper-trading#19` 关闭。
