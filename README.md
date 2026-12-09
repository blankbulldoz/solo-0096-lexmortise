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
```

走查会启动临时回环服务，执行真实请求并显示观察结果。`workshop` 和 `legacy` 是词义一致的两种封装，`revision` 改变一个直接术语的中文译文。`prefix` 的整包尾签、块校验及压缩流均完整，块首前缀超界。`short` 缺失尾部字节。`long` 与 `long-legacy` 各含 3072 个术语，供预算和兼容测量。其余走查名称对应上表的操作。

## 发布检查

`python3 -m lexmortise.release_check`（或 `bash scripts/release-check.sh`）是一套可重复运行的发布检查：它自行启动临时回环服务（端口由系统分配），全部断言走真实 HTTP，覆盖**实际送入核验、查词、CSV、重封四个入口的二进制词包**——样包先经 `GET examples/<id>` 取真实字节，再以标准 Base64 内联提交。单条命令从启动服务进程计时到报告文件落盘须在 15 秒内完成（`--budget` 可调），报告写在 `reports/release-check-report.json` 与 `reports/release-check-report.md`，分别记录实际耗时、覆盖范围和业务错误普查；任一契约不满足或超预算时退出码非零。检查预期来自样例公开含义与上文字节布局：

- **等义双封装**：`workshop`（v2/宽 4）与 `legacy`（v1/宽 2）的 `semantic_id` 相同；`shortcut.lock` 经 `status.secure` 统一查到终点 `door.lock`，中文文本逐字为「门已锁定」；日文请求回退英文 `Door locked`，`power.ready` 的日文原文 `電源準備完了` 原样保留。
- **CSV 保留实际语言**：zh 导出 7 行与公开清单逐行一致，`actual_language` 记录真实命中语言（`power.wait` 仅英文译文，实际语言为 `en` 回退），文本逐字保留；ja 导出中别名行实际语言为 `en`。
- **重封可再次打开**：`workshop` 按 v1/width=2/raw 重封后与 `legacy` 样包逐字节相同；重封包再次 `inspect` 通过、词义身份不变、查词终点不变。`legacy` 默认重封（v2）同样可再打开。
- **`short` 与 `prefix` 四入口一致拒绝**：`short`（workshop 去尾 5 字节）在四个入口均 HTTP 422，一致给出 `seal_mismatch` / `scope=wire` / `offset=301`；`prefix`（首部与语言目录完整、块内首键前缀越界）四入口均 422，一致给出 `prefix_span` / `scope=expanded` / `offset=0` / `block=13`。位置由检查器按字节布局独立重算。
- **全严格前缀扫描**：对 `workshop`（338 字节）与 `legacy`（398 字节）覆盖长度 0..N-1 的全部严格前缀，共 736 个前缀组 × 四入口 = **2,944 次请求**；每组四入口均 422 且拒绝签名一致，并符合格式阶段预期（不足 32 字节为 `short_input`，否则为 `seal_mismatch`，offset 为前缀长度减去尾签区 32 字节）；所有前缀均无查词命中、无 CSV 附件、无重封成品。
- **交错一致性**：屏障同步的正常包/拒绝包交错对重复 5 轮，外加 6 路混合波；每个交错响应与独立顺序请求的状态及内容（JSON 比对对象，附件比对字节哈希与响应头）完全相同。

检查器仅用 Python 标准库；`reports/` 为运行产物，可删除后重跑。

## 字节布局

整数使用大端，偏移从 0 计。首部依次为 `LXM!`、版本 u8、语言数 u8、总词条数 u16、块数 u16。语言目录依序存 u8 长度及 ASCII 标签，首项为源语言。每个块包含编码 u8（0 原样，1 zlib）、记录数 u16、展开量 u32、存储量 u32、展开 CRC32 u32，然后跟存储字节。末尾 32 字节为此前所有原始字节的 SHA-256。

展开块内每条记录以共同前缀长度 u8、后缀长度 u8 和 ASCII 后缀开头。块首的前缀长度为零，随后每条使用与前键的最长公共前缀。接下来是类型 u8。类型 1 带 u8 目标长度及 ASCII 目标键。类型 0 带 u8 语言槽个数，再按槽索引递增存放 u8 槽索引、u16 文本字节数及 UTF-8 文本。源语言槽必须存在。严格接受版本、行数、边界、全局顺序、引用图都成立的词包。
