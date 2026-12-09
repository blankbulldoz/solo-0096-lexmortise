"""Reproduce the local receiving workflows against an isolated HTTP instance."""
import argparse
import base64
from contextlib import contextmanager
from concurrent.futures import ThreadPoolExecutor
import json
import threading
import time
import unicodedata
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
    if workflow == 'reverse':
        sentence = 'Café 网络已连接'
        decomposed = unicodedata.normalize('NFD', sentence)
        direct = desk.api('reverse', input=example('cafe'), text=sentence, language='zh')
        assert direct[0] == 200
        (group,) = direct[1]['groups']
        assert group['language'] == 'zh' and not group['fallback']
        assert [hit['terminal'] for hit in group['endpoints']] == ['wifi.cafe', 'wifi.relay']
        assert group['endpoints'][0]['keys'] == ['wifi.cafe', 'wifi.cafe.panel', 'wifi.cafe.tile']
        assert group['endpoints'][0]['text'] == sentence
        assert group['endpoints'][1]['text'] == decomposed and decomposed != sentence
        same = desk.api('reverse', input=example('cafe'), text=decomposed, language='zh')[1]
        assert same == direct[1]
        for altered in (sentence.replace('C', 'c'), ' ' + sentence, sentence.replace('网', '網')):
            empty = desk.api('reverse', input=example('cafe'), text=altered, language='zh')
            assert empty[0] == 200 and empty[1]['groups'] == []
        full = desk.api('reverse', input=example('cafe'), text=sentence, language='zh', fallback=True)[1]
        assert [row['language'] for row in full['groups']] == ['zh', 'en']
        fallen = full['groups'][1]
        assert fallen['fallback'] and fallen['endpoints'] == [
            {'terminal': 'wifi.notice', 'keys': ['wifi.notice', 'wifi.notice.badge'], 'text': sentence}]
        rejected = desk.api('reverse', input=example('prefix'), text=sentence, language='zh')
        assert rejected[0] == 422 and 'groups' not in rejected[1]
        again = desk.api('reverse', input=example('cafe'), text=sentence, language='zh', fallback=True)[1]
        assert again == full
        probe = '指示灯 0002 · 切换模式前请检查外壳。'
        desk.api('reverse', input=example('long'), text=probe, language='zh', fallback=True)
        timings, hits = [], None
        for _ in range(5):
            start = time.perf_counter()
            status, hits = desk.api('reverse', input=example('long'), text=probe, language='zh', fallback=True)
            timings.append(time.perf_counter() - start)
            assert status == 200
        endpoint = hits['groups'][0]['endpoints'][0]
        assert endpoint['terminal'] == 'panel.indicator.l0002'
        assert endpoint['keys'] == ['panel.indicator.l0002', 'panel.indicator.l0003']
        median = sorted(timings)[len(timings) // 2]
        assert median <= 0.25, timings
        return {'collision': [hit['terminal'] for hit in group['endpoints']],
                'fallback_group': fallen['endpoints'][0]['terminal'],
                'median_ms': round(median * 1000, 2)}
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


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='复演真实本地 HTTP 工作流')
    parser.add_argument('workflow', choices=('compile', 'inspect', 'lookup', 'reverse', 'browse', 'coverage', 'compare', 'csv', 'blocks', 'repack', 'receive'))
    with local_workshop() as desk:
        print(json.dumps(run(desk, parser.parse_args().workflow), ensure_ascii=False))
