"""Reproduce the local receiving workflows against an isolated HTTP instance."""
import argparse
import base64
from contextlib import contextmanager
from concurrent.futures import ThreadPoolExecutor
import json
import threading
import time
from urllib.error import HTTPError
from urllib.request import urlopen

from .examples import workshop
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
        assert 'language_view' not in equal and equal['identical']
        assert different['changes'] == [{'key': 'door.lock', 'kind': 'changed'}]
        assert desk.api('compare', left=normal, right=invalid)[0] == 422
        assert desk.api('compare', left=normal, right=invalid, language='zh')[0] == 422
        zh = desk.api('compare', left=normal, right=example('revision'),
                      language='zh')[1]['language_view']
        assert zh['available'] and zh['language'] == 'zh'
        assert zh['totals'] == dict(added=0, removed=0, changed=3, identical=4,
                                    text_changed=3, language_changed=0, terminal_changed=0)
        by_key = {row['key']: row for row in zh['changes']}
        assert sorted(by_key) == ['door.lock', 'shortcut.lock', 'status.secure']
        direct = by_key['door.lock']
        assert direct['reasons'] == ['text_changed']
        assert direct['left'] == dict(terminal='door.lock', language='zh', text='门已锁定')
        assert direct['right'] == dict(terminal='door.lock', language='zh', text='门锁已闭合')
        for alias in ('status.secure', 'shortcut.lock'):
            row = by_key[alias]
            assert row['reasons'] == ['text_changed'] and row['left']['text'] == '门已锁定'
            assert row['right']['text'] == '门锁已闭合' and row['left']['language'] == 'zh'
            assert row['left']['terminal'] == row['right']['terminal'] == 'door.lock'
        assert by_key['status.secure']['left']['terminal'] == 'door.lock'
        assert by_key['shortcut.lock']['left']['terminal'] == 'door.lock'  # 两级别名仍解析到直接词终点
        # 从工位清单制一对合法包：一个键保持显示文字但改用直接译文，另一个别名换到同文同语言的不同终点。
        baseline = workshop()
        modified = json.loads(json.dumps(baseline, ensure_ascii=False))
        modified['entries'] = [
            entry for entry in modified['entries'] if entry['key'] not in ('status.secure', 'shortcut.lock')
        ]
        modified['entries'].append({'key': 'status.secure', 'texts': {'en': 'Door locked', 'ja': 'ドア施錠済み'}})
        modified['entries'].append({'key': 'shortcut.lock', 'target': 'door.backup'})
        modified['entries'].append({'key': 'door.backup', 'texts': {'en': 'Door locked', 'zh': '门已锁定'}})
        base_wire = desk.api('compile', manifest=baseline)[1]
        modified_wire = desk.api('compile', manifest=modified)[1]
        left, right = inline(base_wire), inline(modified_wire)
        structure = desk.api('compare', left=left, right=right)[1]
        assert structure['totals'] == dict(added=1, removed=0, changed=2, identical=5)
        ja_view = desk.api('compare', left=left, right=right, language='ja')[1]['language_view']
        ja_rows = {row['key']: row for row in ja_view['changes']}
        assert ja_rows['status.secure']['reasons'] == ['text_changed', 'terminal_changed']
        assert ja_rows['status.secure']['left'] == dict(terminal='door.lock', language='en', text='Door locked')
        assert ja_rows['status.secure']['right'] == dict(terminal='status.secure', language='ja',
                                                         text='ドア施錠済み')
        assert ja_rows['shortcut.lock']['reasons'] == ['terminal_changed']
        assert ja_rows['shortcut.lock']['left']['text'] == ja_rows['shortcut.lock']['right']['text'] == 'Door locked'
        assert ja_rows['shortcut.lock']['left']['language'] == ja_rows['shortcut.lock']['right']['language'] == 'en'
        assert ja_rows['shortcut.lock']['left']['terminal'] == 'door.lock'
        assert ja_rows['shortcut.lock']['right']['terminal'] == 'door.backup'
        zh_view = desk.api('compare', left=left, right=right, language='zh')[1]['language_view']
        zh_rows = {row['key']: row for row in zh_view['changes']}
        assert zh_rows['status.secure']['reasons'] == ['text_changed', 'terminal_changed']
        assert zh_rows['shortcut.lock']['reasons'] == ['terminal_changed']
        assert zh_rows['shortcut.lock']['left']['text'] == zh_rows['shortcut.lock']['right']['text'] == '门已锁定'
        assert zh_rows['shortcut.lock']['left']['language'] == zh_rows['shortcut.lock']['right']['language'] == 'zh'
        # 语言仅存在于其中一侧时标明无法按该视角对照。
        no_ja = json.loads(json.dumps(baseline, ensure_ascii=False))
        no_ja['languages'] = ['en', 'zh']
        no_ja['entries'] = [entry for entry in no_ja['entries'] if entry['key'] != 'power.ready']
        no_ja['entries'].append({'key': 'power.ready', 'texts': {'en': 'Power ready', 'zh': '电源就绪'}})
        no_ja_wire = inline(desk.api('compile', manifest=no_ja)[1])
        one_sided = desk.api('compare', left=normal, right=no_ja_wire, language='ja')[1]['language_view']
        assert one_sided == dict(language='ja', available=False, only_in='left')
        other_side = desk.api('compare', left=no_ja_wire, right=normal, language='ja')[1]['language_view']
        assert other_side == dict(language='ja', available=False, only_in='right')
        assert desk.api('compare', left=normal, right=example('legacy'), language='fr')[0] == 422
        # 长词表两种同义封装，两个请求顺序都应报告零项。
        for order in (('long', 'long-legacy'), ('long-legacy', 'long')):
            packed = desk.api('compare', left=example(order[0]), right=example(order[1]),
                              language='zh')[1]
            assert packed['totals'] == dict(added=0, removed=0, changed=0, identical=3072)
            view = packed['language_view']
            assert view['available'] and view['changes'] == []
            assert view['totals'] == dict(added=0, removed=0, changed=0, identical=3072,
                                          text_changed=0, language_changed=0, terminal_changed=0)
        durations = []
        for _ in range(5):
            start = time.perf_counter()
            desk.api('compare', left=example('long'), right=example('long-legacy'), language='zh')
            durations.append((time.perf_counter() - start) * 1000)
        median = sorted(durations)[2]
        assert median <= 400, durations
        return {'equal': equal['totals'], 'changed': different['changes'],
                'language_totals': zh['totals'], 'median_ms': round(median, 2)}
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


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='复演真实本地 HTTP 工作流')
    parser.add_argument('workflow', choices=('compile', 'inspect', 'lookup', 'browse', 'coverage', 'compare', 'csv', 'blocks', 'repack', 'receive'))
    with local_workshop() as desk:
        print(json.dumps(run(desk, parser.parse_args().workflow), ensure_ascii=False))
