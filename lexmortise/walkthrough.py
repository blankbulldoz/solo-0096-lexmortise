"""Reproduce the local receiving workflows against an isolated HTTP instance."""
import argparse
import base64
from contextlib import contextmanager
from concurrent.futures import ThreadPoolExecutor
import json
import threading
from urllib.error import HTTPError
from urllib.request import urlopen

from .examples import workshop
from .report import render_report
from .server import API, WorkshopServer


def example(name):
    return {'sample': name}


def inline(wire):
    return {'bytes': base64.b64encode(wire).decode('ascii')}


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
    raise ValueError(workflow)


def base_roster(deny=False):
    """三工位主线 + 两工位独立线；两条主线交接都引用改译术语 door.lock。"""
    middle_candidate = example('prefix') if deny else example('revision')
    return {
        'stations': [
            {'id': 's1', 'line': 'main', 'label': '主线首工位',
             'current': example('workshop'), 'candidate': example('revision')},
            {'id': 's2', 'line': 'main', 'label': '主线中间工位',
             'current': example('legacy'), 'candidate': middle_candidate},
            {'id': 's3', 'line': 'main', 'label': '主线末工位',
             'current': example('workshop'), 'candidate': example('revision')},
            {'id': 't1', 'line': 'independent', 'label': '独立线首工位',
             'current': example('workshop'), 'candidate': example('legacy')},
            {'id': 't2', 'line': 'independent', 'label': '独立线末工位',
             'current': example('legacy'), 'candidate': example('workshop')},
        ],
        'handoffs': [
            {'id': 'h1', 'line': 'main', 'label': '主线首交接',
             'fallback_allowed': True,
             'ends': [{'station': 's1', 'key': 'shortcut.lock', 'language': 'zh'},
                      {'station': 's2', 'key': 'status.secure', 'language': 'zh'}]},
            {'id': 'h2', 'line': 'main', 'label': '主线末交接',
             'fallback_allowed': False if deny else True,
             'ends': [{'station': 's2', 'key': 'door.lock', 'language': 'zh'},
                      {'station': 's3', 'key': 'shortcut.lock', 'language': 'zh'}]},
            {'id': 'h3', 'line': 'independent', 'label': '独立线交接',
             'fallback_allowed': True,
             'ends': [{'station': 't1', 'key': 'screen.glow', 'language': 'ja'},
                      {'station': 't2', 'key': 'screen.glow', 'language': 'ja'}]},
        ],
    }


def _verify_observation(desk, roster, updated_ids, row):
    """绕开计划结果，按各端当前在用包独立发起真实 lookup 复核。"""
    specs = {item['id']: item for item in roster['stations']}
    for end in row['ends']:
        spec = specs[end['station']]['candidate'] if end['station'] in updated_ids \
            else specs[end['station']]['current']
        status, payload = desk.api('lookup', input=spec, key=end['key'], language=end['language'])
        assert status == 200, payload
        hit = payload['hit']
        assert hit['terminal'] == end['terminal']
        assert hit['language'] == end['hit_language']
        assert hit['text'] == end['text']
        assert hit['fallback'] == end['fallback']
        inspect_status, identity = desk.api('inspect', input=spec)
        assert inspect_status == 200 and identity['wire_id'] == end['wire_id']
        assert identity['semantic_id'] == end['semantic_id']


def replay_rollout(desk, roster, title):
    status, result = desk.api('rollout', roster=roster)
    assert status == 200, result
    handoffs = result['handoffs']
    # 初始状态：原状可交接，独立线交接点开放。
    for row in result['initial']['handoffs']:
        assert row['status'] == 'open'
        _verify_observation(desk, roster, set(), row)
    updated = set()
    for step in result['plan']['steps']:
        assert step['station'] not in updated
        updated.add(step['station'])
        assert step['closed_main_count'] <= 1
        independent = [row for row in step['handoffs'] if row['line'] == 'independent']
        assert all(row['status'] == 'open' for row in independent)
        for row in step['handoffs']:
            _verify_observation(desk, roster, updated, row)
        for closure in step['closures']:
            point = next(item for item in handoffs if item['id'] == closure['handoff'])
            if point['line'] == 'main':
                pending = closure['resume_when'].get('after_stations_updated')
                assert pending
    # 终态复核。
    for row in result['final']['handoffs']:
        _verify_observation(desk, roster, updated, row)
    assert result['final']['closed_independent_count'] == 0
    assert {item['station'] for item in result['delivered']} == updated
    text = render_report(result, title)
    return result, text


def run_rollout(desk, workflow):
    if workflow == 'rollout':
        result, text = replay_rollout(desk, base_roster(), '词包分批上线重放（完整计划）')
        plan = result['plan']
        assert plan['complete'] and plan['step_count'] == 5
        order = [step['station'] for step in plan['steps']]
        assert order.index('s2') != 0  # 中间工位先更新会同时关闭两处主线交接
        assert order[0] in ('s1', 's3')
        # 两条主线交接在过程中都曾关闭，最终全部恢复开放。
        history = {row['id'] for step in plan['steps'] for row in step['handoffs']
                   if row['status'] == 'closed'}
        assert history == {'h1', 'h2'}
        assert all(row['status'] == 'open' for row in result['final']['handoffs'])
        return {'complete': True, 'steps': order, 'delivered':
                [item['station'] for item in result['delivered']], 'report': text}
    if workflow == 'rollout-lock':
        roster = dict(base_roster(), restrictions={'keep_open': ['h1']})
        result, text = replay_rollout(desk, roster, '本班强制 h1 开放的重放')
        plan = result['plan']
        assert not plan['complete']
        order = [step['station'] for step in plan['steps']]
        # 主线无法全量更新；s1/s2 待处理，s3 与独立线仍可推进。
        assert 's1' not in order and 's2' not in order
        assert set(order) == {'s3', 't1', 't2'}
        pending = {item['station'] for item in result['pending']}
        assert pending == {'s1', 's2'}
        assert all(any(block['code'] == 'would_close_keep_open' for block in item['blocked_by'])
                   for item in result['pending'] if item['station'] == 's1')
        return {'complete': False, 'steps': order,
                'delivered': [item['station'] for item in result['delivered']],
                'pending': sorted(pending), 'report': text}
    if workflow == 'rollout-deny':
        result, text = replay_rollout(desk, base_roster(deny=True),
                                      '中间工位坏包与禁止回退名单重放')
        plan = result['plan']
        assert not plan['complete']
        order = [step['station'] for step in plan['steps']]
        assert set(order) == {'t1', 't2'}
        pending = {item['station']: item for item in result['pending']}
        assert set(pending) == {'s1', 's2', 's3'}
        assert pending['s2']['rejection'] == {'code': 'prefix_span', 'offset': 0,
                                              'scope': 'expanded', 'block': 13}
        assert pending['s2']['blocked_by'][0]['code'] == 'candidate_rejected'
        h2 = next(item for item in result['handoffs'] if item['id'] == 'h2')
        assert h2['fallback_allowed'] is False
        # 真实查词演示回退语义：zh 实译、ja 缺译回退到源语言 en。
        zh_status, zh = desk.api('lookup', input=example('workshop'),
                                 key='door.lock', language='zh')
        ja_status, ja = desk.api('lookup', input=example('workshop'),
                                 key='door.lock', language='ja')
        assert zh_status == ja_status == 200
        assert zh['hit']['fallback'] is False and ja['hit']['fallback'] is True
        assert ja['hit']['language'] == 'en'
        probe = ('\n### 禁止回退探针（真实查词）\n'
                 f"- zh 请求：命中语言 {zh['hit']['language']}，文字「{zh['hit']['text']}」，"
                 f"回退={zh['hit']['fallback']}\n"
                 f"- ja 请求：命中语言 {ja['hit']['language']}，文字「{ja['hit']['text']}」，"
                 f"回退={ja['hit']['fallback']}；h2 禁止回退，此类命中将判失配。")
        return {'complete': False, 'steps': order,
                'delivered': [item['station'] for item in result['delivered']],
                'pending': sorted(pending), 'report': text + probe}
    raise ValueError(workflow)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='复演真实本地 HTTP 工作流')
    parser.add_argument('workflow', choices=(
        'compile', 'inspect', 'lookup', 'browse', 'coverage', 'compare', 'csv', 'blocks',
        'repack', 'receive', 'rollout', 'rollout-lock', 'rollout-deny'))
    with local_workshop() as desk:
        name = parser.parse_args().workflow
        if name.startswith('rollout'):
            print(json.dumps(run_rollout(desk, name), ensure_ascii=False, indent=2))
        else:
            print(json.dumps(run(desk, name), ensure_ascii=False))
