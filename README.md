# 词榫 · Lexmortise

词榫在浏览器编制和验收设备用的离线术语词包。选用工位样例后，可以查出多跳别名的终点，比较两份完整词包，查看重启块字节图，并导出供应商可复核的 CSV。数据为合成示例，服务仅监听本机回环地址。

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
| `review/start` | `input`、`prefix`、`language`，可传 `limit` | 建立审阅记录并返回首页每条键的实际查读证据 |
| `review/confirm` | `record` 或 `record_id`、`input` | 按确认位置确认下一页，证据入记录并推进游标，返回后续页 |
| `review/resume` | `record` 或 `record_id`、`input` | 用新版词包核对全部已审证据与已审区间，返回 `current` 续读页或 `review_required` 最早受影响键 |
| `review/verify` | `record` 或 `record_id`，可传 `input` | 逐条复核已确认证据能否在指定词包上原样重现 |

`GET examples` 返回样例目录和可编辑清单，`GET examples/<id>` 下载实际样包。`GET review/records` 列出落地记录，`GET review/records/<id>` 取回一份记录。

```bash
curl -sS http://127.0.0.1:8646/lexmortise/api/lookup \
  -H 'Content-Type: application/json' \
  --data '{"input":{"sample":"workshop"},"key":"shortcut.lock","language":"zh"}'
```

响应中的拒绝码为固定机器值。普通非法词包返回 HTTP 422。批收在批次形状合法时返回 HTTP 200，成员分别给出放行或拒绝。请求长度、并发槽和连接读超时均有上限。

### 审阅续读与确认记录

术语审阅按固定筛选前缀和一个选定审阅语言逐页进行。`review/start` 取前缀下前 `limit`（1–200，默认 30）个键，并对每个键执行与查词完全相同的别名解析和语言回退，把请求键、终点、实际命中语言、逐字显示文本和回退标记作为证据随首页返回；审阅者确认本页后，`review/confirm` 把这些证据写入记录并把游标推进到页末键。记录格式为 `lexmortise.review-record/1`，每次确认原子落地到状态目录（默认 `~/.lexmortise/review-records/`，可用 `--review-dir` 或环境变量 `LEXMORTISE_REVIEW_DIR` 改道），也可以把响应中的 `record` JSON 导出为文件、由另一个客户端导入后继续——服务端不保留词包字节，记录本身就是可交接的审阅凭据。

两页之间另一工位交来新版词包时，用同一份记录调用 `review/resume`：服务端在同一前缀下对全部已确认键重新查读，并把“到游标键为止的前缀窗口”与记录的有序键列对齐。若所有已审键的显示文字、实际语言和终点三元组仍相同，且已审区间没有插入或删除，响应为 `status:"current"`，只返回游标之后新版的剩余页（不重新交回已审页）；若存在插入、删除或实际查读变化，响应为 `status:"review_required"`，给出 `earliest_affected_key`（按字节序最早的新增、删除或变化键）、逐条 `changes`（含旧/新证据与 `text_changed`、`language_changed`、`terminal_changed` 原因）以及从该键开始的 `restart_page`，记录游标保持不动，审阅者据此从最早受影响处重新检查。新版词包未通过整包核验时入口直接返回 422（如 `seal_mismatch`、`prefix_span`），任何位置都不推进；记录格式损坏返回 `review_record`，记录号不存在返回 404 `review_record_missing`。`review/verify` 用任意一份完整词包逐条重放已确认证据，返回 matched/mismatches，供换客户端后验收“已确认内容仍能复核”。

浏览器工位新增「审阅续读」标签页：选择已核验词包、前缀和语言后开始/确认，载入新版词包并核验后即可“用当前词包核对续读”，还支持导出/导入记录 JSON 与按记录号读取。`python3 -m lexmortise.walkthrough review` 用真实 HTTP 完整复演：`workshop` 前缀 `s` 下多跳别名 `shortcut.lock`（终点在该前缀之外的 `door.lock`）随 `revision` 改译而变化、对照版只改未读的 `power.ready` 时两种不同处理；83 条长词表以 v1/原样与 v2/zlib 两种同义封装按 47 键首页交替翻到 83 条并逐页核对查读；同一份 47 键记录分别试“已审区间加一键删一键（总数与页末键不变）”（落到最早新增键 `review.long.k0000`）与“只改页末之后的 `k0050`”（准确接续并看到未审区间变化）；第二个客户端凭记录文件和记录号复核 47/47，坏包两次推进尝试均被拒且游标停在 `k0047`。

## 复演与样例

```bash
python3 -m lexmortise.walkthrough inspect
python3 -m lexmortise.walkthrough lookup
python3 -m lexmortise.walkthrough receive
python3 -m lexmortise.walkthrough review
```

走查会启动临时回环服务，执行真实请求并显示观察结果。`workshop` 和 `legacy` 是词义一致的两种封装，`revision` 改变一个直接术语的中文译文。`prefix` 的整包尾签、块校验及压缩流均完整，块首前缀超界。`short` 缺失尾部字节。`long` 与 `long-legacy` 各含 3072 个术语，供预算和兼容测量。其余走查名称对应上表的操作。自动化测试延后。

## 字节布局

整数使用大端，偏移从 0 计。首部依次为 `LXM!`、版本 u8、语言数 u8、总词条数 u16、块数 u16。语言目录依序存 u8 长度及 ASCII 标签，首项为源语言。每个块包含编码 u8（0 原样，1 zlib）、记录数 u16、展开量 u32、存储量 u32、展开 CRC32 u32，然后跟存储字节。末尾 32 字节为此前所有原始字节的 SHA-256。

展开块内每条记录以共同前缀长度 u8、后缀长度 u8 和 ASCII 后缀开头。块首的前缀长度为零，随后每条使用与前键的最长公共前缀。接下来是类型 u8。类型 1 带 u8 目标长度及 ASCII 目标键。类型 0 带 u8 语言槽个数，再按槽索引递增存放 u8 槽索引、u16 文本字节数及 UTF-8 文本。源语言槽必须存在。严格接受版本、行数、边界、全局顺序、引用图都成立的词包。
