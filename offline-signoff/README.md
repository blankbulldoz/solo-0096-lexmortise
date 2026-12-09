# 离线签收包 · Lexmortise Offline Sign-off Pack

随 **词榫 Lexmortise** 发布带走的离线签收资料包。合作方在断网工位签收
`.lxm` 离线词包时，用本包把“**事先固定的期望值**”“**已经认可的一对新旧
封装**”和“**可重复的验收步骤**”带到工位；只需要资料包、待签收版本的
`lexmortise/` 源码和 Python 3.10+ 标准库，**不装第三方依赖、不启动服务、
不访问网络**，即可生成 JSON + 中文 Markdown 回执。

本包演练的核心教训：`inspect` / `lookup` / `repack` 能给出字节身份与词义
身份，但如果资料里的期望值也是由“本次待签收程序”当场生成的，那么一次语言
回退错判会让回执看起来全部通过。本包用三层互相独立的证据杜绝这种循环验证：

1. **固定期望** `expectations/pinned.json`：字节 SHA-256、词义身份、拒绝坐标、
   每个关键术语的终点/命中语言/回退标记/逐字文本、两类设备的预期结论，全部在
   发布前冻结；验收器只读不写。
2. **独立裁决器** `tools/lxm_oracle.py`：不导入 `lexmortise` 的纯标准库
   解析/查词实现，直接从 `.lxm` 字节重算事实（含尾签、块、前缀、别名图、
   语言回退），并独立计算两种身份。
3. **待签收程序对照** `tools/signoff_run.py`：以显式路径导入候选
   `lexmortise`，调用其 `decode/describe/Lookup/receive/repack`，把候选
   输出同时与固定期望、独立裁决结果三方对照。

## 目录

```
offline-signoff/
├── README.md                     # 本手册
├── run.sh                        # 一键全流程演练入口（基线→误报演练→假全通过对照→末轮重封）
├── .gitignore
├── expectations/
│   └── pinned.json              # 唯一权威：独立固定的期望值与设备策略
├── fixtures/
│   ├── approved/
│   │   ├── legacy.lxm            # 已认可旧封装（v1/raw/width2）＝介质原件锚点
│   │   └── workshop.lxm          # 已认可新封装（v2/width4）＝同义合法重封
│   ├── drills/
│   │   ├── fallback-source.lxm   # 同文但实际使用源语言的合法包（回退探针）
│   │   ├── revision.lxm          # 改译包（door.lock 中文译文被改）
│   │   ├── short.lxm             # 拒绝样件：尾部截断 → seal_mismatch(offset=301)
│   │   └── prefix.lxm            # 拒绝样件：块首前缀越界 → prefix_span(block=13)
│   ├── reruns/
│   │   └── repack-alt.lxm        # 末轮重封件：legacy 经 repack 转 v2/zlib/width8
│   └── manifests/
│       └── fallback-source.json  # 回退探针包的固定清单（可审计源数据）
├── tools/
│   ├── lxm_oracle.py             # 独立标准库裁决器（也可 CLI 人工抽查）
│   ├── signoff_run.py            # 回执生成器（单批次）
│   ├── run_drills.py             # 四轮演练编排 + 74 项结构化断言 + 报告
│   ├── inject_fault.py           # 把单点回退误报注入候选副本（不改原版本）
│   ├── naive_self_check.py       # 反面演示：期望值由候选自生成时的假全通过
│   └── author_fixtures.py        # 维护者工具：重建夹具并重新冻结 pinned.json
└── receipts/                     # 本次发布自带的演示回执（同事重跑会覆盖/新增）
    ├── baseline/                 # 基线：pristine 候选 / core 批次
    ├── mutation/                 # 误报演练回执 + naive 假全通过对照
    ├── alt-rerun/                # 末轮新重封件回执
    └── drill-report.md           # 74 项断言明细与结论
```

## 两类设备的签收规则

| 设备画像 | 核对依据 | 对 `legacy`（原件） | 对 `workshop` / `repack-alt`（同义重封） | 对 `revision`（改译） | 对 `short`/`prefix` |
| --- | --- | --- | --- | --- | --- |
| `media-archive` 介质原件归档 | 结构合法 + 整包字节 SHA-256 与可信原件锚点逐字节一致 | ✅ accept | ❌ reject `byte_identity_mismatch` | ✅ accept（其自身钉住的原件身份；词义不属本车道） | ❌ reject `structure_invalid` |
| `repack-allowed` 允许旧版转封 | 结构合法 + 词义身份等于认可基线 + 关键术语实际显示的文字/语言/终点证据 | ✅ accept | ✅ accept | ❌ reject `semantic_identity_drift`（点名 `door.lock` zh） | ❌ reject `structure_invalid` |

同一份“词义一致、字节不同”的合法重封，在两类设备上得到**相反但都正确**的
结论：归档设备只认介质原件字节；转封设备认独立词义与实际显示证据。

## 接手同事：从洁净目录生成回执

前置：Python 3.10+（仅标准库）；把本资料包目录与待签收版本根目录
（其下有 `lexmortise/`）放到工位上，例如：

```text
~/handover/offline-signoff/        # 本包（可只拷贝本目录）
~/handover/lexmortise-release/
└── lexmortise/                    # 待签收版本源码（仓库快照或发布包解压）
```

### 方式 A：一键复演全部四个场景（推荐）

```bash
bash ~/handover/offline-signoff/run.sh ~/handover/lexmortise-release
```

脚本以 `python3 -I` 运行，依次完成：

1. **baseline**：对 pristine 候选跑 6 件 core 批次，生成
   `receipts/baseline/receipt.{json,md}`（期望退出码 0）；
2. **mutation**：把候选复制到包内 `.stage/faulty-candidate/`，仅在副本
   `lexmortise/lookup.py` 注入“`fallback.term` @ `zh` 的源语言回退被误报为
   直接 `zh` 译文”的单点故障，用**同一资料包、同一 core 批次**重跑，生成
   `receipts/mutation/receipt.{json,md}`（检出偏差，生成器退出码 3）；
3. **naive 对照**：`naive_self_check.py` 用故障候选自己的输出当期望值，
   生成 `receipts/mutation/naive-self-receipt.json`——它必然
   `all_pass=true`，直观展示旧做法为何失效；
4. **alt-rerun**：pristine 候选跑 7 件 rerun 批次（core + 新重封件
   `repack-alt`），生成 `receipts/alt-rerun/receipt.{json,md}`。

最后执行 77 项结构化断言并写出 `receipts/drill-report.md`；全部断言成立时
`run.sh` 退出码为 0。本次随包演示的结果是 **77/77 通过**。

### 方式 B：只生成一份正式回执

```bash
python3 -I ~/handover/offline-signoff/tools/signoff_run.py \
  --material ~/handover/offline-signoff \
  --candidate ~/handover/lexmortise-release \
  --batch core \
  --run-id my-station-001 \
  --out ~/handover/receipts/my-station-001
```

- `--batch core`：6 件演练批次；`--batch rerun`：再加 `repack-alt` 共 7 件。
- 退出码：`0` 全部通过；`3` 候选与固定期望存在不符（回执仍已写出，见
  `findings`）；`2` 资料包/钉值自身损坏或用法错误。
- 回执同时写出 `receipt.json`（机器证据：三方身份、逐场景对照、设备矩阵、
  候选批收、运行时 repack 复现、findings）与 `receipt.md`（中文人工回执）。

### 人工抽查独立裁决器（可选）

```bash
python3 -I tools/lxm_oracle.py inspect  fixtures/approved/legacy.lxm
python3 -I tools/lxm_oracle.py lookup   fixtures/approved/workshop.lxm shortcut.lock zh
python3 -I tools/lxm_oracle.py inspect  fixtures/drills/prefix.lxm   # 退出码 2 + prefix_span
```

## 误报演练如何被复验抓住

故障副本只改了 `lookup.py` 的语言归属报告，**没有动任何 `.lxm` 字节**。
mutation 回执的第四节给出结构化发现（`receipts/mutation/receipt.md`）：

- **受影响设备**：`repack-allowed`（允许换封装/旧版转封设备的显示语言/终点证据链）；
  `media-archive` 原件归档设备仅依赖字节身份，结论与基线逐单元一致；
- **受影响术语**：成员 `fallback-source`，键 `fallback.term`，请求语言 `zh`；
- **预期语言**：`en`（源语言，`fallback=true`），文本
  “Calibrate before use.”，终点 `fallback.term`；
- **候选误报**：`language=zh, fallback=false`，文本逐字不变；
- **身份未动**：字节 SHA-256
  `5e3adde4…be9a6fa9`、词义身份 `9aa5ff82…037c` 与钉值一致；
- **保留范围**：其余 20 个场景全部通过——包括 `workshop`/`legacy` 中
  `power.wait` @ `zh` 与 `shortcut.lock` @ `ja` 两处真实源语言回退，以及
  别名多跳、日文直译、同字形直接槽等；`revision` 的改译结论、`short`/
  `prefix` 的拒绝、所有 `media-archive` 单元均不变；候选 `receive` 批收
  原序结论仍是 `[接受×4, 拒绝 seal_mismatch, 拒绝 prefix_span]`。

而 `naive-self-receipt.json` 证明：同样的故障候选，若期望值取自候选自身，
23 项自证全部 `pass`、`all_pass=true`。这就是本包必须随发布独立携带钉值与
独立裁决器的原因。

## 末轮重封的复验

`fixtures/reruns/repack-alt.lxm` 是用待签收程序的 `repack` 把已认可旧封装
`legacy.lxm`（v1/raw/width=2）重封为 `version=2, width=8, mode=zlib` 的
产物：词义身份 `c9f883d0…99fbe` 与认可基线（legacy/workshop 共享）相同，
字节 SHA-256 `11cf75ee…643fa` 与原件锚点 `4959c8bc…36556` 不同。

每次运行 `signoff_run.py` 还会用候选 `repack` **当场重放同一操作**：若候选
重封确定，产物必须逐字节等于随包的 `repack-alt.lxm`（回执
`runtime_repack` 字段，MD 第二节有一行结论）。随后设备矩阵给出：

- `media-archive` / `repack-alt`：**reject `byte_identity_mismatch`**
  （重封件不是归档的介质原件）；
- `repack-allowed` / `repack-alt`：**accept
  `independent_semantic_and_display_verified`**（独立词义身份 + 7 组关键
  术语实际显示的文字/语言/终点全部符合钉值）。

## 维护者：更新样件或重新冻结期望值

仅在发布内容变化时执行（验收同事不需要）：

```bash
python3 -I tools/author_fixtures.py \
  --material /path/to/offline-signoff \
  --candidate /path/to/lexmortise-release-root
```

该脚本用候选 `lexmortise.examples`/`build` 生成全部夹具，用
`lxm_oracle` 独立重算身份与错误坐标，并把人工写在脚本 `PIN_SPEC` 中的
术语期望与独立事实逐字段核对后，重写 `expectations/pinned.json`。
`pinned.json` 的任何变更都应经过评审并随发布重新分发；验收运行时不会
重新生成它。若候选版本改变了线格式或错误坐标，`author_fixtures.py` 的
交叉核对会直接失败，提示更新钉值或策略。

## 边界与安全

- 所有工具只读取 `--material` / `--candidate` 指向的路径与夹具文件；
  候选以 `sys.path` 显式插入方式导入，演练故障只写入包内 `.stage/`，
  不修改待签收版本原目录。
- 工具代码全部为 Python 标准库 + 包内 `lxm_oracle`；可在
  `python3 -I`（隔离模式）下运行。
- 回执中的时间戳为生成时刻（UTC）；其余证据（哈希、身份、结论）确定可复现。
- 本包不替代交付接收方对发送方身份的可信渠道确认（见 `PROJECT_SPEC.md`
  “二进制与放行”）；它保证的是**离线验收证据链不依赖被验收程序自证**。
