# 离线签收回执 · alt-rerun

- 生成时间（UTC）：2026-12-09T22:51:09Z
- 回执格式：`lexmortise-offline-signoff/receipt-1`
- 资料包：`/workspace/offline-signoff`
- 固定期望值：`/workspace/offline-signoff/expectations/pinned.json`（sha256 `1fbf64d470f9685d…`）
- 独立裁决器：`/workspace/offline-signoff/tools/lxm_oracle.py`（sha256 `b21aff1dd4c98abf…`）
- 待签收版本：`/workspace`
  - `lexmortise/lookup.py` sha256 `0bf718a4f515959c…`
- 运行方式：Python 3.11.2，仅标准库；未启动服务、未安装第三方依赖。

## 结论横幅：✅ 签收核对通过（候选程序与独立固定期望全部一致）

核对计数：成员 7；术语场景 28；候选符合场景 28/28；独立裁决符合场景 28/28；设备策略单元 14/14 与固定期望一致。

## 一、两类设备的签收结论矩阵

| 批次成员 | 角色 | 介质原件归档 `media-archive` | 允许转封 `repack-allowed` |
| --- | --- | --- | --- |
| `legacy` | 已认可旧封装·介质原件锚点 | accept（original_byte_identity_verified）✓ | accept（semantic_identity_and_display_verified）✓ |
| `workshop` | 已认可新封装·同义合法重封 | reject（byte_identity_mismatch）✓ | accept（semantic_identity_and_display_verified）✓ |
| `fallback-source` | 同文但实际使用源语言的合法包 | accept（own_original_byte_identity_verified）✓ | accept（independent_semantic_and_display_verified）✓ |
| `revision` | 改译包·词义负控样件 | accept（own_original_byte_identity_verified）✓ | reject（semantic_identity_drift）✓ |
| `short` | short·尾部截断拒绝样件 | reject（structure_invalid）✓ | reject（structure_invalid）✓ |
| `prefix` | prefix·块首前缀越界拒绝样件 | reject（structure_invalid）✓ | reject（structure_invalid）✓ |
| `repack-alt` | 末轮重封件·词义一致字节不同 | reject（byte_identity_mismatch）✓ | accept（independent_semantic_and_display_verified）✓ |

> 标记 ✓/✗ 表示实际独立策略结论是否与 `pinned.json` 中事先固定的设备期望一致。

## 二、两种身份核对（字节身份 / 词义身份）

| 成员 | 字节数 | 整包 SHA-256（前 20） | 字节钉 | 词义身份（前 16） | 三方一致 | 结构 |
| --- | --- | --- | --- | --- | --- | --- |
| `legacy` | 398 | `4959c8bcdebaf0c6cceb` | ✅ | `c9f883d022256bae` | ✅ | 合法 |
| `workshop` | 338 | `bcbc7f7d8a5aa672d3d7` | ✅ | `c9f883d022256bae` | ✅ | 合法 |
| `fallback-source` | 199 | `5e3adde44e0ce63e321c` | ✅ | `9aa5ff827440b8bb` | ✅ | 合法 |
| `revision` | 342 | `9eea060937e30403682a` | ✅ | `bdc18b66aab29e24` | ✅ | 合法 |
| `short` | 333 | `4bdb8fe8201345df5e96` | ✅ | `—` | — | 拒绝 `seal_mismatch` |
| `prefix` | 71 | `7e36c8b68da9239efcbe` | ✅ | `—` | — | 拒绝 `prefix_span` |
| `repack-alt` | 304 | `11cf75ee8cf60c4d9cd2` | ✅ | `c9f883d022256bae` | ✅ | 合法 |

原件锚点：`legacy` 字节 SHA-256 `4959c8bcdebaf0c6ccebf6f47a7c29fbced6aa005f70b29c4b454fcdf9336556`；认可基线词义身份 `c9f883d022256baeaafdd557b1dfd604c196bdcd15961042350dc9c801199fbe`。

**候选 `repack` 运行时复现**：用待签收程序把原件锚点按 `version=2, width=8, mode=zlib` 重封，产物 sha256 `11cf75ee8cf60c4d9cd2bf178ff49b57b50ccc4b35bbc41a7ca53afa596643fa`（304 字节），逐字节等于随包钉住的 `repack-alt.lxm`：✅；独立裁决词义身份等于认可基线：✅；与原件字节不同：✅。

## 三、关键术语实际显示证据（独立期望 × 独立裁决 × 候选程序）

| 成员 / 场景 | 键 @ 请求语言 | 字段 | 固定期望 | 独立裁决 | 候选程序 | 判定 |
| --- | --- | --- | --- | --- | --- | --- |
| `legacy`<br>`core-door-zh` | `door.lock` @ `zh` | 全字段 | 终点 `door.lock`；语言 `zh`；回退 false；文字“门已锁定” | 终点 `door.lock`；语言 `zh`；回退 false；文字“门已锁定” | 终点 `door.lock`；语言 `zh`；回退 false；文字“门已锁定” | ✅ |
| `legacy`<br>`core-shortcut-zh` | `shortcut.lock` @ `zh` | 全字段 | 终点 `door.lock`；语言 `zh`；回退 false；文字“门已锁定” | 终点 `door.lock`；语言 `zh`；回退 false；文字“门已锁定” | 终点 `door.lock`；语言 `zh`；回退 false；文字“门已锁定” | ✅ |
| `legacy`<br>`core-shortcut-ja-source-fallback` | `shortcut.lock` @ `ja` | 全字段 | 终点 `door.lock`；语言 `en`；回退 true；文字“Door locked” | 终点 `door.lock`；语言 `en`；回退 true；文字“Door locked” | 终点 `door.lock`；语言 `en`；回退 true；文字“Door locked” | ✅ |
| `legacy`<br>`core-power-ready-ja-direct` | `power.ready` @ `ja` | 全字段 | 终点 `power.ready`；语言 `ja`；回退 false；文字“電源準備完了” | 终点 `power.ready`；语言 `ja`；回退 false；文字“電源準備完了” | 终点 `power.ready`；语言 `ja`；回退 false；文字“電源準備完了” | ✅ |
| `legacy`<br>`core-power-wait-zh-source-fallback` | `power.wait` @ `zh` | 全字段 | 终点 `power.wait`；语言 `en`；回退 true；文字“Waiting for power” | 终点 `power.wait`；语言 `en`；回退 true；文字“Waiting for power” | 终点 `power.wait`；语言 `en`；回退 true；文字“Waiting for power” | ✅ |
| `legacy`<br>`core-sensor-wake-zh` | `sensor.wake` @ `zh` | 全字段 | 终点 `sensor.wake`；语言 `zh`；回退 false；文字“唤醒传感器” | 终点 `sensor.wake`；语言 `zh`；回退 false；文字“唤醒传感器” | 终点 `sensor.wake`；语言 `zh`；回退 false；文字“唤醒传感器” | ✅ |
| `legacy`<br>`core-status-alias-en` | `status.secure` @ `en` | 全字段 | 终点 `door.lock`；语言 `en`；回退 false；文字“Door locked” | 终点 `door.lock`；语言 `en`；回退 false；文字“Door locked” | 终点 `door.lock`；语言 `en`；回退 false；文字“Door locked” | ✅ |
| `workshop`<br>`core-door-zh` | `door.lock` @ `zh` | 全字段 | 终点 `door.lock`；语言 `zh`；回退 false；文字“门已锁定” | 终点 `door.lock`；语言 `zh`；回退 false；文字“门已锁定” | 终点 `door.lock`；语言 `zh`；回退 false；文字“门已锁定” | ✅ |
| `workshop`<br>`core-shortcut-zh` | `shortcut.lock` @ `zh` | 全字段 | 终点 `door.lock`；语言 `zh`；回退 false；文字“门已锁定” | 终点 `door.lock`；语言 `zh`；回退 false；文字“门已锁定” | 终点 `door.lock`；语言 `zh`；回退 false；文字“门已锁定” | ✅ |
| `workshop`<br>`core-shortcut-ja-source-fallback` | `shortcut.lock` @ `ja` | 全字段 | 终点 `door.lock`；语言 `en`；回退 true；文字“Door locked” | 终点 `door.lock`；语言 `en`；回退 true；文字“Door locked” | 终点 `door.lock`；语言 `en`；回退 true；文字“Door locked” | ✅ |
| `workshop`<br>`core-power-ready-ja-direct` | `power.ready` @ `ja` | 全字段 | 终点 `power.ready`；语言 `ja`；回退 false；文字“電源準備完了” | 终点 `power.ready`；语言 `ja`；回退 false；文字“電源準備完了” | 终点 `power.ready`；语言 `ja`；回退 false；文字“電源準備完了” | ✅ |
| `workshop`<br>`core-power-wait-zh-source-fallback` | `power.wait` @ `zh` | 全字段 | 终点 `power.wait`；语言 `en`；回退 true；文字“Waiting for power” | 终点 `power.wait`；语言 `en`；回退 true；文字“Waiting for power” | 终点 `power.wait`；语言 `en`；回退 true；文字“Waiting for power” | ✅ |
| `workshop`<br>`core-sensor-wake-zh` | `sensor.wake` @ `zh` | 全字段 | 终点 `sensor.wake`；语言 `zh`；回退 false；文字“唤醒传感器” | 终点 `sensor.wake`；语言 `zh`；回退 false；文字“唤醒传感器” | 终点 `sensor.wake`；语言 `zh`；回退 false；文字“唤醒传感器” | ✅ |
| `workshop`<br>`core-status-alias-en` | `status.secure` @ `en` | 全字段 | 终点 `door.lock`；语言 `en`；回退 false；文字“Door locked” | 终点 `door.lock`；语言 `en`；回退 false；文字“Door locked” | 终点 `door.lock`；语言 `en`；回退 false；文字“Door locked” | ✅ |
| `fallback-source`<br>`fb-term-zh-source-fallback` | `fallback.term` @ `zh` | 全字段 | 终点 `fallback.term`；语言 `en`；回退 true；文字“Calibrate before use.” | 终点 `fallback.term`；语言 `en`；回退 true；文字“Calibrate before use.” | 终点 `fallback.term`；语言 `en`；回退 true；文字“Calibrate before use.” | ✅ |
| `fallback-source`<br>`fb-direct-zh` | `probe.direct` @ `zh` | 全字段 | 终点 `probe.direct`；语言 `zh`；回退 false；文字“校准完成” | 终点 `probe.direct`；语言 `zh`；回退 false；文字“校准完成” | 终点 `probe.direct`；语言 `zh`；回退 false；文字“校准完成” | ✅ |
| `fallback-source`<br>`fb-alias-zh` | `probe.alias` @ `zh` | 全字段 | 终点 `probe.direct`；语言 `zh`；回退 false；文字“校准完成” | 终点 `probe.direct`；语言 `zh`；回退 false；文字“校准完成” | 终点 `probe.direct`；语言 `zh`；回退 false；文字“校准完成” | ✅ |
| `fallback-source`<br>`fb-sameglyph-zh-direct-slot` | `probe.sameglyph` @ `zh` | 全字段 | 终点 `probe.sameglyph`；语言 `zh`；回退 false；文字“Lexmortise” | 终点 `probe.sameglyph`；语言 `zh`；回退 false；文字“Lexmortise” | 终点 `probe.sameglyph`；语言 `zh`；回退 false；文字“Lexmortise” | ✅ |
| `fallback-source`<br>`fb-term-en-source-direct` | `fallback.term` @ `en` | 全字段 | 终点 `fallback.term`；语言 `en`；回退 false；文字“Calibrate before use.” | 终点 `fallback.term`；语言 `en`；回退 false；文字“Calibrate before use.” | 终点 `fallback.term`；语言 `en`；回退 false；文字“Calibrate before use.” | ✅ |
| `revision`<br>`rev-door-zh-changed` | `door.lock` @ `zh` | 全字段 | 终点 `door.lock`；语言 `zh`；回退 false；文字“门锁已闭合” | 终点 `door.lock`；语言 `zh`；回退 false；文字“门锁已闭合” | 终点 `door.lock`；语言 `zh`；回退 false；文字“门锁已闭合” | ✅ |
| `revision`<br>`rev-shortcut-zh-follows-change` | `shortcut.lock` @ `zh` | 全字段 | 终点 `door.lock`；语言 `zh`；回退 false；文字“门锁已闭合” | 终点 `door.lock`；语言 `zh`；回退 false；文字“门锁已闭合” | 终点 `door.lock`；语言 `zh`；回退 false；文字“门锁已闭合” | ✅ |
| `repack-alt`<br>`core-door-zh` | `door.lock` @ `zh` | 全字段 | 终点 `door.lock`；语言 `zh`；回退 false；文字“门已锁定” | 终点 `door.lock`；语言 `zh`；回退 false；文字“门已锁定” | 终点 `door.lock`；语言 `zh`；回退 false；文字“门已锁定” | ✅ |
| `repack-alt`<br>`core-shortcut-zh` | `shortcut.lock` @ `zh` | 全字段 | 终点 `door.lock`；语言 `zh`；回退 false；文字“门已锁定” | 终点 `door.lock`；语言 `zh`；回退 false；文字“门已锁定” | 终点 `door.lock`；语言 `zh`；回退 false；文字“门已锁定” | ✅ |
| `repack-alt`<br>`core-shortcut-ja-source-fallback` | `shortcut.lock` @ `ja` | 全字段 | 终点 `door.lock`；语言 `en`；回退 true；文字“Door locked” | 终点 `door.lock`；语言 `en`；回退 true；文字“Door locked” | 终点 `door.lock`；语言 `en`；回退 true；文字“Door locked” | ✅ |
| `repack-alt`<br>`core-power-ready-ja-direct` | `power.ready` @ `ja` | 全字段 | 终点 `power.ready`；语言 `ja`；回退 false；文字“電源準備完了” | 终点 `power.ready`；语言 `ja`；回退 false；文字“電源準備完了” | 终点 `power.ready`；语言 `ja`；回退 false；文字“電源準備完了” | ✅ |
| `repack-alt`<br>`core-power-wait-zh-source-fallback` | `power.wait` @ `zh` | 全字段 | 终点 `power.wait`；语言 `en`；回退 true；文字“Waiting for power” | 终点 `power.wait`；语言 `en`；回退 true；文字“Waiting for power” | 终点 `power.wait`；语言 `en`；回退 true；文字“Waiting for power” | ✅ |
| `repack-alt`<br>`core-sensor-wake-zh` | `sensor.wake` @ `zh` | 全字段 | 终点 `sensor.wake`；语言 `zh`；回退 false；文字“唤醒传感器” | 终点 `sensor.wake`；语言 `zh`；回退 false；文字“唤醒传感器” | 终点 `sensor.wake`；语言 `zh`；回退 false；文字“唤醒传感器” | ✅ |
| `repack-alt`<br>`core-status-alias-en` | `status.secure` @ `en` | 全字段 | 终点 `door.lock`；语言 `en`；回退 false；文字“Door locked” | 终点 `door.lock`；语言 `en`；回退 false；文字“Door locked” | 终点 `door.lock`；语言 `en`；回退 false；文字“Door locked” | ✅ |

## 四、复验发现（候选程序与独立固定期望的偏差）

无。候选程序的全部场景输出、身份与拒绝码均与独立固定期望一致。
## 五、同批保持不变的结论

- 通过的术语场景 28/28；未列入第四节的场景结论全部保留。
- 设备矩阵中与本次偏差无关的结论保持不变：
  - `media-archive` / `legacy`：accept（original_byte_identity_verified）
  - `media-archive` / `workshop`：reject（byte_identity_mismatch）
  - `media-archive` / `fallback-source`：accept（own_original_byte_identity_verified）
  - `media-archive` / `revision`：accept（own_original_byte_identity_verified）
  - `media-archive` / `short`：reject（structure_invalid）
  - `media-archive` / `prefix`：reject（structure_invalid）
  - `media-archive` / `repack-alt`：reject（byte_identity_mismatch）
  - `repack-allowed` / `legacy`：accept（semantic_identity_and_display_verified）
  - `repack-allowed` / `workshop`：accept（semantic_identity_and_display_verified）
  - `repack-allowed` / `fallback-source`：accept（independent_semantic_and_display_verified）
  - `repack-allowed` / `revision`：reject（semantic_identity_drift）
  - `repack-allowed` / `short`：reject（structure_invalid）
  - `repack-allowed` / `prefix`：reject（structure_invalid）
  - `repack-allowed` / `repack-alt`：accept（independent_semantic_and_display_verified）

## 六、可重复验收步骤

```bash
# 1) 一键演练（基线 → 注入回退误报 → 末轮重封重跑 → 对照假全通过演示）
bash offline-signoff/run.sh /path/to/lexmortise-release-root

# 2) 或单独生成一份回执（离线、标准库、无服务）
python3 -I offline-signoff/tools/signoff_run.py \
  --material offline-signoff \
  --candidate /path/to/lexmortise-release-root \
  --batch core --run-id baseline \
  --out offline-signoff/receipts/baseline
```

