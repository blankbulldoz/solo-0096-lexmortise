# 词榫 · Lexmortise 发布检查报告

- 生成时间：2026-12-09T22:30:22+00:00
- 运行命令：`python3 -m lexmortise.release_check`
- 结论：✅ 全部契约通过
- 实际耗时（启动服务进程 → JSON 报告落盘）：**0.876 s**
  预算 15 s，在预算内
- 服务就绪耗时：0.041 s
- HTTP 逻辑请求：2998（实际响应 2998，重试 0，传输异常 0）；最终状态分布 {200: 34, 422: 2964}，原始响应分布 {200: 34, 422: 2964}
- 断言计数：85；失败项：0

## 覆盖范围

- 四个入口：`inspect`（核验）、`lookup`（查词）、`csv`（CSV）、`repack`（重封）。
- 合法封装 `workshop`：338 字节，v2，经 `GET examples/workshop` 取真实二进制后 Base64 内联送入。
- 合法封装 `legacy`：398 字节，v1，经 `GET examples/legacy` 取真实二进制后 Base64 内联送入。
- 严格前缀扫描：736 个前缀组 × 4 入口 = **2944 次请求**（要求 2,944），扫描墙钟 0.799 s；全部 HTTP 422：True。
- 交错复核：屏障严格交错对 5 轮 + 6 路混合波，逐响应与独立顺序请求比对。

## 合法封装等义性与 CSV / 重封

| 包 | 代次 | 字节 | 块数 | semantic_id | 别名终点 | zh 文本 |
| --- | --- | --- | --- | --- | --- | --- |
| `workshop` | v2 | 338 | 2 | `c9f883d022256bae…` | door.lock | 门已锁定 |
| `legacy` | v1 | 398 | 4 | `c9f883d022256bae…` | door.lock | 门已锁定 |

两份包 `semantic_id` 相同；`shortcut.lock` 在两份包上均解析到 `door.lock` / `门已锁定`；ja 请求回退 `en` / `Door locked`，`power.ready` 的 ja 原文 `電源準備完了` 原样保留。

zh CSV 实际语言投影（逐行与公开含义比对）：

| key | terminal | requested | actual | text |
| --- | --- | --- | --- | --- |
| `door.lock` | `door.lock` | zh | zh | 门已锁定 |
| `power.ready` | `power.ready` | zh | zh | 电源就绪 |
| `power.wait` | `power.wait` | zh | en | Waiting for power |
| `screen.glow` | `screen.glow` | zh | zh | 屏幕亮度 |
| `sensor.wake` | `sensor.wake` | zh | zh | 唤醒传感器 |
| `shortcut.lock` | `door.lock` | zh | zh | 门已锁定 |
| `status.secure` | `door.lock` | zh | zh | 门已锁定 |

- 重封 `workshop` options={'version': 1, 'width': 2, 'mode': 'raw'} → 398 字节；再次 inspect：status=200，version=v1，blocks=4，semantic_id 一致=True；与 legacy 样包逐字节相同=True。
- 重封 `legacy` options={} → 304 字节；再次 inspect：status=200，version=v2，blocks=1，semantic_id 一致=True；与 legacy 样包逐字节相同=—。

## `short` 与 `prefix` 四入口拒绝一致性

| 样例 | 推导签名 code | scope | offset | block | 四入口一致 | 各入口状态 |
| --- | --- | --- | --- | --- | --- | --- |
| `short` | `seal_mismatch` | `wire` | 301 | None | 是 | {'inspect': 422, 'lookup': 422, 'csv': 422, 'repack': 422} |
| `prefix` | `prefix_span` | `expanded` | 0 | 13 | 是 | {'inspect': 422, 'lookup': 422, 'csv': 422, 'repack': 422} |

`short` 为 workshop 去尾 5 字节：尾签区起点 301，`seal_mismatch` 属 wire 口径；`prefix` 首部+语言目录后块偏移 13，块内首键前缀字节为 1 违反块首零前缀，`prefix_span` 属 expanded 口径、展开偏移 0 并带 block=13。

## 严格前缀扫描业务错误普查

- 分组 736；签名不符组 0；组内不一致 0；传输异常 0；成品泄漏 0。

| 包 | 拒绝阶段（code@scope） | 前缀组数 | offset 范围 |
| --- | --- | --- | --- |
| `workshop` | `seal_mismatch@wire` | 306 | 0..305 |
| `workshop` | `short_input@wire` | 32 | 0..31 |
| `legacy` | `seal_mismatch@wire` | 366 | 0..365 |
| `legacy` | `short_input@wire` | 32 | 0..31 |

每个前缀长度的完整签名（736 条）见 JSON 报告 `business_errors.prefix_sweep_groups`，全部 `ok=true`。

## 交错并发复核

- 交错对第 1 轮：正常包一致=True，拒绝包一致=True
- 交错对第 2 轮：正常包一致=True，拒绝包一致=True
- 交错对第 3 轮：正常包一致=True，拒绝包一致=True
- 交错对第 4 轮：正常包一致=True，拒绝包一致=True
- 交错对第 5 轮：正常包一致=True，拒绝包一致=True
- 混合波 `normal/inspect` status=200 与独立请求相同=True
- 混合波 `normal/lookup` status=200 与独立请求相同=True
- 混合波 `normal/csv` status=200 与独立请求相同=True
- 混合波 `rejected/inspect` status=422 与独立请求相同=True
- 混合波 `rejected/csv` status=422 与独立请求相同=True
- 混合波 `rejected/repack` status=422 与独立请求相同=True

## 失败项

无。所有契约断言通过。
