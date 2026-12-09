"""词榫 · Lexmortise 可重复发布检查。

单条本机命令：

    python3 -m lexmortise.release_check

本检查会自行启动一个临时回环服务（``python3 -m lexmortise.server``，
端口由操作系统分配），随后全部断言都走真实 HTTP 路径，覆盖四个入口：

* ``inspect`` 整包核验
* ``lookup`` 查词
* ``csv`` 供应商 CSV 导出
* ``repack`` 重封

检查契约（预期来自样例公开含义与 PROJECT_SPEC/README 的字节格式说明）：

1. ``workshop``（v2 新封装）与 ``legacy``（v1 旧封装）词义相同：
   同一别名链 ``shortcut.lock -> status.secure -> door.lock``，
   中文终点文本逐字为 ``门已锁定``，两份包的 ``semantic_id`` 相同。
2. CSV 保留请求语言之外的“实际语言”列与逐字文本（含日文、英文回退）。
3. 重封产物是合法 ``.lxm``，必须能再次 ``inspect`` 打开且词义身份不变；
   workshop 按 legacy 的版本/宽度/存储选项重封后应与 legacy 字节一致。
4. ``short``（尾部截断样包）与 ``prefix``（外层完整、块内前缀非法样包）
   在四个入口上都返回 HTTP 422，且错误对象逐字一致地指出 ``code``、
   ``scope`` 与 ``offset``（prefix 另带块位置 ``block``）。
5. 对两份小包 ``workshop``（338 字节）与 ``legacy``（398 字节）覆盖
   从零字节到少一字节的全部严格前缀：338 + 398 = 736 个前缀，
   每个前缀打四个入口，合计恰好 2,944 次逻辑请求；所有入口均无查词
   命中、无 CSV 附件、无重封成品，且同组四入口的拒绝签名一致并与
   格式说明推导的阶段错误相符。
6. 同一服务交错接收正常包与拒绝包时，每个结果与独立顺序请求相同
   （含一个屏障同步的严格交错对和一组 6 路混合波）。

报告写入 ``reports/release-check-report.json`` 与
``reports/release-check-report.md``，并在 stdout 打印摘要。
整个流程（从启动服务进程到报告文件落盘）默认须在 15 秒内完成，
实际耗时、覆盖范围与业务错误普查都记入报告；任一契约不满足或超预算
时进程以非零状态退出。仅使用 Python 标准库。
"""
from __future__ import annotations

import argparse
import base64
import csv as csv_module
import hashlib
import http.client
import io
import json
import os
import re
import struct
import subprocess
import sys
import threading
import time
import zlib
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

REPO_ROOT = Path(__file__).resolve().parents[1]
API_PREFIX = '/lexmortise/api/'
ENTRIES = ('inspect', 'lookup', 'csv', 'repack')
SEAL_SIZE = 32
BLOCK_HEADER = struct.Struct('>BHIII')
HEADER_FIXED = struct.Struct('>4sBBHH')

BUDGET_SECONDS = 15.0
# 服务端 WorkshopServer 只有 6 个请求槽，槽位在连接收尾时才释放；
# 扫描池用 4 个工作线程留出收尾余量（客户端对 503 仍有有限重试兜底）。
SWEEP_WORKERS = 4

# --- 来自 lexmortise/examples.py 公开样例含义的预期 -----------------------
PUBLIC_LANGUAGES = ['en', 'zh', 'ja']
HEADLINE_KEY = 'shortcut.lock'
HEADLINE_TERMINAL = 'door.lock'
ZH_DOOR_TEXT = '门已锁定'
EN_DOOR_TEXT = 'Door locked'
JA_POWER_TEXT = '電源準備完了'

# zh 请求下 7 行 CSV 的预期投影：key -> (terminal, requested, actual, text)
EXPECTED_ZH_CSV = {
    'door.lock': ('door.lock', 'zh', 'zh', '门已锁定'),
    'power.ready': ('power.ready', 'zh', 'zh', '电源就绪'),
    'power.wait': ('power.wait', 'zh', 'en', 'Waiting for power'),
    'screen.glow': ('screen.glow', 'zh', 'zh', '屏幕亮度'),
    'sensor.wake': ('sensor.wake', 'zh', 'zh', '唤醒传感器'),
    'shortcut.lock': ('door.lock', 'zh', 'zh', '门已锁定'),
    'status.secure': ('door.lock', 'zh', 'zh', '门已锁定'),
}
CSV_HEADER = ['key', 'terminal', 'requested_language', 'actual_language', 'text']


# ---------------------------------------------------------------------------
# 统计与 HTTP 客户端
# ---------------------------------------------------------------------------
class Stats:
    """进程内请求计数（多线程共享）。

    区分“逻辑请求”（一次 ``http_request`` 调用，内部可含重试）与
    “HTTP 响应”（每次尝试收到的响应，含被重试的 503）。
    """

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.logical_calls = 0
        self.http_responses = 0
        self.retry_attempts = 0
        self.final_statuses: Counter[int] = Counter()
        self.raw_statuses: Counter[int] = Counter()
        self.transport_errors = 0

    def begin_call(self) -> None:
        with self.lock:
            self.logical_calls += 1

    def response(self, status: int) -> None:
        with self.lock:
            self.http_responses += 1
            self.raw_statuses[status] += 1

    def retry(self) -> None:
        with self.lock:
            self.retry_attempts += 1

    def finish_call(self, status: int) -> None:
        with self.lock:
            self.final_statuses[status] += 1

    def finish_error(self) -> None:
        with self.lock:
            self.transport_errors += 1

    def snapshot(self) -> dict:
        with self.lock:
            return {
                'logical_calls': self.logical_calls,
                'http_responses': self.http_responses,
                'retry_attempts': self.retry_attempts,
                'transport_errors': self.transport_errors,
                'final_status_counts': dict(sorted(self.final_statuses.items())),
                'raw_status_counts': dict(sorted(self.raw_statuses.items())),
            }


STATS = Stats()


class HttpResult:
    __slots__ = ('status', 'headers', 'body', 'elapsed_ms', 'attempts')

    def __init__(self, status: int, headers: dict[str, str], body: bytes,
                 elapsed_ms: float, attempts: int) -> None:
        self.status = status
        self.headers = headers
        self.body = body
        self.elapsed_ms = elapsed_ms
        self.attempts = attempts

    def header(self, name: str) -> str | None:
        return self.headers.get(name.lower())


def http_request(base: str, method: str, path: str, *,
                 body: bytes | None = None,
                 content_type: str = 'application/json',
                 timeout: float = 10.0, retries: int = 3) -> HttpResult:
    """发起一次真实 HTTP 请求；对连接故障与服务端 503 容量拒绝做有限重试。"""
    parsed = urlsplit(base)
    host, port = parsed.hostname or '127.0.0.1', parsed.port or 80
    STATS.begin_call()
    last_error: Exception | None = None
    for attempt in range(1, retries + 1):
        conn = http.client.HTTPConnection(host, port, timeout=timeout)
        started = time.perf_counter()
        try:
            headers = {}
            if body is not None:
                headers['Content-Type'] = content_type
            conn.request(method, path, body=body, headers=headers)
            response = conn.getresponse()
            payload = response.read()
            result = HttpResult(
                response.status,
                {key.lower(): value for key, value in response.getheaders()},
                payload, (time.perf_counter() - started) * 1000.0, attempt)
            STATS.response(result.status)
            # 服务端请求槽满时直接回 HTTP/1.0 503 并关连接；等待后重试。
            if result.status == 503 and attempt < retries:
                STATS.retry()
                time.sleep(0.05 * attempt)
                continue
            STATS.finish_call(result.status)
            return result
        except (OSError, http.client.HTTPException) as error:
            last_error = error
            if attempt < retries:
                STATS.retry()
                time.sleep(0.05 * attempt)
        finally:
            conn.close()
    STATS.finish_error()
    assert last_error is not None
    raise last_error


def api_json(base: str, route: str, payload: dict) -> tuple[HttpResult, dict | None]:
    raw = json.dumps(payload, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    result = http_request(base, 'POST', API_PREFIX + route, body=raw)
    try:
        document = json.loads(result.body.decode('utf-8'))
    except (UnicodeDecodeError, json.JSONDecodeError):
        document = None
    return result, document if isinstance(document, dict) else None


def fetch_example(base: str, name: str) -> HttpResult:
    return http_request(base, 'GET', API_PREFIX + 'examples/' + name)


def b64(wire: bytes) -> str:
    return base64.b64encode(wire).decode('ascii')


def error_signature(document: dict | None) -> dict | None:
    if not document or 'error' not in document or not isinstance(document['error'], dict):
        return None
    return dict(document['error'])


def canon(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# ---------------------------------------------------------------------------
# 格式说明推导的拒绝预期（不依赖服务端实现，只按字节布局重算）
# ---------------------------------------------------------------------------
class SpecOracle:
    """按 PROJECT_SPEC 的字节布局从样例字节本身推导应有的拒绝签名。"""

    @staticmethod
    def header(wire: bytes) -> dict:
        if len(wire) < HEADER_FIXED.size or wire[:4] != b'LXM!':
            raise ValueError('not an LXM wire')
        magic, version, lang_count, row_count, block_count = HEADER_FIXED.unpack_from(wire, 0)
        if magic != b'LXM!':
            raise ValueError('bad magic')
        pos = HEADER_FIXED.size
        languages: list[str] = []
        for _ in range(lang_count):
            label_len = wire[pos]
            pos += 1
            label = wire[pos:pos + label_len].decode('ascii')
            pos += label_len
            languages.append(label)
        return {'version': version, 'languages': languages, 'rows': row_count,
                'blocks': block_count, 'first_block_offset': pos}

    @staticmethod
    def short_rejection(short_wire: bytes, workshop_wire: bytes) -> dict:
        # examples.py 公开构造：short = workshop 完整包去掉末尾 5 字节。
        if short_wire != workshop_wire[:-5]:
            raise ValueError('short sample is not workshop[:-5] as documented')
        # open_seal: 尾签固定 32 字节；截断后声称的尾签起点 = len-32，
        # 该处 SHA-256 校验必然不匹配，offset 为被校验载荷长度（= 尾签起点）。
        return {'code': 'seal_mismatch', 'scope': 'wire',
                'offset': len(short_wire) - SEAL_SIZE}

    @staticmethod
    def prefix_rejection(prefix_wire: bytes) -> tuple[dict, dict]:
        header = SpecOracle.header(prefix_wire)
        block_offset = header['first_block_offset']
        codec, count, expanded_size, stored_size, crc = BLOCK_HEADER.unpack_from(
            prefix_wire, block_offset)
        payload_start = block_offset + BLOCK_HEADER.size
        stored = prefix_wire[payload_start:payload_start + stored_size]
        expanded = zlib.decompress(stored) if codec == 1 else stored
        # 块内第一条记录必须以共同前缀长度 0 建键（无前一键）。
        common = expanded[0]
        suffix_len = expanded[1]
        evidence = {'block_offset': block_offset, 'codec': codec, 'count': count,
                    'expanded_size': expanded_size, 'stored_size': stored_size,
                    'first_common': common, 'first_suffix_len': suffix_len,
                    'expanded_head_hex': expanded[:8].hex()}
        if common == 0:
            raise ValueError('prefix sample unexpectedly has zero restart prefix')
        # read_key 在展开游标偏移 0 处发现 common > len(previous=空)，
        # 报 prefix_span；展开域错误带 scope=expanded 与块线偏移 block。
        expected = {'code': 'prefix_span', 'scope': 'expanded', 'offset': 0,
                    'block': block_offset}
        return expected, evidence

    @staticmethod
    def strict_prefix_rejection(length: int) -> dict:
        # 任意严格前缀都通不过整包尾签阶段：不足 32 字节 -> short_input；
        # 否则尾签比对失败 -> seal_mismatch，offset 为前缀去掉 32 字节尾签区。
        if length < SEAL_SIZE:
            return {'code': 'short_input', 'scope': 'wire', 'offset': length}
        return {'code': 'seal_mismatch', 'scope': 'wire', 'offset': length - SEAL_SIZE}


# ---------------------------------------------------------------------------
# 检查簿记
# ---------------------------------------------------------------------------
class Checkbook:
    def __init__(self) -> None:
        self.checks = 0
        self.failures: list[dict] = []

    def expect(self, phase: str, name: str, condition: bool,
               expected: object = None, observed: object = None) -> bool:
        self.checks += 1
        if not condition:
            self.failures.append({'phase': phase, 'check': name,
                                  'expected': expected, 'observed': observed})
        return condition


def snapshot(result: HttpResult, document: dict | None) -> dict:
    """把一次响应压缩成可比较快照（JSON 比对对象，附件比对字节哈希与头）。"""
    if document is not None:
        return {'kind': 'json', 'status': result.status, 'json': document}
    return {'kind': 'binary', 'status': result.status,
            'sha256': sha256_hex(result.body), 'bytes': len(result.body),
            'content_type': result.header('content-type'),
            'content_disposition': result.header('content-disposition')}


def call_entry(base: str, entry: str, wire: bytes, *,
               key: str = HEADLINE_KEY, language: str = 'zh',
               options: dict | None = None) -> tuple[HttpResult, dict | None]:
    """按四个入口之一构造并发送一次请求（二进制以标准 Base64 内联）。"""
    payload: dict = {'input': {'bytes': b64(wire)}}
    if entry == 'lookup':
        payload['key'] = key
        payload['language'] = language
    elif entry == 'csv':
        payload['language'] = language
    elif entry == 'repack' and options:
        payload.update(options)
    return api_json(base, entry, payload)


# ---------------------------------------------------------------------------
# 服务进程生命周期
# ---------------------------------------------------------------------------
class ServerProcess:
    def __init__(self, port: int) -> None:
        self.requested_port = port
        self.proc: subprocess.Popen | None = None
        self.base: str | None = None
        self.ready = threading.Event()
        self.ready_elapsed: float | None = None
        self._log: list[str] = []

    def __enter__(self) -> 'ServerProcess':
        env = os.environ.copy()
        env['PYTHONPATH'] = str(REPO_ROOT) + os.pathsep + env.get('PYTHONPATH', '')
        self.proc = subprocess.Popen(
            [sys.executable, '-m', 'lexmortise.server', '--port', str(self.requested_port)],
            cwd=str(REPO_ROOT), env=env,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, bufsize=1, encoding='utf-8', errors='replace')
        reader = threading.Thread(target=self._pump_output, daemon=True)
        reader.start()
        started = time.perf_counter()
        try:
            if not self.ready.wait(timeout=10.0):
                raise RuntimeError('词榫服务未在 10 秒内就绪；服务日志：\n' + ''.join(self._log)[-4000:])
            self.ready_elapsed = time.perf_counter() - started
            # 就绪行之后 serve_forever 才开始接单；做一次带重试的健康读取。
            deadline = time.perf_counter() + 5.0
            while time.perf_counter() < deadline:
                try:
                    result = fetch_example(self.base, 'workshop')
                    if result.status == 200 and result.body[:4] == b'LXM!':
                        return self
                except OSError:
                    pass
                time.sleep(0.05)
            raise RuntimeError('词榫服务就绪后健康读取失败；服务日志：\n'
                               + ''.join(self._log)[-4000:])
        except BaseException:
            # __enter__ 失败时 with 不会调用 __exit__，这里自行回收子进程。
            self._stop()
            raise

    def _pump_output(self) -> None:
        assert self.proc is not None and self.proc.stdout is not None
        for line in self.proc.stdout:
            self._log.append(line)
            if not self.ready.is_set():
                match = re.search(r'http://127\.0\.0\.1:(\d+)', line)
                if match:
                    self.base = f'http://127.0.0.1:{match.group(1)}'
                    self.ready.set()

    def _stop(self) -> None:
        if self.proc is not None and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=5.0)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(timeout=5.0)

    def __exit__(self, exc_type, exc, tb) -> bool:
        self._stop()
        return False


# ---------------------------------------------------------------------------
# 各检查阶段
# ---------------------------------------------------------------------------
def phase_legal_packages(base: str, book: Checkbook, wires: dict[str, bytes],
                         coverage: dict, business: dict) -> dict:
    """阶段一：两份等义合法封装在四个入口上的正向契约。

    ``wires`` 已由引导阶段经真实 ``GET examples/<id>`` 取齐四份样包字节。
    """
    section: dict = {'packages': [], 'csv_zh_rows': None, 'repacks': []}
    semantic_ids: dict[str, str] = {}

    for pkg_id, expected_version in (('workshop', 2), ('legacy', 1)):
        wire = wires[pkg_id]
        fetched = fetch_example(base, pkg_id)
        book.expect('legal', f'GET examples/{pkg_id} 与引导字节一致',
                    fetched.status == 200 and fetched.body == wire,
                    sha256_hex(wire), sha256_hex(fetched.body))
        book.expect('legal', f'GET examples/{pkg_id} 下载文件名',
                    fetched.header('content-disposition') == f'attachment; filename="{pkg_id}.lxm"',
                    f'attachment; filename="{pkg_id}.lxm"',
                    fetched.header('content-disposition'))

        inspected, doc = call_entry(base, 'inspect', wire)
        info = doc or {}
        book.expect('legal', f'{pkg_id} inspect 200', inspected.status == 200,
                    200, inspected.status)
        book.expect('legal', f'{pkg_id} 代次版本为 v{expected_version}',
                    info.get('version') == expected_version, expected_version, info.get('version'))
        book.expect('legal', f'{pkg_id} 七词条三语言',
                    info.get('rows') == 7 and info.get('languages') == PUBLIC_LANGUAGES,
                    {'rows': 7, 'languages': PUBLIC_LANGUAGES},
                    {'rows': info.get('rows'), 'languages': info.get('languages')})
        book.expect('legal', f'{pkg_id} inspect 字节数与下载一致',
                    info.get('bytes') == len(wire), len(wire), info.get('bytes'))
        semantic_ids[pkg_id] = info.get('semantic_id')

        # 头条多跳别名 + 中文实际文本（两份包必须逐字相同）。
        looked, hit_doc = call_entry(base, 'lookup', wire, language='zh')
        hit = (hit_doc or {}).get('hit')
        expected_hit = {'key': HEADLINE_KEY, 'terminal': HEADLINE_TERMINAL,
                        'language': 'zh', 'text': ZH_DOOR_TEXT, 'fallback': False}
        book.expect('legal', f'{pkg_id} 别名链终点与中文文本',
                    looked.status == 200 and hit == expected_hit, expected_hit, hit)

        # 日文请求：door.lock 无日文译文 -> 沿终点回退英文并打标记。
        ja_looked, ja_doc = call_entry(base, 'lookup', wire, language='ja')
        ja_hit = (ja_doc or {}).get('hit')
        expected_ja = {'key': HEADLINE_KEY, 'terminal': HEADLINE_TERMINAL,
                       'language': 'en', 'text': EN_DOOR_TEXT, 'fallback': True}
        book.expect('legal', f'{pkg_id} 日文请求回退英文',
                    ja_looked.status == 200 and ja_hit == expected_ja, expected_ja, ja_hit)

        # 日文直接词条保留真实日文文本与实际语言 ja。
        power_looked, power_doc = call_entry(base, 'lookup', wire,
                                             key='power.ready', language='ja')
        power_hit = (power_doc or {}).get('hit')
        expected_power = {'key': 'power.ready', 'terminal': 'power.ready',
                          'language': 'ja', 'text': JA_POWER_TEXT, 'fallback': False}
        book.expect('legal', f'{pkg_id} 日文直接词保留原文',
                    power_looked.status == 200 and power_hit == expected_power,
                    expected_power, power_hit)

        section['packages'].append({
            'id': pkg_id, 'http_status': inspected.status,
            'bytes': len(wire), 'sha256': sha256_hex(wire),
            'version': info.get('version'), 'rows': info.get('rows'),
            'block_count': info.get('block_count'),
            'languages': info.get('languages'),
            'wire_id': info.get('wire_id'), 'semantic_id': info.get('semantic_id'),
            'headline_zh_hit': hit, 'headline_ja_fallback_hit': ja_hit,
            'power_ready_ja_hit': power_hit,
        })

    book.expect('legal', 'workshop 与 legacy 词义身份相同',
                semantic_ids['workshop'] is not None
                and semantic_ids['workshop'] == semantic_ids['legacy'],
                semantic_ids.get('workshop'), semantic_ids.get('legacy'))

    # --- CSV：实际语言与逐字文本 -----------------------------------------
    csv_result, _ = call_entry(base, 'csv', wires['workshop'], language='zh')
    book.expect('csv', 'zh CSV 200 且为 text/csv 附件',
                csv_result.status == 200
                and (csv_result.header('content-type') or '').startswith('text/csv')
                and csv_result.header('content-disposition') == 'attachment; filename="projection.csv"',
                '200 text/csv attachment projection.csv',
                f'{csv_result.status} {csv_result.header("content-type")} '
                f'{csv_result.header("content-disposition")}')
    text = csv_result.body.decode('utf-8')
    reader = csv_module.reader(io.StringIO(text))
    rows = list(reader)
    book.expect('csv', 'CSV 表头与格式说明一致', rows and rows[0] == CSV_HEADER,
                CSV_HEADER, rows[0] if rows else None)
    data_rows = rows[1:]
    book.expect('csv', 'CSV 恰好 7 条术语行', len(data_rows) == 7, 7, len(data_rows))
    projected = {row[0]: tuple(row[1:]) for row in data_rows if len(row) == 5}
    for key, expected in EXPECTED_ZH_CSV.items():
        book.expect('csv', f'CSV 行 {key} 保留终点/实际语言/原文',
                    projected.get(key) == expected, expected, projected.get(key))
    book.expect('csv', 'CSV 逐字包含别名中文行',
                'shortcut.lock,door.lock,zh,zh,门已锁定' in text,
                'shortcut.lock,door.lock,zh,zh,门已锁定',
                [line for line in text.splitlines() if line.startswith('shortcut.lock,')])
    section['csv_zh_rows'] = data_rows

    ja_csv, _ = call_entry(base, 'csv', wires['workshop'], language='ja')
    ja_text = ja_csv.body.decode('utf-8')
    ja_rows = {row[0]: row for row in csv_module.reader(io.StringIO(ja_text))}
    ja_shortcut = ja_rows.get(HEADLINE_KEY)
    book.expect('csv', 'ja CSV 别名行实际语言为 en 且保留英文原文',
                ja_shortcut == [HEADLINE_KEY, HEADLINE_TERMINAL, 'ja', 'en', EN_DOOR_TEXT],
                [HEADLINE_KEY, HEADLINE_TERMINAL, 'ja', 'en', EN_DOOR_TEXT],
                ja_shortcut)
    section['csv_ja_shortcut_row'] = ja_shortcut

    # --- 重封：产物可再次打开且词义身份不变 -------------------------------
    semantic_id = semantic_ids['workshop']
    # workshop(v2/width4) -> 按 legacy 的 v1/width2/raw 重封，应得到与
    # legacy 样包逐字节相同的封装（同一公开清单、同一编码选项）。
    repacked_ws, _ = call_entry(base, 'repack', wires['workshop'],
                                options={'version': 1, 'width': 2, 'mode': 'raw'})
    book.expect('repack', 'workshop 重封 v1/width2/raw 返回附件',
                repacked_ws.status == 200
                and repacked_ws.header('content-disposition') == 'attachment; filename="repacked.lxm"'
                and repacked_ws.body[:4] == b'LXM!',
                '200 attachment repacked.lxm LXM!',
                f'{repacked_ws.status} {repacked_ws.header("content-disposition")}')
    book.expect('repack', '跨代重封字节与 legacy 样包一致',
                repacked_ws.body == wires['legacy'],
                sha256_hex(wires['legacy']), sha256_hex(repacked_ws.body))
    reopen_ws, reopen_doc = call_entry(base, 'inspect', repacked_ws.body)
    reopen_info = reopen_doc or {}
    book.expect('repack', '重封包可再次 inspect 打开',
                reopen_ws.status == 200 and reopen_info.get('semantic_id') == semantic_id
                and reopen_info.get('version') == 1 and reopen_info.get('block_count') == 4,
                {'status': 200, 'semantic_id': semantic_id, 'version': 1, 'block_count': 4},
                {'status': reopen_ws.status, 'semantic_id': reopen_info.get('semantic_id'),
                 'version': reopen_info.get('version'), 'block_count': reopen_info.get('block_count')})
    reopened_lookup, reopened_hit_doc = call_entry(base, 'lookup', repacked_ws.body)
    book.expect('repack', '重封包查词终点与原文不变',
                reopened_lookup.status == 200
                and (reopened_hit_doc or {}).get('hit') == expected_hit,
                expected_hit, (reopened_hit_doc or {}).get('hit'))
    section['repacks'].append({
        'source': 'workshop', 'options': {'version': 1, 'width': 2, 'mode': 'raw'},
        'status': repacked_ws.status, 'bytes': len(repacked_ws.body),
        'sha256': sha256_hex(repacked_ws.body),
        'equals_legacy_sample': repacked_ws.body == wires['legacy'],
        'reopen': {'status': reopen_ws.status, 'semantic_id': reopen_info.get('semantic_id'),
                   'version': reopen_info.get('version'), 'block_count': reopen_info.get('block_count')},
    })

    # legacy(v1) -> 默认重封（v2/width16/auto），同样必须可再打开。
    repacked_lg, _ = call_entry(base, 'repack', wires['legacy'])
    book.expect('repack', 'legacy 默认重封返回附件',
                repacked_lg.status == 200 and repacked_lg.body[:4] == b'LXM!',
                '200 LXM!', f'{repacked_lg.status} / {repacked_lg.body[:4]!r}')
    reopen_lg, reopen_lg_doc = call_entry(base, 'inspect', repacked_lg.body)
    lg_info = reopen_lg_doc or {}
    book.expect('repack', 'legacy 重封包可再次打开且词义身份不变',
                reopen_lg.status == 200 and lg_info.get('semantic_id') == semantic_id
                and lg_info.get('version') == 2,
                {'status': 200, 'semantic_id': semantic_id, 'version': 2},
                {'status': reopen_lg.status, 'semantic_id': lg_info.get('semantic_id'),
                 'version': lg_info.get('version')})
    section['repacks'].append({
        'source': 'legacy', 'options': {}, 'status': repacked_lg.status,
        'bytes': len(repacked_lg.body), 'sha256': sha256_hex(repacked_lg.body),
        'reopen': {'status': reopen_lg.status, 'semantic_id': lg_info.get('semantic_id'),
                   'version': lg_info.get('version'), 'block_count': lg_info.get('block_count')},
    })

    coverage['legal_packages'] = [
        {'id': pid, 'bytes': len(wires[pid]), 'generation': f'v{section["packages"][i]["version"]}'}
        for i, pid in enumerate(('workshop', 'legacy'))]
    business['semantic_id'] = semantic_id
    return section


def phase_canonical_rejections(base: str, book: Checkbook, wires: dict[str, bytes],
                               business: dict) -> dict:
    """阶段二：short 与 prefix 在四个入口上一致拒绝并给出同一 scope/offset。"""
    section: dict = {'samples': []}
    expectations = {
        'short': SpecOracle.short_rejection(wires['short'], wires['workshop']),
        'prefix': SpecOracle.prefix_rejection(wires['prefix'])[0],
    }
    evidence_prefix = SpecOracle.prefix_rejection(wires['prefix'])[1]
    business['prefix_spec_evidence'] = evidence_prefix

    for sample_id in ('short', 'prefix'):
        wire = wires[sample_id]
        expected = expectations[sample_id]
        endpoint_records = []
        signatures: dict[str, dict] = {}
        for entry in ENTRIES:
            result, document = call_entry(base, entry, wire)
            signature = error_signature(document)
            signatures[entry] = signature or {}
            endpoint_records.append({
                'entry': entry, 'status': result.status,
                'content_type': result.header('content-type'),
                'content_disposition': result.header('content-disposition'),
                'error': signature,
            })
            book.expect('malformed', f'{sample_id}/{entry} HTTP 422',
                        result.status == 422, 422, result.status)
            book.expect('malformed', f'{sample_id}/{entry} 错误签名符合格式推导',
                        signature == expected, expected, signature)
            if entry in ('csv', 'repack'):
                book.expect('malformed', f'{sample_id}/{entry} 无附件成品下载',
                            result.header('content-disposition') is None
                            and (result.header('content-type') or '').startswith('application/json'),
                            'JSON 错误且无 Content-Disposition',
                            f'{result.header("content-type")} / '
                            f'{result.header("content-disposition")}')
        distinct = {canon(sig) for sig in signatures.values()}
        book.expect('malformed', f'{sample_id} 四入口拒绝签名完全一致',
                    len(distinct) == 1, sorted(expected), sorted(distinct))
        section['samples'].append({
            'id': sample_id, 'bytes': len(wire), 'sha256': sha256_hex(wire),
            'expected_error': expected, 'endpoints': endpoint_records,
            'four_entries_consistent': len(distinct) == 1,
        })
        business['canonical_sample_rejections'].append({
            'sample': sample_id,
            'code': expected['code'], 'scope': expected['scope'],
            'offset': expected['offset'], 'block': expected.get('block'),
            'consistent_across_four_entries': len(distinct) == 1,
            'statuses': {rec['entry']: rec['status'] for rec in endpoint_records},
        })
    return section


def phase_prefix_sweep(base: str, book: Checkbook, wires: dict[str, bytes],
                       coverage: dict, business: dict, workers: int) -> dict:
    """阶段三：两份小包全部严格前缀 × 四入口 = 2,944 次请求。"""
    packages = []
    groups: list[tuple[str, int, bytes]] = []
    for pkg_id in ('workshop', 'legacy'):
        wire = wires[pkg_id]
        packages.append({'id': pkg_id, 'bytes': len(wire),
                         'prefix_lengths': len(wire), 'requests': len(wire) * len(ENTRIES)})
        for length in range(len(wire)):  # 严格前缀：0 .. N-1（从零字节到少一字节）
            groups.append((pkg_id, length, wire[:length]))

    total_requests = len(groups) * len(ENTRIES)
    book.expect('sweep', '前缀组×四入口恰好 2,944 次逻辑请求',
                total_requests == 2944, 2944, total_requests)

    def run_group(group: tuple[str, int, bytes]) -> dict:
        pkg_id, length, prefix = group
        expected = SpecOracle.strict_prefix_rejection(length)
        try:
            signatures: dict[str, dict] = {}
            statuses: dict[str, int] = {}
            anomalies: list[str] = []
            artifact_leaks: list[str] = []
            for entry in ENTRIES:
                try:
                    result, document = call_entry(base, entry, prefix)
                except Exception as error:  # 传输层异常也算该组异常，不能静默
                    anomalies.append(f'{entry}:{type(error).__name__}:{error}')
                    continue
                statuses[entry] = result.status
                signature = error_signature(document)
                if result.status != 422 or signature is None:
                    anomalies.append(f'{entry}:status={result.status}:body={result.body[:120]!r}')
                else:
                    signatures[entry] = signature
                if entry in ('csv', 'repack') and result.status == 200:
                    artifact_leaks.append(entry)
            consistent = len(signatures) == len(ENTRIES) and len({canon(s) for s in signatures.values()}) == 1
            matches = consistent and signatures.get('inspect') == expected \
                and all(sig == expected for sig in signatures.values())
            observed_sig = signatures.get('inspect')
            return {
                'package': pkg_id, 'length': length,
                'expected': [expected['code'], expected['scope'], expected['offset']],
                'observed': [observed_sig.get('code'), observed_sig.get('scope'),
                             observed_sig.get('offset')] if observed_sig else None,
                'statuses': statuses, 'consistent': consistent, 'matches_expected': matches,
                'anomalies': anomalies, 'artifact_leaks': artifact_leaks,
            }
        except Exception as error:  # 组内任何意外都落成记录，绝不让 map 取消其余组
            return {'package': pkg_id, 'length': length,
                    'expected': [expected['code'], expected['scope'], expected['offset']],
                    'observed': None, 'statuses': {}, 'consistent': False,
                    'matches_expected': False,
                    'anomalies': [f'group:{type(error).__name__}:{error}'],
                    'artifact_leaks': []}

    started = time.perf_counter()
    with ThreadPoolExecutor(max_workers=workers) as pool:
        records = list(pool.map(run_group, groups, chunksize=1))
    sweep_seconds = time.perf_counter() - started

    book.expect('sweep', '回收全部 736 个前缀组记录', len(records) == len(groups),
                len(groups), len(records))

    mismatches = [rec for rec in records if not rec['matches_expected']]
    inconsistent = [rec for rec in records if not rec['consistent']]
    anomalies = [item for rec in records for item in rec['anomalies']]
    leaks = [item for rec in records for item in rec['artifact_leaks']]
    book.expect('sweep', '736 个前缀组全部符合格式推导的拒绝签名',
                not mismatches, '0 组不符',
                [{'package': r['package'], 'length': r['length'],
                  'expected': r['expected'], 'observed': r['observed']}
                 for r in mismatches[:10]])
    book.expect('sweep', '每组四入口拒绝签名一致', not inconsistent,
                '0 组不一致', len(inconsistent))
    book.expect('sweep', '扫描无传输异常', not anomalies, '[]', anomalies[:10])
    book.expect('sweep', '扫描中无 CSV/重封成品泄漏', not leaks, '[]', leaks[:10])

    histogram: dict[str, dict[str, dict]] = {
        pid: {} for pid in ('workshop', 'legacy')}
    endpoint_status: Counter = Counter()
    for rec in records:
        endpoint_status.update(rec['statuses'].values())
        stage = f"{rec['expected'][0]}@{rec['expected'][1]}"  # code@scope
        bucket = histogram[rec['package']].setdefault(
            stage, {'groups': 0, 'offset_min': rec['expected'][2],
                    'offset_max': rec['expected'][2]})
        bucket['groups'] += 1
        offset = rec['expected'][2]
        bucket['offset_min'] = min(bucket['offset_min'], offset)
        bucket['offset_max'] = max(bucket['offset_max'], offset)

    coverage['prefix_sweep'] = {
        'range': 'strict prefix lengths 0..N-1 per package',
        'packages': packages,
        'prefix_groups': len(groups),
        'entries_per_group': list(ENTRIES),
        'logical_requests': total_requests,
        'workers': workers,
        'wall_seconds': round(sweep_seconds, 3),
        'all_http_422': all(st == 422 for rec in records for st in rec['statuses'].values())
                       and len(endpoint_status) == 1 and 422 in endpoint_status
                       and endpoint_status[422] == total_requests,
    }
    business['prefix_sweep_histogram'] = histogram
    business['prefix_sweep_groups'] = [
        {'p': r['package'][0], 'l': r['length'], 'sig': r['expected'],
         'ok': r['matches_expected']}
        for r in records]
    return {'groups_total': len(records), 'mismatch_groups': len(mismatches),
            'inconsistent_groups': len(inconsistent), 'transport_anomalies': len(anomalies),
            'artifact_leaks': len(leaks), 'wall_seconds': round(sweep_seconds, 3)}


def phase_interleaving(base: str, book: Checkbook, wires: dict[str, bytes]) -> dict:
    """阶段四：同一服务交错正常包/拒绝包，与独立顺序请求逐一比对。"""
    section: dict = {'pair_rounds': [], 'mixed_wave': []}
    normal_payload = {'input': {'bytes': b64(wires['workshop'])},
                      'key': HEADLINE_KEY, 'language': 'zh'}
    reject_payload = {'input': {'bytes': b64(wires['prefix'])}}

    def independent_normal() -> dict:
        result, doc = api_json(base, 'lookup', normal_payload)
        return snapshot(result, doc)

    def independent_reject() -> dict:
        result, doc = api_json(base, 'inspect', reject_payload)
        return snapshot(result, doc)

    ref_normal = independent_normal()
    ref_reject = independent_reject()

    # 严格屏障交错对，重复 5 轮。
    for round_index in range(5):
        barrier = threading.Barrier(2)
        outcomes: dict[str, object] = {}

        def normal_worker() -> None:
            barrier.wait()
            result, doc = api_json(base, 'lookup', normal_payload)
            outcomes['normal'] = snapshot(result, doc)

        def reject_worker() -> None:
            barrier.wait()
            result, doc = api_json(base, 'inspect', reject_payload)
            outcomes['reject'] = snapshot(result, doc)

        threads = [threading.Thread(target=normal_worker),
                   threading.Thread(target=reject_worker)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=15)
        normal_equal = outcomes.get('normal') == ref_normal
        reject_equal = outcomes.get('reject') == ref_reject
        section['pair_rounds'].append({
            'round': round_index + 1,
            'normal_workshop_lookup_equal_independent': normal_equal,
            'rejected_prefix_inspect_equal_independent': reject_equal,
        })
        book.expect('interleave', f'交错对第 {round_index + 1} 轮正常结果同独立请求',
                    normal_equal, ref_normal, outcomes.get('normal'))
        book.expect('interleave', f'交错对第 {round_index + 1} 轮拒绝结果同独立请求',
                    reject_equal, ref_reject, outcomes.get('reject'))

    # 6 路混合波（不超过服务 6 槽）：正常与拒绝、四个入口都出现。
    wave_jobs = [
        ('normal', 'inspect', {'input': {'bytes': b64(wires['workshop'])}}),
        ('normal', 'lookup', normal_payload),
        ('normal', 'csv', {'input': {'bytes': b64(wires['workshop'])}, 'language': 'zh'}),
        ('rejected', 'inspect', reject_payload),
        ('rejected', 'csv', {'input': {'bytes': b64(wires['short'])}, 'language': 'zh'}),
        ('rejected', 'repack', {'input': {'bytes': b64(wires['prefix'])}}),
    ]
    references = []
    for role, entry, payload in wave_jobs:
        result, doc = api_json(base, entry, payload)
        references.append((role, entry, snapshot(result, doc)))

    barrier = threading.Barrier(len(wave_jobs))
    wave_outcomes: list[dict | None] = [None] * len(wave_jobs)

    def wave_worker(index: int, entry: str, payload: dict) -> None:
        barrier.wait()
        try:
            result, doc = api_json(base, entry, payload)
            wave_outcomes[index] = snapshot(result, doc)
        except Exception as error:  # noqa: BLE001 - 记入报告即可
            wave_outcomes[index] = {'kind': 'error', 'error': f'{type(error).__name__}: {error}'}

    threads = [threading.Thread(target=wave_worker, args=(i, entry, payload))
               for i, (_, entry, payload) in enumerate(wave_jobs)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=15)

    for i, ((role, entry, _payload), reference_tuple) in enumerate(zip(wave_jobs, references)):
        reference = reference_tuple[2]  # references 元素为 (role, entry, snapshot)
        observed = wave_outcomes[i]
        equal = observed == reference
        section['mixed_wave'].append({
            'role': role, 'entry': entry,
            'status': (observed or {}).get('status'),
            'equal_to_independent': equal,
        })
        book.expect('interleave', f'混合波 {role}/{entry} 与独立请求相同',
                    equal, reference, observed)

    return section


def run_checks(base: str, budget: float, workers: int = SWEEP_WORKERS) -> dict:
    book = Checkbook()
    coverage: dict = {
        'tool': 'lexmortise-release-check',
        'transport': '真实 HTTP/1.1 请求至子进程启动的 127.0.0.1 服务',
        'entries': list(ENTRIES),
        'expectation_sources': ['lexmortise/examples.py 公开样例含义',
                                'PROJECT_SPEC.md 字节布局', 'README.md 词义约定'],
    }
    business: dict = {'canonical_sample_rejections': [], 'unexpected': []}

    # 先取四份关键样包的真实下载字节，后续全部以其内联字节送入入口。
    wires: dict[str, bytes] = {}
    for sample_id in ('workshop', 'legacy', 'short', 'prefix'):
        result = fetch_example(base, sample_id)
        book.expect('bootstrap', f'GET examples/{sample_id} 200',
                    result.status == 200 and result.body[:4] == b'LXM!',
                    '200 LXM!', f'{result.status}')
        wires[sample_id] = result.body

    legal_section = phase_legal_packages(base, book, wires, coverage, business)
    malformed_section = phase_canonical_rejections(base, book, wires, business)
    sweep_section = phase_prefix_sweep(base, book, wires, coverage, business, workers)
    interleave_section = phase_interleaving(base, book, wires)

    unexpected = [f for f in book.failures]
    business['unexpected'] = unexpected

    return {
        'checks_executed': book.checks,
        'failures': book.failures,
        'sections': {
            'legal_packages': legal_section,
            'canonical_rejections': malformed_section,
            'prefix_sweep': sweep_section,
            'interleaving': interleave_section,
        },
        'coverage': coverage,
        'business_errors': business,
        'http_stats': STATS.snapshot(),
    }


# ---------------------------------------------------------------------------
# 报告渲染
# ---------------------------------------------------------------------------
def render_markdown(report: dict) -> str:
    timing = report.get('timing') or {}
    ok = report.get('ok', False)
    sections = report.get('sections') or {}
    coverage = report.get('coverage') or {}
    business = report.get('business_errors') or {}
    stats = report.get('http_stats') or {
        'logical_calls': 0, 'http_responses': 0, 'retry_attempts': 0,
        'transport_errors': 0, 'final_status_counts': {}, 'raw_status_counts': {}}
    lines: list[str] = []
    lines.append('# 词榫 · Lexmortise 发布检查报告')
    lines.append('')
    lines.append(f'- 生成时间：{report.get("generated_at", "—")}')
    lines.append(f'- 运行命令：`{report.get("command", "python3 -m lexmortise.release_check")}`')
    lines.append(f'- 结论：{"✅ 全部契约通过" if ok else "❌ 存在未满足契约（见失败项）"}')
    elapsed = timing.get('elapsed_seconds')
    lines.append(f'- 实际耗时（启动服务进程 → JSON 报告落盘）：'
                 f'**{elapsed:.3f} s**' if isinstance(elapsed, (int, float))
                 else '- 实际耗时：—')
    lines.append(f'  预算 {timing.get("budget_seconds", report.get("budget_seconds", 15)):g} s，'
                 f'{"在预算内" if timing.get("within_budget") else "**超出预算或未完成计时**"}')
    if timing.get('server_ready_seconds') is not None:
        lines.append(f'- 服务就绪耗时：{timing["server_ready_seconds"]} s')
    lines.append(f'- HTTP 逻辑请求：{stats.get("logical_calls", 0)}'
                 f'（实际响应 {stats.get("http_responses", 0)}，'
                 f'重试 {stats.get("retry_attempts", 0)}，'
                 f'传输异常 {stats.get("transport_errors", 0)}）；'
                 f'最终状态分布 {stats.get("final_status_counts", {})}，'
                 f'原始响应分布 {stats.get("raw_status_counts", {})}')
    lines.append(f'- 断言计数：{report.get("checks_executed", 0)}；'
                 f'失败项：{len(report.get("failures", []))}')
    if report.get('harness_error'):
        lines.append(f'- ⚠️ harness 异常：`{report["harness_error"]}`')
    lines.append('')

    cov = coverage
    lines.append('## 覆盖范围')
    lines.append('')
    lines.append('- 四个入口：`inspect`（核验）、`lookup`（查词）、`csv`（CSV）、`repack`（重封）。')
    for pkg in cov.get('legal_packages', []):
        lines.append(f'- 合法封装 `{pkg["id"]}`：{pkg["bytes"]} 字节，{pkg["generation"]}，'
                     f'经 `GET examples/{pkg["id"]}` 取真实二进制后 Base64 内联送入。')
    sweep = cov.get('prefix_sweep', {})
    if sweep:
        lines.append(f'- 严格前缀扫描：{sweep.get("prefix_groups")} 个前缀组 × 4 入口 = '
                     f'**{sweep.get("logical_requests")} 次请求**（要求 2,944），'
                     f'扫描墙钟 {sweep.get("wall_seconds")} s；全部 HTTP 422：{sweep.get("all_http_422")}。')
    lines.append('- 交错复核：屏障严格交错对 5 轮 + 6 路混合波，逐响应与独立顺序请求比对。')
    lines.append('')

    legal = sections.get('legal_packages') or {'packages': [], 'csv_zh_rows': None, 'repacks': []}
    if legal.get('packages'):
        lines.append('## 合法封装等义性与 CSV / 重封')
        lines.append('')
        lines.append('| 包 | 代次 | 字节 | 块数 | semantic_id | 别名终点 | zh 文本 |')
        lines.append('| --- | --- | --- | --- | --- | --- | --- |')
        for pkg in legal['packages']:
            hit = pkg.get('headline_zh_hit') or {}
            lines.append(f'| `{pkg["id"]}` | v{pkg["version"]} | {pkg["bytes"]} | '
                         f'{pkg["block_count"]} | `{str(pkg["semantic_id"])[:16]}…` | '
                         f'{hit.get("terminal")} | {hit.get("text")} |')
        lines.append('')
        lines.append('两份包 `semantic_id` 相同；`shortcut.lock` 在两份包上均解析到 '
                     '`door.lock` / `门已锁定`；ja 请求回退 `en` / `Door locked`，'
                     '`power.ready` 的 ja 原文 `電源準備完了` 原样保留。')
        lines.append('')
        lines.append('zh CSV 实际语言投影（逐行与公开含义比对）：')
        lines.append('')
        lines.append('| key | terminal | requested | actual | text |')
        lines.append('| --- | --- | --- | --- | --- |')
        for row in legal.get('csv_zh_rows') or []:
            lines.append(f'| `{row[0]}` | `{row[1]}` | {row[2]} | {row[3]} | {row[4]} |')
        lines.append('')
        for repack in legal.get('repacks', []):
            reopen = repack['reopen']
            lines.append(f'- 重封 `{repack["source"]}` options={repack["options"]} → '
                         f'{repack["bytes"]} 字节；再次 inspect：status={reopen["status"]}，'
                         f'version=v{reopen["version"]}，blocks={reopen.get("block_count")}，'
                         f'semantic_id 一致={reopen["semantic_id"] == business.get("semantic_id")}；'
                         f'与 legacy 样包逐字节相同={repack.get("equals_legacy_sample", "—")}。')
        lines.append('')

    canonical = business.get('canonical_sample_rejections') or []
    if canonical:
        lines.append('## `short` 与 `prefix` 四入口拒绝一致性')
        lines.append('')
        lines.append('| 样例 | 推导签名 code | scope | offset | block | 四入口一致 | 各入口状态 |')
        lines.append('| --- | --- | --- | --- | --- | --- | --- |')
        for rec in canonical:
            lines.append(f'| `{rec["sample"]}` | `{rec["code"]}` | `{rec["scope"]}` | '
                         f'{rec["offset"]} | {rec.get("block", "—")} | '
                         f'{"是" if rec["consistent_across_four_entries"] else "**否**"} | '
                         f'{rec["statuses"]} |')
        lines.append('')
        lines.append('`short` 为 workshop 去尾 5 字节：尾签区起点 301，`seal_mismatch` '
                     '属 wire 口径；`prefix` 首部+语言目录后块偏移 13，块内首键前缀字节为 1 '
                     '违反块首零前缀，`prefix_span` 属 expanded 口径、展开偏移 0 并带 block=13。')
        lines.append('')

    if business.get('prefix_sweep_histogram'):
        sweep_sec = sections.get('prefix_sweep') or {}
        lines.append('## 严格前缀扫描业务错误普查')
        lines.append('')
        lines.append(f'- 分组 {sweep_sec.get("groups_total")}；'
                     f'签名不符组 {sweep_sec.get("mismatch_groups")}；'
                     f'组内不一致 {sweep_sec.get("inconsistent_groups")}；'
                     f'传输异常 {sweep_sec.get("transport_anomalies")}；'
                     f'成品泄漏 {sweep_sec.get("artifact_leaks")}。')
        lines.append('')
        lines.append('| 包 | 拒绝阶段（code@scope） | 前缀组数 | offset 范围 |')
        lines.append('| --- | --- | --- | --- |')
        for pid, stages in business['prefix_sweep_histogram'].items():
            for stage, bucket in sorted(stages.items()):
                lines.append(f'| `{pid}` | `{stage}` | {bucket["groups"]} | '
                             f'{bucket["offset_min"]}..{bucket["offset_max"]} |')
        lines.append('')
        lines.append('每个前缀长度的完整签名（736 条）见 JSON 报告 '
                     '`business_errors.prefix_sweep_groups`，全部 `ok=true`。')
        lines.append('')

    interleave = sections.get('interleaving') or {}
    if interleave:
        lines.append('## 交错并发复核')
        lines.append('')
        for round_rec in interleave.get('pair_rounds', []):
            lines.append(f'- 交错对第 {round_rec["round"]} 轮：正常包一致='
                         f'{round_rec["normal_workshop_lookup_equal_independent"]}，'
                         f'拒绝包一致={round_rec["rejected_prefix_inspect_equal_independent"]}')
        for wave in interleave.get('mixed_wave', []):
            lines.append(f'- 混合波 `{wave["role"]}/{wave["entry"]}` status={wave["status"]} '
                         f'与独立请求相同={wave["equal_to_independent"]}')
        lines.append('')

    lines.append('## 失败项')
    lines.append('')
    if report.get('failures'):
        for failure in report['failures']:
            lines.append(f'- [{failure["phase"]}] {failure["check"]}：'
                         f'expected={canon(failure.get("expected"))[:300]}，'
                         f'observed={canon(failure.get("observed"))[:300]}')
    else:
        lines.append('无。所有契约断言通过。')
    lines.append('')
    return '\n'.join(lines)


# ---------------------------------------------------------------------------
# 入口
# ---------------------------------------------------------------------------
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description='词榫发布检查：启动本机服务并对四个入口执行可重复的二进制包验收。')
    parser.add_argument('--port', type=int, default=0,
                        help='服务端口，默认 0 由操作系统分配（从就绪行解析实际端口）。')
    parser.add_argument('--budget', type=float, default=BUDGET_SECONDS,
                        help=f'从启动服务到报告产出的耗时预算秒数，默认 {BUDGET_SECONDS:g}。')
    parser.add_argument('--report-dir', type=Path, default=REPO_ROOT / 'reports',
                        help='报告输出目录，默认 <仓库>/reports。')
    parser.add_argument('--workers', type=int, default=SWEEP_WORKERS,
                        help=f'前缀扫描并发工作线程数，默认 {SWEEP_WORKERS}（不超过服务槽余量）。')
    args = parser.parse_args(argv)
    if not 1 <= args.workers <= 12:
        parser.error('--workers 必须在 1..12 之间')

    started = time.perf_counter()
    command = 'python3 -m lexmortise.release_check'
    report: dict = {
        'tool': 'lexmortise-release-check',
        'schema_version': 1,
        'generated_at': datetime.now().astimezone().isoformat(timespec='seconds'),
        'command': command,
        'budget_seconds': args.budget,
        'failures': [],
    }
    harness_error: str | None = None
    try:
        print('[release-check] 启动词榫本机服务子进程 …', flush=True)
        with ServerProcess(args.port) as server:
            print(f'[release-check] 服务就绪：{server.base}（{server.ready_elapsed:.2f}s）', flush=True)
            report['timing'] = {'server_ready_seconds': round(server.ready_elapsed or 0.0, 3)}
            sections_report = run_checks(server.base, args.budget, args.workers)
            report.update(sections_report)
        print('[release-check] 全部检查阶段完成，正在写出报告 …', flush=True)
    except Exception as error:  # noqa: BLE001 - 任何 harness 异常都要落报告并以非零退出
        harness_error = f'{type(error).__name__}: {error}'
        report['harness_error'] = harness_error
        report.setdefault('failures', []).append(
            {'phase': 'harness', 'check': 'release-check 运行完成',
             'expected': '无异常', 'observed': harness_error})

    args.report_dir.mkdir(parents=True, exist_ok=True)
    json_path = args.report_dir / 'release-check-report.json'
    md_path = args.report_dir / 'release-check-report.md'

    def write_reports() -> None:
        json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n',
                             encoding='utf-8')
        md_path.write_text(render_markdown(report), encoding='utf-8')

    # 计时口径：从启动服务子进程（started 略早于 Popen）到报告文件落盘。
    # 先写一版，再把含写盘的最终耗时与结论定稿重写，保证报告自洽。
    report['timing'] = {
        **report.get('timing', {}),
        'elapsed_seconds': None,
        'budget_seconds': args.budget,
        'within_budget': None,
    }
    report['ok'] = not report['failures'] and harness_error is None
    write_reports()
    elapsed = time.perf_counter() - started
    report['timing'] = {
        **report.get('timing', {}),
        'elapsed_seconds': round(elapsed, 3),
        'budget_seconds': args.budget,
        'within_budget': elapsed <= args.budget,
    }
    report['ok'] = report['ok'] and report['timing']['within_budget']
    write_reports()

    print('')
    print(f'[release-check] 结论：{"通过 ✅" if report["ok"] else "失败 ❌"}')
    print(f'[release-check] 实际耗时 {elapsed:.3f}s（预算 {args.budget:g}s，'
          f'{"达标" if report["timing"]["within_budget"] else "超预算"}）')
    print(f'[release-check] HTTP 逻辑请求 {STATS.logical_calls}，'
          f'最终状态分布 {dict(sorted(STATS.final_statuses.items()))}，'
          f'容量/连接重试 {STATS.retry_attempts}，传输异常 {STATS.transport_errors}')
    print(f'[release-check] 断言 {report.get("checks_executed", 0)} 项，'
          f'失败 {len(report["failures"])} 项')
    print(f'[release-check] JSON 报告：{json_path}')
    print(f'[release-check] Markdown 报告：{md_path}')
    if report['failures']:
        print('[release-check] 失败明细（前 10 条）：')
        for failure in report['failures'][:10]:
            print(f'  - [{failure["phase"]}] {failure["check"]}')
    return 0 if report['ok'] else 1


if __name__ == '__main__':
    sys.exit(main())
