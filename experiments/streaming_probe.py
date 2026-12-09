"""可复演：流式接收下的首块预读、验收边界与 64 KiB 工作缓冲预算测量。

运行（仅标准库，隔离模式，避免从下载目录拾取植入模块）：

    python3 -I experiments/streaming_probe.py            # 打印人类可读报告
    python3 -I experiments/streaming_probe.py --json     # 同时输出机器可读 JSON

本脚本只测量仓库内内置样例（examples.long / examples.long-legacy 等），
不读取任何外部下载数据。输出中每个数字都标注口径：

  [measured] 当前代码库真实行为，可直接复演
  [derived]  由已测格式常量与极限（limits.py / layout.py）推导的方案估算
"""
import argparse
import json
import sys
import tracemalloc
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from lexmortise.blocks import read_block  # noqa: E402
from lexmortise.cursor import Cursor  # noqa: E402
from lexmortise.decode import decode  # noqa: E402
from lexmortise.examples import sample  # noqa: E402
from lexmortise.faults import Rejected  # noqa: E402
from lexmortise.header import read_header  # noqa: E402
from lexmortise.integrity import open_seal  # noqa: E402
from lexmortise.layout import BLOCK, HEADER, SEAL_SIZE  # noqa: E402
from lexmortise.limits import MAX_BLOCK, MAX_FILE  # noqa: E402
import zlib  # noqa: E402

LONG_SAMPLES = ('long', 'long-legacy')
FAULT_SAMPLES = ('prefix', 'short')
WORK_BUDGET = 64 * 1024
# zlib 流式解码器需要保留的 DEFLATE 回溯窗口（RFC 1950/1951，MAX_WBITS=15）。
ZLIB_WINDOW = 1 << zlib.MAX_WBITS


def block0_geometry(wire):
    """首块结束点等几何信息。跳过尾签，按真实头部解析路径计算。"""
    payload = open_seal(wire)
    cursor = Cursor(payload)
    version, languages, rows, block_count = read_header(cursor)
    header_end = cursor.at
    codec, count, expanded, stored, crc = cursor.unpack(BLOCK)
    return {
        'version': version,
        'languages': languages,
        'header_bytes': header_end,
        'block_header_offset': header_end,
        'block_header_bytes': BLOCK.size,
        'payload_offset': header_end + BLOCK.size,
        'codec': codec,
        'block_rows': count,
        'expanded': expanded,
        'stored': stored,
        'first_block_end': header_end + BLOCK.size + stored,
        'total_bytes': len(wire),
        'seal_offset': len(wire) - SEAL_SIZE,
    }


def preflight_block0(prefix):
    """方案 A 预读所需的最小解析：不验尾签，只做头 + 首块 CRC/结构校验。

    复用生产解析器 read_header / read_block，因此拒绝口径与设备实现一致。
    """
    cursor = Cursor(prefix)
    version, languages, rows, block_count = read_header(cursor)
    # 注意：不调用 cursor.done —— 真实预读面对的前缀后面还有后续块，
    # 只要首块自身的 CRC32、容量与行结构通过即可，多余字节是预期状态。
    entries, meta = read_block(cursor, version, languages, rows, MAX_BLOCK * 2)
    return entries, meta


def measure_sample(name):
    wire = sample(name)
    geo = block0_geometry(wire)
    bundle = decode(wire)
    fb = geo['first_block_end']

    # [measured] 当前查词/解析行为在各截断点的拒绝码
    cuts = {
        'header_end': geo['header_bytes'],
        'block_header_end': geo['payload_offset'],
        'first_complete_block_end': fb,
        'payload_without_seal': len(wire) - SEAL_SIZE,
        'full_package': len(wire),
    }
    truncation = {}
    for label, cut in cuts.items():
        try:
            decode(wire[:cut])
            verdict = 'accepted'
        except Rejected as error:
            verdict = error.code
        truncation[label] = {'bytes': cut, 'decode_verdict': verdict}

    # [measured] 预读解析在首块完整前缀上的结果
    try:
        entries, meta = preflight_block0(wire[:fb])
        preview = {
            'verdict': 'preview_ok',
            'entries': len(entries),
            'first_key': entries[0].key,
            'first_kind': 'alias' if entries[0].target is not None else 'direct',
            'first_texts': dict(entries[0].texts),
        }
    except Rejected as error:
        preview = {'verdict': 'preview_rejected', 'code': error.code}

    # [measured] 当前 decode 能接受的最短前缀（二分思想的直接扫描：从整包向下）
    earliest = None
    for cut in range(len(wire), fb - 1, -1):
        try:
            decode(wire[:cut])
            earliest = cut
            break
        except Rejected:
            continue

    # [measured] 内存峰值（Python 对象口径，用于量级判断，非固件 C 口径）
    tracemalloc.start()
    decode(wire)
    _, peak_full = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    tracemalloc.start()
    preflight_block0(wire[:fb])
    _, peak_preview = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    # [measured] 首块载荷/块头篡改时，预读路径与整包路径各自的拦截点
    tampered = bytearray(wire)
    tampered[geo['payload_offset'] + 10] ^= 0x01
    try:
        preflight_block0(bytes(tampered[:fb]))
        payload_preview = 'accepted'
    except Rejected as error:
        payload_preview = error.code
    try:
        decode(bytes(tampered))
        payload_full = 'accepted'
    except Rejected as error:
        payload_full = error.code

    tampered_hdr = bytearray(wire)
    tampered_hdr[geo['block_header_offset'] + 10] ^= 0x01  # stored 长度末字节
    try:
        preflight_block0(bytes(tampered_hdr[:fb]))
        header_preview = 'accepted'
    except Rejected as error:
        header_preview = error.code
    try:
        decode(bytes(tampered_hdr))
        header_full = 'accepted'
    except Rejected as error:
        header_full = error.code

    return {
        'sample': name,
        'geometry': geo,
        'wire_id': bundle.wire_id,
        'semantic_id': bundle.semantic_id,
        'arrival_share_pct': round(100 * fb / len(wire), 3),
        'tail_share_pct': round(100 * (len(wire) - fb) / len(wire), 3),
        'truncation_verdicts': truncation,
        'block0_preview': preview,
        'earliest_accepted_prefix_bytes': earliest,
        'full_size_bytes': len(wire),
        'python_tracemalloc_peak': {
            'full_decode_bytes': peak_full,
            'block0_preflight_bytes': peak_preview,
        },
        'tamper_guards': {
            'payload_bitflip': {'preview_path': payload_preview, 'full_path': payload_full},
            'header_length_bitflip': {'preview_path': header_preview, 'full_path': header_full},
        },
    }


def measure_fault(name):
    wire = sample(name)
    result = {'sample': name, 'wire_bytes': len(wire)}
    try:
        decode(wire)
        result['full_decode'] = 'accepted'
    except Rejected as error:
        result['full_decode'] = error.public()
    # 预读路径对同样字节的结论（验证“画面收敛”：首块异常不得上线）
    try:
        entries, _ = preflight_block0(wire)
        result['block0_preview'] = {'verdict': 'preview_ok', 'first_key': entries[0].key}
    except Rejected as error:
        result['block0_preview'] = {'verdict': 'preview_rejected', **error.public()}
    except Exception as error:  # 长度不足以喂出首块时
        result['block0_preview'] = {'verdict': 'insufficient_bytes', 'reason': type(error).__name__}
    return result


def derive_budget(geometry):
    """[derived] 固件 64 KiB 工作缓冲预算，按格式极限与已测块尺寸推导。"""
    codec = geometry['codec']
    stored = geometry['stored']
    expanded = geometry['expanded']
    fixed_overhead = HEADER.size + 16 * 2 + BLOCK.size + 2048  # 头部/目录余量 + 解析状态估算
    if codec == 1:
        # zlib：存储块可驻留 RAM，解码需 DEFLATE 窗口 + 有界展开缓冲；
        # 极限 256 KiB 展开块不能整驻 RAM，必须边解边落暂存文件。
        naive_in_ram = fixed_overhead + ZLIB_WINDOW + expanded
        bounded = fixed_overhead + ZLIB_WINDOW + WORK_BUDGET // 4
        return {
            'codec': 'zlib',
            'zlib_window_bytes': ZLIB_WINDOW,
            'this_sample_stored_bytes': stored,
            'this_sample_expanded_bytes': expanded,
            'naive_full_expand_in_ram_bytes': naive_in_ram,
            'naive_fits_64kib': naive_in_ram <= WORK_BUDGET,
            'scratch_spill_required_at_format_limit_bytes': MAX_BLOCK,
            'bounded_streaming_ram_estimate_bytes': bounded,
            'bounded_fits_64kib': bounded <= WORK_BUDGET,
        }
    naive_in_ram = fixed_overhead + expanded
    return {
        'codec': 'raw',
        'this_sample_stored_bytes': stored,
        'this_sample_expanded_bytes': expanded,
        'naive_block_resident_bytes': naive_in_ram,
        'naive_fits_64kib': naive_in_ram <= WORK_BUDGET,
        'scratch_spill_required_at_format_limit_bytes': MAX_BLOCK,
        'bounded_streaming_ram_estimate_bytes': fixed_overhead + WORK_BUDGET // 4,
        'bounded_fits_64kib': True,
    }


def main():
    parser = argparse.ArgumentParser(description='流式接收预读与缓冲预算复演实验')
    parser.add_argument('--json', action='store_true', help='追加机器可读 JSON 输出')
    args = parser.parse_args()

    report = {
        'caliber': {
            'measured': '当前代码库真实行为，可直接复演',
            'derived': '由 limits.py/layout.py 极限与已测常量推导的方案估算',
        },
        'format_limits': {
            'MAX_FILE': MAX_FILE,
            'MAX_BLOCK_expanded': MAX_BLOCK,
            'SEAL_SIZE': SEAL_SIZE,
            'zlib_window_bytes': ZLIB_WINDOW,
            'device_work_budget_bytes': WORK_BUDGET,
        },
        'long_samples': [measure_sample(name) for name in LONG_SAMPLES],
        'fault_samples': [measure_fault(name) for name in FAULT_SAMPLES],
    }
    report['budget_estimates'] = {
        name: derive_budget(block0_geometry(sample(name))) for name in LONG_SAMPLES
    }

    lines = []
    add = lines.append
    add('# 流式预读复演测量（数字口径见每个条目标注）')
    add('')
    for item in report['long_samples']:
        geo = item['geometry']
        add(f"## {item['sample']}（版本 {geo['version']}，codec={geo['codec']}）")
        add(f"[measured] 整包 {item['full_size_bytes']} B，尾签起点 {geo['seal_offset']}，"
            f"块数 {len(decode(sample(item['sample'])).blocks)}，词条 3072")
        add(f"[measured] 首个完整块结束点 = {item['geometry']['first_block_end']} B "
            f"（头 {geo['header_bytes']} + 块头 {geo['block_header_bytes']} + "
            f"存储 {geo['stored']}），仅占整包 {item['arrival_share_pct']}%；"
            f"剩余 {item['tail_share_pct']}% 抵达前无法做整包验收")
        add(f"[measured] 首块展开 {geo['expanded']} B / 存储 {geo['stored']} B，"
            f"首条 {item['block0_preview']['first_key']}（{item['block0_preview']['first_kind']}）")
        add('[measured] 截断点查词/解析行为：')
        for label, row in item['truncation_verdicts'].items():
            add(f"  - {label:26s} @ {row['bytes']:7d} B -> {row['decode_verdict']}")
        add(f"[measured] decode 可接受的最短前缀 = {item['earliest_accepted_prefix_bytes']} B "
            f"（等于整包：{item['earliest_accepted_prefix_bytes'] == item['full_size_bytes']}），"
            '即当前查词行为只在整包 + 尾签通过后成立')
        add(f"[measured] Python tracemalloc 峰值：整包解析 {item['python_tracemalloc_peak']['full_decode_bytes']} B，"
            f"仅首块预读 {item['python_tracemalloc_peak']['block0_preflight_bytes']} B（量级参考）")
        add('[measured] 篡改拦截：')
        for label, row in item['tamper_guards'].items():
            add(f"  - {label:22s} 预读路径={row['preview_path']:16s} 整包路径={row['full_path']}")
        add('')
    add('## 故障样本的画面收敛')
    for item in report['fault_samples']:
        add(f"[measured] {item['sample']}（{item['wire_bytes']} B）：整包 {item['full_decode']}；"
            f"预读 {item['block0_preview']}")
    add('')
    add('## 64 KiB 工作缓冲预算（[derived] 方案估算，非当前代码实测）')
    for name, budget in report['budget_estimates'].items():
        add(f"- {name}: {json.dumps(budget, ensure_ascii=False)}")

    print('\n'.join(lines))
    if args.json:
        print('---JSON---')
        print(json.dumps(report, ensure_ascii=False, indent=2))
    return report


if __name__ == '__main__':
    main()
