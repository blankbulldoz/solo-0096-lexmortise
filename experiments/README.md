# 复演实验

本目录保存设计决策所依据的可复演测量，不依赖第三方包，仅使用 Python 标准库。

## streaming_probe.py — 流式预读、验收边界与 64 KiB 缓冲预算

```bash
python3 -I experiments/streaming_probe.py            # 人类可读报告
python3 -I experiments/streaming_probe.py --json     # 报告 + 机器可读 JSON
```

`-I`（隔离模式）确保不从当前目录或下载目录拾取植入模块；仓库根目录由脚本按
`__file__` 自行定位，无需设置 `PYTHONPATH`（该变量在隔离模式下也会被忽略）。

测量对象全部为仓库内置样例（`lexmortise/examples.py`）：

- `long`：版本 2、zlib 块、3072 词条的长词表；
- `long-legacy`：版本 1、原样块、与 `long` 词义身份一致的旧封装；
- `prefix`：块内前缀超界的首块结构异常样本；
- `short`：尾部截断样本。

输出中每条数字带口径标注：

- `[measured]`：当前代码库真实行为（块结束点、截断拒绝码、篡改拦截点、内存峰值等）；
- `[derived]`：按格式极限与已测常量推导的方案估算（固件 64 KiB 工作缓冲预算）。

最近一次运行快照见 `results/streaming_probe_snapshot.txt`。决策记录见
`docs/decisions/0001-streaming-first-block-preview.md`。
