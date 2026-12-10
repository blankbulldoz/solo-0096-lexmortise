# 词榫 · Lexmortise

词榫在浏览器编制和验收设备用的离线术语词包。选用工位样例后，可以查出多跳别名的终点，比较两份完整词包，查看重启块字节图，并导出供应商可复核的 CSV。数据为合成示例，服务仅监听本机回环地址。

## 运行

需要 Python 3.10 或更高版本，依赖标准库。浏览器使用原生 HTML、CSS 和 JavaScript。

```bash
python3 -m compileall -q lexmortise
python3 -m lexmortise.server --port 8646
```

用浏览器打开 `http://127.0.0.1:8646`。从左侧样例列表取用词包或上传 `.lxm`，右侧整包核验通过后可开始查读。切换「制包」可获得可修改的术语清单。选择「对照」可上传第二个词包。选择「预算子包」可按必选/可选顺序与字节上限导出可装机子包。批收可选入口样例；使用 HTTP 可同时提交最多四份独立文件。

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
| `subpack` | `input`、`required`、`optional`、`budget`，可传 `version`/`width`/`mode` 或 `packing`，`download:true` 时直接返回裸 `.lxm` | JSON 报告：base64 子包 `wire`/`attachment`、最终 `selected` 键集、`dependencies` 共享依赖、逐项 `decisions` 与 `skipped`；必选闭合超额或输入未核验返回 422 且无附件 |

`subpack` 也接受 `export_subpack`、`subset`、`budget_export` 等别名路由，以及 `required_keys`/`optional_keys`/`max_bytes` 等同义字段名。预算以**最终下载子包的实际字节数**（固定导出封装：版本 2、每块 256 条、`auto` 存储）为准；调用方可用 `packing` 覆盖封装，但同一次选择内的候选试算与最终附件始终使用同一封装。

```bash
curl -sS http://127.0.0.1:8646/lexmortise/api/lookup \
  -H 'Content-Type: application/json' \
  --data '{"input":{"sample":"workshop"},"key":"shortcut.lock","language":"zh"}'
```

响应中的拒绝码为固定机器值。普通非法词包返回 HTTP 422。批收在批次形状合法时返回 HTTP 200，成员分别给出放行或拒绝。请求长度、并发槽和连接读超时均有上限。

## 预算子包（工位裁剪交付）

控制器只预留固定词包空间时，`subpack` 从一份**已整包核验通过**的词包导出可装机子包：

- `required` 是有优先顺序（至少必须全部保留）的键，`optional` 是按给定顺序尝试的键，`budget` 是最终 `.lxm` 的实际字节上限。
- 选一个别名就闭合它的整条引用链（如 `shortcut.lock → status.secure → door.lock`）；多个选中键共享的依赖在键集和字节中只计一次。
- 先编码全部必选的闭合并核对字节；必选闭合本身超额时返回 422 `required_over_budget`（含 `budget`、`bytes`、`overflow`、`required_keys` 原因字段），响应不含附件。
- 随后按顺序逐个尝试可选项：每个候选都真实重新编码并以最终线长判定；放得下就保留，放不下记入 `skipped`（含 `candidate_bytes` 与 `overflow`），**继续尝试后面更小的项**，不因一项超额而中断。
- 成功响应里的 `wire` 是可直接落盘的子包 base64；用 `inspect`/`lookup` 复读，终点与实际命中语言和原包一致；`semantic_id` 只由语言契约与保留词条决定，与来源包的重启宽度、版本和存储形式无关。

小规模对照（走查内置断言同一组固定数字）：源样例 `workshop`，必选 `['status.secure']`（闭合为 `status.secure`、`door.lock`，132 字节），可选顺序 `['power.ready','sensor.wake','shortcut.lock']`，预算 **147**。前两个独立直接项的候选分别为 191、170 字节而跳过；最后的 `shortcut.lock` 与必选链共享 `door.lock`，候选恰为 147 字节而留下，最终键集为 `door.lock`、`shortcut.lock`、`status.secure`。同一输入把预算降到 **131**，必选闭合 132 字节已超额，返回原因且无附件。同样参数分别提交给同义两种封装 `workshop`（版本 2、宽 4）与 `legacy`（版本 1、宽 2），下载子包键集与 `semantic_id` 相同（固定导出封装下连字节都相同）。

长表性能对照：取内置 `long` 词表字典序前 512 键作为可选，其中首个别名 `panel.indicator.l0003`（链到 `panel.indicator.l0002`）作为必选，预算 8192；相同本机请求连续 5 次到读完响应的中位耗时由 `python3 -m lexmortise.walkthrough subpack` 实测并断言不超过 2 秒（当前环境约 0.36 秒）。

```bash
curl -sS http://127.0.0.1:8646/lexmortise/api/subpack \
  -H 'Content-Type: application/json' \
  --data '{"input":{"sample":"workshop"},"required":["status.secure"],"optional":["power.ready","sensor.wake","shortcut.lock"],"budget":147}' \
  | python3 -c 'import sys,json,base64; r=json.load(sys.stdin); open("subpack.lxm","wb").write(base64.b64decode(r["wire"])); print(r["selected"], r["bytes"], [s["key"] for s in r["skipped"]])'
```

## 复演与样例

```bash
python3 -m lexmortise.walkthrough inspect
python3 -m lexmortise.walkthrough lookup
python3 -m lexmortise.walkthrough receive
python3 -m lexmortise.walkthrough subpack
```

走查会启动临时回环服务，执行真实请求并显示观察结果。`subpack` 覆盖预算对照、必选超额无附件、坏包无附件、两种同义封装键集与词义身份一致，以及长表 512 键五次请求的中位耗时断言。`workshop` 和 `legacy` 是词义一致的两种封装，`revision` 改变一个直接术语的中文译文。`prefix` 的整包尾签、块校验及压缩流均完整，块首前缀超界。`short` 缺失尾部字节。`long` 与 `long-legacy` 各含 3072 个术语，供预算和兼容测量。其余走查名称对应上表的操作。自动化测试延后。

## 字节布局

整数使用大端，偏移从 0 计。首部依次为 `LXM!`、版本 u8、语言数 u8、总词条数 u16、块数 u16。语言目录依序存 u8 长度及 ASCII 标签，首项为源语言。每个块包含编码 u8（0 原样，1 zlib）、记录数 u16、展开量 u32、存储量 u32、展开 CRC32 u32，然后跟存储字节。末尾 32 字节为此前所有原始字节的 SHA-256。

展开块内每条记录以共同前缀长度 u8、后缀长度 u8 和 ASCII 后缀开头。块首的前缀长度为零，随后每条使用与前键的最长公共前缀。接下来是类型 u8。类型 1 带 u8 目标长度及 ASCII 目标键。类型 0 带 u8 语言槽个数，再按槽索引递增存放 u8 槽索引、u16 文本字节数及 UTF-8 文本。源语言槽必须存在。严格接受版本、行数、边界、全局顺序、引用图都成立的词包。
