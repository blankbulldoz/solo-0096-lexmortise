"""Reproduce the local receiving workflows against an isolated HTTP instance."""
import argparse
import base64
from contextlib import contextmanager
from concurrent.futures import ThreadPoolExecutor
import json
import threading
from urllib.error import HTTPError
from urllib.request import urlopen

from .blocks import BLOCK
from .build import compile_manifest
from .decode import decode
from .examples import long_manifest, workshop
from .integrity import seal
from .server import API, WorkshopServer


WIDTH = 48
LONG_BLOCKS = 64


def example(name):
    return {'sample': name}


def inline(wire):
    return {'bytes': base64.b64encode(wire).decode('ascii')}


def block_blob(wire, block):
    end = block.offset + BLOCK.size + block.stored
    return wire[block.offset:end]


def build_dedupe_wires():
    """用内置 3072 条长词表制四件：合格、改尾块、换封装、尾部损坏。"""
    manifest = long_manifest()
    good = compile_manifest(manifest, version=2, width=WIDTH)

    tail_manifest = json.loads(json.dumps(manifest))
    last_direct = next(item for item in reversed(tail_manifest['entries']) if 'texts' in item)
    last_direct['texts']['en'] = last_direct['texts']['en'] + ' revised tail'
    tail = compile_manifest(tail_manifest, version=2, width=WIDTH)

    repacked = compile_manifest(manifest, version=1, width=WIDTH)

    body = bytearray(good[:-32])
    last_offset = decode(good).blocks[-1].offset
    body[last_offset + 11] ^= 0xFF  # 末块 CRC32 字段翻一个字节，再重算整包尾签
    damaged = seal(bytes(body))
    return {'good': good, 'tail': tail, 'repacked': repacked, 'damaged': damaged}


def build_replay_wires():
    """同批重放：相同块字节配不同语言目录；以及块序不相容的交换件。"""
    manifest = long_manifest()
    alternate = {'languages': ['en', 'de'], 'entries': []}
    for item in manifest['entries']:
        if 'target' in item:
            alternate['entries'].append(dict(item))
        else:
            texts = {('de' if lang == 'zh' else lang): value for lang, value in item['texts'].items()}
            alternate['entries'].append({'key': item['key'], 'texts': texts})
    base = compile_manifest(manifest, version=2, width=WIDTH, mode='raw')
    relabeled = compile_manifest(alternate, version=2, width=WIDTH, mode='raw')

    bundle = decode(base)
    first, second = bundle.blocks[0], bundle.blocks[1]
    cut = second.offset
    end = second.offset + BLOCK.size + second.stored
    swapped = seal(bytes(base[:first.offset]) + base[cut:end] + base[first.offset:cut] + base[end:-32])
    return base, relabeled, swapped


def standalone_verdict(desk, wire):
    status, payload = desk.api('inspect', input=inline(wire))
    if status == 200:
        return {'accepted': True, 'wire_id': payload['wire_id'], 'semantic_id': payload['semantic_id'],
                'block_count': payload['block_count'], 'languages': payload['languages']}
    return {'accepted': False, 'error': payload['error']}


def batch_verdict(row):
    if row['accepted']:
        return {'accepted': True, 'wire_id': row['bundle']['wire_id'],
                'semantic_id': row['bundle']['semantic_id'],
                'block_count': row['bundle']['block_count'], 'languages': row['bundle']['languages']}
    return {'accepted': False, 'error': row['error']}


@contextmanager
def local_workshop():
    with WorkshopServer(('127.0.0.1', 0)) as server:
        worker = threading.Thread(target=server.serve_forever, kwargs={'poll_interval': 0.02})
        worker.start()
        try:
            yield HTTPDesk(f'http://127.0.0.1:{server.server_port}')
        finally:
            server.shutdown()
            worker.join()


class HTTPDesk:
    def __init__(self, address):
        self.address = address

    def request(self, path, body=None):
        encoded = None if body is None else json.dumps(body, ensure_ascii=False).encode('utf-8')
        try:
            response = urlopen(self.address + path, encoded, timeout=5)
        except HTTPError as error:
            response = error
        with response:
            content = response.read()
            payload = json.loads(content) if response.headers.get_content_type() == 'application/json' else content
            return response.status, payload

    def api(self, route, **body):
        return self.request(API + route, body)


def run_receive_dedupe(desk):
    wires = build_dedupe_wires()
    names = ('good', 'tail', 'repacked', 'damaged')

    # 逐件打开：记录每件独立的字节身份、词义身份或首个拒绝坐标
    single = {name: standalone_verdict(desk, wire) for name, wire in wires.items()}
    good_blocks = decode(wires['good']).blocks
    tail_blocks = decode(wires['tail']).blocks
    repack_blocks = decode(wires['repacked']).blocks
    shared_tail = sum(block_blob(wires['good'], good_blocks[i]) == block_blob(wires['tail'], tail_blocks[i])
                      for i in range(LONG_BLOCKS))
    shared_repack = sum(block_blob(wires['good'], good_blocks[i]) == block_blob(wires['repacked'], repack_blocks[i])
                        for i in range(LONG_BLOCKS))
    assert shared_tail == LONG_BLOCKS - 1 and shared_repack == 0
    assert single['good']['semantic_id'] == single['repacked']['semantic_id']
    assert single['good']['semantic_id'] != single['tail']['semantic_id']
    assert single['damaged'] == {'accepted': False,
                                 'error': {'code': 'block_crc', 'offset': good_blocks[-1].offset, 'scope': 'wire'}}

    # 合批（原始顺序）
    status, payload = desk.api('receive', members=[inline(wires[name]) for name in names])
    assert status == 200
    batched = [batch_verdict(row) for row in payload['members']]
    assert batched == [single[name] for name in names]
    effort = payload['effort']
    member_effort = [row['effort'] for row in payload['members']]
    assert effort['block_occurrences'] == 4 * LONG_BLOCKS
    assert effort['separate_expansions'] == 4 * LONG_BLOCKS
    assert effort['separate_parses'] == 4 * LONG_BLOCKS - 1  # 损坏件在末块拒绝，无解析
    assert effort['expansions'] == 130
    assert effort['reused_expansions'] == 126
    assert effort['parses'] == 129 and effort['reused_parses'] == 126
    assert effort['expansion_failures'] == 1 and effort['distinct_valid_blocks'] == 129
    assert member_effort[0]['reused_expansions'] == 0
    tail_effort = member_effort[1]
    assert (tail_effort['block_occurrences'], tail_effort['expansions'],
            tail_effort['reused_expansions'], tail_effort['parses'],
            tail_effort['reused_parses']) == (64, 1, 63, 1, 63)
    assert (tail_effort['separate_expansions'], tail_effort['separate_parses']) == (64, 64)
    assert member_effort[3]['expansion_failures'] == 1 and member_effort[3]['parses'] == 0
    assert effort['shared_block_kinds'] == LONG_BLOCKS - 1

    # 互换批次顺序、损坏件首位：逐件身份/拒绝坐标不变，工作量总量与顺序无关
    order_trials = (
        ('damaged', 'good', 'tail', 'repacked'),
        ('repacked', 'damaged', 'tail', 'good'),
        ('tail', 'repacked', 'good', 'damaged'),
    )
    for order in order_trials:
        _, reordered = desk.api('receive', members=[inline(wires[name]) for name in order])
        assert [batch_verdict(row) for row in reordered['members']] == [single[name] for name in order]
        assert reordered['effort'] == effort

    # 重放 A：保存着相同块字节的两个包使用不同的合法语言目录
    base, relabeled, swapped = build_replay_wires()
    base_bundle, relabel_bundle = decode(base), decode(relabeled)
    assert sum(block_blob(base, base_bundle.blocks[i]) == block_blob(relabeled, relabel_bundle.blocks[i])
               for i in range(LONG_BLOCKS)) == LONG_BLOCKS
    single_base, single_alt = standalone_verdict(desk, base), standalone_verdict(desk, relabeled)
    _, replay_a = desk.api('receive', members=[inline(base), inline(relabeled)])
    assert [batch_verdict(row) for row in replay_a['members']] == [single_base, single_alt]
    a_effort = replay_a['effort']
    assert a_effort['expansions'] == LONG_BLOCKS and a_effort['reused_expansions'] == LONG_BLOCKS
    assert a_effort['parses'] == 2 * LONG_BLOCKS and a_effort['reused_parses'] == 0
    # 反序再放，相同块字节仍然只展开一次
    _, replay_a_rev = desk.api('receive', members=[inline(relabeled), inline(base)])
    assert replay_a_rev['effort']['expansions'] == LONG_BLOCKS
    assert replay_a_rev['effort']['reused_expansions'] == LONG_BLOCKS

    # 重放 B：一个包的相同块紧跟键序不相容的前一块
    single_swap = standalone_verdict(desk, swapped)
    assert single_swap['error']['code'] == 'block_key_order'
    _, replay_b = desk.api('receive', members=[inline(base), inline(swapped)])
    rows_b = replay_b['members']
    assert batch_verdict(rows_b[0]) == single_base
    assert batch_verdict(rows_b[1]) == single_swap
    b_effort = rows_b[1]['effort']
    assert b_effort['reused_expansions'] >= 2 and b_effort['expansions'] == 0
    _, replay_b_rev = desk.api('receive', members=[inline(swapped), inline(base)])
    assert batch_verdict(replay_b_rev['members'][0]) == single_swap

    return {
        'shared_blocks': {'good_vs_tail': shared_tail, 'good_vs_repacked': shared_repack},
        'verdicts': {name: single[name] for name in names},
        'separate_work': {'expansions': effort['separate_expansions'], 'parses': effort['separate_parses']},
        'batched_work': {key: effort[key] for key in
                         ('block_occurrences', 'distinct_valid_blocks', 'shared_block_kinds', 'expansions',
                          'reused_expansions', 'parses', 'reused_parses', 'expansion_failures')},
        'replay_languages': a_effort,
        'replay_order': {'rejected': single_swap['error'], 'member_effort': b_effort},
        'order_trials': len(order_trials),
    }


def run(desk, workflow):
    normal, invalid = example('workshop'), example('prefix')
    if workflow == 'compile':
        assert desk.request('/')[0] == 200 and desk.request('/app.js')[0] == 200
        status, wire = desk.api('compile', manifest=workshop())
        assert status == 200
        _, checked = desk.api('inspect', input=inline(wire))
        cyclic = {'languages': ['en'], 'entries': [{'key': 'x', 'target': 'y'}, {'key': 'y', 'target': 'x'}]}
        assert desk.api('compile', manifest=cyclic) == (422, {'error': {'code': 'alias_cycle'}})
        assert checked['rows'] == 7
        return checked
    if workflow == 'inspect':
        good = desk.api('inspect', input=normal)[1]
        inner = desk.api('inspect', input=invalid)
        outer = desk.api('inspect', input=example('short'))
        assert inner[0] == 422 and inner[1]['error']['code'] == 'prefix_span'
        assert outer[0] == 422 and outer[1]['error']['code'] == 'seal_mismatch'
        assert good['semantic_id'] == desk.api('inspect', input=example('legacy'))[1]['semantic_id']
        return {'accepted': good['rows'], 'inner': inner[1], 'outer': outer[1]}
    if workflow == 'lookup':
        translated = desk.api('lookup', input=normal, key='shortcut.lock', language='zh')[1]['hit']
        fallback = desk.api('lookup', input=normal, key='shortcut.lock', language='ja')[1]['hit']
        missing = desk.api('lookup', input=normal, key='unknown', language='ja')[1]
        assert translated['terminal'] == 'door.lock' and translated['text'] == '门已锁定'
        assert fallback['fallback'] and fallback['language'] == 'en' and missing['hit'] is None
        assert desk.api('lookup', input=invalid, key='door.lock', language='zh')[0] == 422
        return {'terminal': translated['terminal'], 'translated': translated['text'], 'fallback': fallback['text']}
    if workflow == 'browse':
        result = desk.api('browse', input=normal, prefix='power.', limit=1)[1]
        assert result['count'] == 2 and result['entries'][0]['key'] == 'power.ready'
        assert desk.api('browse', input=normal, prefix='!', limit=1)[0] == 422
        return result
    if workflow == 'coverage':
        result = desk.api('coverage', input=normal)[1]
        assert result['ja'] == dict(direct=1, direct_fallback=4, aliases=0, alias_fallback=2)
        assert desk.api('coverage', input=invalid)[0] == 422
        return result
    if workflow == 'compare':
        equal = desk.api('compare', left=normal, right=example('legacy'))[1]
        different = desk.api('compare', left=normal, right=example('revision'))[1]
        assert equal['identical'] and different['changes'] == [{'key': 'door.lock', 'kind': 'changed'}]
        assert desk.api('compare', left=normal, right=invalid)[0] == 422
        return {'equal': equal['totals'], 'changed': different['changes']}
    if workflow == 'csv':
        status, data = desk.api('csv', input=normal, language='zh')
        assert status == 200 and 'shortcut.lock,door.lock,zh,zh,门已锁定' in data.decode('utf-8')
        status, bad = desk.api('csv', input=invalid, language='zh')
        assert status == 422 and 'error' in bad
        return {'bytes': len(data), 'rejected': bad['error']['code']}
    if workflow == 'blocks':
        result = desk.api('blocks', input=example('long'))[1]
        assert len(result['blocks']) == 64 and result['blocks'][0]['stored'] < result['blocks'][0]['expanded']
        assert desk.api('blocks', input=invalid)[0] == 422
        return {'blocks': len(result['blocks']), 'first': result['blocks'][0], 'seal': result['seal_offset']}
    if workflow == 'repack':
        status, wire = desk.api('repack', input=normal, version=1, width=2, mode='raw')
        assert status == 200
        result = desk.api('inspect', input=inline(wire))[1]
        assert result['block_count'] == 4 and result['version'] == 1
        assert desk.api('repack', input=normal, version=1, mode='zlib')[0] == 422
        assert result['semantic_id'] == desk.api('inspect', input=normal)[1]['semantic_id']
        return result
    if workflow == 'receive':
        with ThreadPoolExecutor(max_workers=2) as pool:
            mixed = pool.submit(desk.api, 'receive', members=[normal, invalid, example('legacy')])
            other = pool.submit(desk.api, 'receive', members=[example('short'), example('long')])
            results = [item.result()[1]['members'] for item in (mixed, other)]
        assert [[row['accepted'] for row in group] for group in results] == [[True, False, True], [False, True]]
        return {'accepted': [[row['accepted'] for row in group] for group in results]}
    if workflow == 'receive-dedupe':
        return run_receive_dedupe(desk)
    raise ValueError(workflow)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='复演真实本地 HTTP 工作流')
    parser.add_argument('workflow', choices=('compile', 'inspect', 'lookup', 'browse', 'coverage', 'compare', 'csv', 'blocks', 'repack', 'receive', 'receive-dedupe'))
    with local_workshop() as desk:
        print(json.dumps(run(desk, parser.parse_args().workflow), ensure_ascii=False))
