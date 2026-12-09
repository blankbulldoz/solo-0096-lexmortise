# 词榫 · Lexmortise

词榫在浏览器编制和验收设备用的离线术语词包。选用工位样例后，可以查出多跳别名的终点，比较两份完整词包，查看重启块字节图，导出供应商可复核的 CSV，并按工位在用包、候选包与交接点清单导出分批上线步骤。数据为合成示例，服务仅监听本机回环地址。

## 运行

需要 Python 3.10 或更高版本，依赖标准库。浏览器使用原生 HTML、CSS 和 JavaScript。

```bash
python3 -m compileall -q lexmortise
python3 -m lexmortise.server --port 8646
```

用浏览器打开 `http://127.0.0.1:8646`。从左侧样例列表取用词包或上传 `.lxm`，右侧整包核验通过后可开始查读。切换「制包」可获得可修改的术语清单。选择「对照」可上传第二个词包。批收可选入口样例；使用 HTTP 可同时提交最多四份独立文件。

## HTTP 操作

所有写入式操作都是内存中的计算，在 `/lexmortise/api/` 下接受 POST JSON。单份词包参数为 `{"sample":"workshop"}` 或 `{"bytes":"<标准 Base64>"}`；服务不会将输入解释为路径。`GET examples` 返回样例目录和可编辑清单，`GET examples/<id>` 下载实际样包。

| 入口 | JSON 参数 | 结果 |
| --- | --- | --- |
| `compile` | `manifest`，可传 `version`、`width`、`mode` | 复读后的 `.lxm` 下载 |
| `inspect` | `input` | 字节身份、词义身份、版本、大小及目录统计 |
| `lookup` | `input`、`key`、`language` | 请求键、终点、实际语言、文本和回退标记，未找到时 `hit` 为 `null` |
| `browse` | `input`，可传 `prefix`、`limit` | 匹配总数和前若干键 |
| `coverage` | `input` | 各语言直接词及别名的实译、回退计数 |
| `compare` | `left`、`right`，可传 `limit` | 结构变动、词义身份与语言契约变化 |
| `csv` | `input`、`language` | UTF-8 数据附件，内容逐字保留 |
| `blocks` | `input` | 块偏移、键区间、字节数、尾签位置 |
| `repack` | `input`，可传 `version`、`width`、`mode` | 保持词义身份的 `.lxm` 下载 |
| `receive` | `members` | 与请求原序一致的逐件放行结果 |
| `rollout` | `roster` | 按工位在用/候选包与交接点清单导出的逐步上线重放 |

`rollout` 的清单由 `stations`（每台设备的 `line`、`current`、`candidate` 词包输入）、`handoffs`（两端设备、各自术语键、语言与 `fallback_allowed`）和可选 `restrictions.keep_open`（本班必须保持开放的交接点）组成。候选坏包只让该工位待处理，不会让整份请求失败。计划每步只更新一台设备；每步结束主线最多关闭一处交接点，独立线交接点全程开放。逐步结果都带两端真实查词文字、命中语言、术语终点与词包字节身份；关闭的交接点注明从哪一步暂停、哪些设备更新完成后恢复。无全量合法顺序时返回可推进的部分顺序，并为每台待处理设备列出卡住它的现场约束与最终可交付设备集合。

```bash
curl -sS http://127.0.0.1:8646/lexmortise/api/lookup \
  -H 'Content-Type: application/json' \
  --data '{"input":{"sample":"workshop"},"key":"shortcut.lock","language":"zh"}'
```

响应中的拒绝码为固定机器值。普通非法词包返回 HTTP 422。批收在批次形状合法时返回 HTTP 200，成员分别给出放行或拒绝。请求长度、并发槽和连接读超时均有上限。

## 复演与样例

```bash
python3 -m lexmortise.walkthrough inspect
python3 -m lexmortise.walkthrough lookup
python3 -m lexmortise.walkthrough receive
python3 -m lexmortise.walkthrough rollout
python3 -m lexmortise.walkthrough rollout-lock
python3 -m lexmortise.walkthrough rollout-deny
```

走查会启动临时回环服务，执行真实请求并显示观察结果。`workshop` 和 `legacy` 是词义一致的两种封装，`revision` 改变一个直接术语的中文译文。`prefix` 的整包尾签、块校验及压缩流均完整，块首前缀超界。`short` 缺失尾部字节。`long` 与 `long-legacy` 各含 3072 个术语，供预算和兼容测量。其余走查名称对应上表的操作。三条上线走查共用同一份工位与交接点清单：`rollout` 重放完整顺序（两条主线交接都引用改译术语，单边先更新暂时失配，独立线只用未改术语可在等待期间上线）；`rollout-lock` 把一条主线交接标为本班必须开放，计划证明主线已无全量顺序并继续交付可独立完成的工位；`rollout-deny` 让中间工位候选为坏包并把末交接设为禁止回退，报告只安排独立线并逐台列出待处理约束。自动化测试延后。

## 字节布局

整数使用大端，偏移从 0 计。首部依次为 `LXM!`、版本 u8、语言数 u8、总词条数 u16、块数 u16。语言目录依序存 u8 长度及 ASCII 标签，首项为源语言。每个块包含编码 u8（0 原样，1 zlib）、记录数 u16、展开量 u32、存储量 u32、展开 CRC32 u32，然后跟存储字节。末尾 32 字节为此前所有原始字节的 SHA-256。

展开块内每条记录以共同前缀长度 u8、后缀长度 u8 和 ASCII 后缀开头。块首的前缀长度为零，随后每条使用与前键的最长公共前缀。接下来是类型 u8。类型 1 带 u8 目标长度及 ASCII 目标键。类型 0 带 u8 语言槽个数，再按槽索引递增存放 u8 槽索引、u16 文本字节数及 UTF-8 文本。源语言槽必须存在。严格接受版本、行数、边界、全局顺序、引用图都成立的词包。
