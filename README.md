# 词榫 · Lexmortise

词榫在浏览器编制和验收设备用的离线术语词包。选用工位样例后，可以查出多跳别名的终点，比较两份完整词包，查看重启块字节图，并导出供应商可复核的 CSV。数据为合成示例，服务仅监听本机回环地址。

## 增量交付

产线固件镜像冻结后，现场只下发少量改译和新增术语。`overlay` 入口接收一份底包（`input`）与一份只含增量的补充清单（`supplement`）：

- 补充清单直接词只写要更新的语言槽；底包已有该直接词时逐槽替换，新增键必须带源语言文本。
- 补充清单别名可指向底包任意键（含多跳别名）；底包已有多跳别名立即解析到新文本。
- 未涉及的键和语言目录保持原样；补充清单若声明 `languages` 必须与底包完全一致。
- 变更底包词条类型（直接词改别名或别名改直接词）拒绝整次交付；底包结构异常、别名引用缺失或成环同样拒绝，且无可下载成品。
- 每次都重新编码并复读成品，交付附 `X-Lexmortise-Added`、`X-Lexmortise-Replaced` 响应头列出新增与替换的键。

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
| `overlay` | `input`、`supplement`，可传 `deliver`、`version`、`width`、`mode` | 底包加增量后复读的 `.lxm` 下载；`deliver:false` 只返回新增与替换键 |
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
python3 -m lexmortise.walkthrough overlay
python3 -m lexmortise.walkthrough overlay-budget
```

走查会启动临时回环服务，执行真实请求并显示观察结果。`workshop` 和 `legacy` 是词义一致的两种封装，`revision` 改变一个直接术语的中文译文。`prefix` 的整包尾签、块校验及压缩流均完整，块首前缀超界。`short` 缺失尾部字节。`long` 与 `long-legacy` 各含 3072 个术语，供预算和兼容测量。其余走查名称对应上表的操作。自动化测试延后。

## 字节布局

整数使用大端，偏移从 0 计。首部依次为 `LXM!`、版本 u8、语言数 u8、总词条数 u16、块数 u16。语言目录依序存 u8 长度及 ASCII 标签，首项为源语言。每个块包含编码 u8（0 原样，1 zlib）、记录数 u16、展开量 u32、存储量 u32、展开 CRC32 u32，然后跟存储字节。末尾 32 字节为此前所有原始字节的 SHA-256。

展开块内每条记录以共同前缀长度 u8、后缀长度 u8 和 ASCII 后缀开头。块首的前缀长度为零，随后每条使用与前键的最长公共前缀。接下来是类型 u8。类型 1 带 u8 目标长度及 ASCII 目标键。类型 0 带 u8 语言槽个数，再按槽索引递增存放 u8 槽索引、u16 文本字节数及 UTF-8 文本。源语言槽必须存在。严格接受版本、行数、边界、全局顺序、引用图都成立的词包。
