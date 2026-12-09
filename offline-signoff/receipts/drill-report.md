# 离线签收包 · 全流程演练报告

- 生成时间（UTC）：2026-12-09T22:51:09Z
- 资料包：`/workspace/offline-signoff`
- 待签收版本：`/workspace`
- 运行边界：`python3 -I` 仅标准库；离线；未启动 HTTP 服务；无第三方依赖。

## 演练结论（任务验收口径）

1. **基线（pristine）**：已认可新旧封装 `legacy`（v1 原件）与 `workshop`（v2 同义新封装）词义身份相同、字节身份不同；介质原件归档设备对 `legacy` 签收原件、对 `workshop` 以 `byte_identity_mismatch` 拒绝；允许转封设备按独立词义与 7 组关键术语显示证据签收两件。
2. **回退误报复验（同一资料包、同一 core 批次、故障候选副本）**：独立固定期望值与独立裁决器精确检出唯一偏差——
   - 受影响设备：`repack-allowed`（允许换封装（旧版转封）设备的语言/终点显示证据链）；`media-archive` 介质原件归档设备结论不受影响。
   - 受影响术语：`fallback-source` / 键 `fallback.term` / 请求语言 `zh`。
   - 预期语言：**`en`（源语言，fallback=true）**，预期文字“Calibrate before use.”、终点 `fallback.term`。
   - 故障候选误报为：语言 `zh`、fallback=`false`，文字仍为“Calibrate before use.”；字节 SHA-256 与词义身份均未变。
   - 同批其余 20 个术语场景（含 workshop/legacy 自身的两处源语言回退与全部别名/直译场景）全部保持通过；设备矩阵与基线逐单元一致；`receive` 批收结论不变。
3. **循环验证对照**：`naive-self-receipt.json` 显示，若期望值由候选程序自生成，同一故障副本仍得到 `all_pass=true`——证明独立钉值与独立裁决器不可或缺。
4. **末轮新重封 `repack-alt`（v1/raw/width2 → v2/zlib/width8）**：词义身份仍等于认可基线、字节不同于原件锚点；原件归档设备拒绝（`byte_identity_mismatch`），允许转封设备依据独立词义身份与全部实际显示证据签收（accept）。

## 断言明细

| 结果 | 断言 | 细节 |
| --- | --- | --- |
| ✅ | 全部随包夹具存在 |  |
| ✅ | baseline gate=pass |  |
| ✅ | baseline 21 个术语场景全部符合固定期望 |  |
| ✅ | baseline 矩阵 legacy/media-archive = accept/original_byte_identity_verified |  |
| ✅ | baseline 矩阵 legacy/repack-allowed = accept/semantic_identity_and_display_verified |  |
| ✅ | baseline 矩阵 workshop/media-archive = reject/byte_identity_mismatch |  |
| ✅ | baseline 矩阵 workshop/repack-allowed = accept/semantic_identity_and_display_verified |  |
| ✅ | baseline 矩阵 fallback-source/media-archive = accept/own_original_byte_identity_verified |  |
| ✅ | baseline 矩阵 fallback-source/repack-allowed = accept/independent_semantic_and_display_verified |  |
| ✅ | baseline 矩阵 revision/media-archive = accept/own_original_byte_identity_verified |  |
| ✅ | baseline 矩阵 revision/repack-allowed = reject/semantic_identity_drift |  |
| ✅ | baseline 矩阵 short/media-archive = reject/structure_invalid |  |
| ✅ | baseline 矩阵 short/repack-allowed = reject/structure_invalid |  |
| ✅ | baseline 矩阵 prefix/media-archive = reject/structure_invalid |  |
| ✅ | baseline 矩阵 prefix/repack-allowed = reject/structure_invalid |  |
| ✅ | baseline 全部设备单元 matches_pinned_expected |  |
| ✅ | baseline 候选 lookup.py 即仓库原文件 |  |
| ✅ | baseline 候选 repack 逐字节复现钉住的 repack-alt 且词义守基线 |  |
| ✅ | mutation gate=fail 且退出码 3（检出偏差） |  |
| ✅ | mutation 恰好 1 项候选偏差发现 |  |
| ✅ | 发现指向受影响成员 fallback-source |  |
| ✅ | 发现指向受影响术语 fallback.term |  |
| ✅ | 发现点名请求语言 zh |  |
| ✅ | 固定预期语言为源语言 en |  |
| ✅ | 故障候选确把回退误报为 zh 直接译文 |  |
| ✅ | 独立裁决仍认定 en 源语言回退（字节事实未变） |  |
| ✅ | 受影响设备仅 repack-allowed |  |
| ✅ | 字节身份保持不动 |  |
| ✅ | 词义身份保持不动 |  |
| ✅ | 显示文字逐字相同 |  |
| ✅ | mutation 候选符合场景 20/21，独立裁决 21/21 |  |
| ✅ | 唯一失败场景即注入目标 |  |
| ✅ | 同批其他场景保持正确：core-power-wait-zh-source-fallback（2 条） |  |
| ✅ | 同批其他场景保持正确：core-shortcut-ja-source-fallback（2 条） |  |
| ✅ | 同批其他场景保持正确：fb-term-en-source-direct（1 条） |  |
| ✅ | 同批其他场景保持正确：core-shortcut-zh（2 条） |  |
| ✅ | mutation 设备矩阵与 baseline 逐单元一致（未受影响设备结论保留） |  |
| ✅ | mutation 矩阵 legacy/media-archive = accept/original_byte_identity_verified |  |
| ✅ | mutation 矩阵 legacy/repack-allowed = accept/semantic_identity_and_display_verified |  |
| ✅ | mutation 矩阵 workshop/media-archive = reject/byte_identity_mismatch |  |
| ✅ | mutation 矩阵 workshop/repack-allowed = accept/semantic_identity_and_display_verified |  |
| ✅ | mutation 矩阵 fallback-source/media-archive = accept/own_original_byte_identity_verified |  |
| ✅ | mutation 矩阵 fallback-source/repack-allowed = accept/independent_semantic_and_display_verified |  |
| ✅ | mutation 矩阵 revision/media-archive = accept/own_original_byte_identity_verified |  |
| ✅ | mutation 矩阵 revision/repack-allowed = reject/semantic_identity_drift |  |
| ✅ | mutation 矩阵 short/media-archive = reject/structure_invalid |  |
| ✅ | mutation 矩阵 short/repack-allowed = reject/structure_invalid |  |
| ✅ | mutation 矩阵 prefix/media-archive = reject/structure_invalid |  |
| ✅ | mutation 矩阵 prefix/repack-allowed = reject/structure_invalid |  |
| ✅ | mutation 全部设备单元 matches_pinned_expected |  |
| ✅ | 候选 receive 批收结论两跑一致 [T,T,T,T,F(seal),F(prefix)] |  |
| ✅ | 回执记录了故障候选身份与注入元数据 |  |
| ✅ | 故障副本的 repack 链路仍逐字节复现 repack-alt（故障仅限 lookup 语言判定） |  |
| ✅ | alt-rerun gate=pass |  |
| ✅ | alt-rerun 28 个场景全部符合（core21 + repack-alt 7） |  |
| ✅ | alt-rerun 14 个设备单元全部符合固定期望 |  |
| ✅ | alt-rerun-core 矩阵 legacy/media-archive = accept/original_byte_identity_verified |  |
| ✅ | alt-rerun-core 矩阵 legacy/repack-allowed = accept/semantic_identity_and_display_verified |  |
| ✅ | alt-rerun-core 矩阵 workshop/media-archive = reject/byte_identity_mismatch |  |
| ✅ | alt-rerun-core 矩阵 workshop/repack-allowed = accept/semantic_identity_and_display_verified |  |
| ✅ | alt-rerun-core 矩阵 fallback-source/media-archive = accept/own_original_byte_identity_verified |  |
| ✅ | alt-rerun-core 矩阵 fallback-source/repack-allowed = accept/independent_semantic_and_display_verified |  |
| ✅ | alt-rerun-core 矩阵 revision/media-archive = accept/own_original_byte_identity_verified |  |
| ✅ | alt-rerun-core 矩阵 revision/repack-allowed = reject/semantic_identity_drift |  |
| ✅ | alt-rerun-core 矩阵 short/media-archive = reject/structure_invalid |  |
| ✅ | alt-rerun-core 矩阵 short/repack-allowed = reject/structure_invalid |  |
| ✅ | alt-rerun-core 矩阵 prefix/media-archive = reject/structure_invalid |  |
| ✅ | alt-rerun-core 矩阵 prefix/repack-allowed = reject/structure_invalid |  |
| ✅ | alt-rerun-core 全部设备单元 matches_pinned_expected |  |
| ✅ | alt-rerun 矩阵 repack-alt/media-archive = reject/byte_identity_mismatch |  |
| ✅ | alt-rerun 矩阵 repack-alt/repack-allowed = accept/independent_semantic_and_display_verified |  |
| ✅ | alt-rerun 全部设备单元 matches_pinned_expected |  |
| ✅ | repack-alt 自身字节钉一致且三方词义身份=认可基线 |  |
| ✅ | repack-alt 字节不同于原件锚点（确为另一份重封结果） |  |
| ✅ | 原件归档设备拒绝 repack-alt（byte_identity_mismatch） |  |
| ✅ | 转封设备按独立词义+显示证据签收 repack-alt |  |
| ✅ | alt-rerun 运行时 repack 与随包 repack-alt 字节一致 |  |

## 回执产物

- 基线回执：`receipts/baseline/receipt.md` / `receipt.json`
- 误报复验回执：`receipts/mutation/receipt.md` / `receipt.json`
- 假全通过对照：`receipts/mutation/naive-self-receipt.json`
- 末轮重封回执：`receipts/alt-rerun/receipt.md` / `receipt.json`
- 故障注入元数据：`.stage/faulty-candidate/FAULT.json`（single-source-fallback-misreported-as-direct/v1）

## 两类设备最终矩阵（基线与末轮）

| 成员 | media-archive | repack-allowed |
| --- | --- | --- |
| `legacy` | accept `original_byte_identity_verified` | accept `semantic_identity_and_display_verified` |
| `workshop` | reject `byte_identity_mismatch` | accept `semantic_identity_and_display_verified` |
| `fallback-source` | accept `own_original_byte_identity_verified` | accept `independent_semantic_and_display_verified` |
| `revision` | accept `own_original_byte_identity_verified` | reject `semantic_identity_drift` |
| `short` | reject `structure_invalid` | reject `structure_invalid` |
| `prefix` | reject `structure_invalid` | reject `structure_invalid` |
| `repack-alt`（末轮新增） | reject `byte_identity_mismatch` | accept `independent_semantic_and_display_verified` |

