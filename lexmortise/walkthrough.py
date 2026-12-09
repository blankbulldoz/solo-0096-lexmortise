"""Reproduce the local receiving workflows against an isolated HTTP instance."""
import argparse
import base64
from contextlib import contextmanager
from concurrent.futures import ThreadPoolExecutor
import json
import statistics
import threading
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from .examples import sample, supplement, workshop, workshop_supplement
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

    def attachment(self, route, **body):
        """Return status, headers and bytes for one attachment-producing call."""
        encoded = json.dumps(body, ensure_ascii=False).encode('utf-8')
        request = Request(self.address + API + route, encoded,
                          {'Content-Type': 'application/json'})
        try:
            response = urlopen(request, timeout=5)
        except HTTPError as error:
            response = error
        with response:
            return response.status, response.headers, response.read()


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
    if workflow == 'overlay':
        return overlay_walkthrough(desk, normal, invalid)
    if workflow == 'overlay-budget':
        return overlay_budget(desk)
    raise ValueError(workflow)


def overlay_walkthrough(desk, base, invalid):
    delta = workshop_supplement()
    status, headers, wire = desk.attachment('overlay', input=base, supplement=delta)
    assert status == 200 and headers.get('Content-Disposition', '').startswith('attachment')
    direct = desk.api('lookup', input=inline(wire), key='door.lock', language='zh')[1]['hit']
    alias = desk.api('lookup', input=inline(wire), key='direct.lock', language='zh')[1]['hit']
    chained = desk.api('lookup', input=inline(wire), key='shortcut.lock', language='zh')[1]['hit']
    assert direct['text'] == alias['text'] == chained['text'] == '门锁已锁定'
    assert direct['terminal'] == alias['terminal'] == chained['terminal'] == 'door.lock'
    unchanged = desk.api('lookup', input=inline(wire), key='screen.glow', language='ja')[1]['hit']
    assert unchanged['text'] == 'Screen glow' and unchanged['fallback']
    added, replaced = headers['X-Lexmortise-Added'], headers['X-Lexmortise-Replaced']
    assert added == 'direct.lock' and replaced == 'door.lock'
    kind_change = {'languages': ['en', 'zh', 'ja'],
                   'entries': [{'key': 'door.lock', 'target': 'shortcut.lock'}]}
    assert reject(desk, base, kind_change) == 'supplement_kind_change'
    assert reject(desk, base, {'entries': [{'key': 'x', 'target': 'missing.key'}]}) == 'alias_missing'
    assert reject(desk, base, {'entries': [{'key': 'x', 'target': 'x'}]}) == 'alias_cycle'
    assert reject(desk, invalid, delta) == 'prefix_span'
    assert reject(desk, example('short'), delta) == 'seal_mismatch'
    assert reject(desk, base, {'entries': [{'key': 'door.lock', 'texts': {'fr': 'Porte'}}]}) == 'supplement_text_languages'
    assert reject(desk, base, {'languages': ['en', 'zh'], 'entries': [
        {'key': 'door.lock', 'texts': {'zh': '门锁已锁定'}}]}) == 'supplement_languages'
    status, report = desk.api('overlay', input=base, supplement=delta, deliver=False)
    assert status == 200 and report['added'] == ['direct.lock'] and report['replaced'] == ['door.lock']
    assert report['base_wire_id'] == desk.api('inspect', input=base)[1]['wire_id']
    unchanged_directory = report['languages'] == desk.api('inspect', input=base)[1]['languages']
    assert unchanged_directory
    status, headers, recovered = desk.attachment('overlay', input=base, supplement=delta)
    assert status == 200 and len(recovered) > 0
    base_id = desk.api('inspect', input=base)[1]['semantic_id']
    assert desk.api('inspect', input=inline(recovered))[1]['semantic_id'] != base_id
    return {'terminal': direct['terminal'], 'zh': direct['text'], 'alias': alias['text'],
            'chained': chained['text'], 'unchanged': unchanged['text'], 'added': report['added'],
            'replaced': report['replaced'], 'rows': report['rows'], 'recovered': len(recovered)}


def reject(desk, base, delta):
    status, _, payload = desk.attachment('overlay', input=base, supplement=delta)
    assert status == 422
    return json.loads(payload)['error']['code']


def overlay_budget(desk):
    """Five end-to-end deliveries over the 3072-row table, median under budget."""
    base, delta = inline(sample('long')), supplement('long')
    timings = []
    for _ in range(5):
        started = time.perf_counter()
        status, headers, wire = desk.attachment('overlay', input=base, supplement=delta)
        assert status == 200 and len(wire) > 0
        timings.append((time.perf_counter() - started) * 1000)
    assert headers['X-Lexmortise-Added'] == 'panel.indicator.l0002.entry'
    assert headers['X-Lexmortise-Replaced'] == 'panel.indicator.l0002'
    hit = desk.api('lookup', input=inline(wire), key='panel.indicator.l0002.entry', language='zh')[1]['hit']
    assert hit['terminal'] == 'panel.indicator.l0002' and hit['text'].startswith('指示灯 0002 · 升级后')
    median = statistics.median(timings)
    assert median <= 500
    return {'median_ms': round(median, 2), 'samples_ms': [round(value, 2) for value in timings]}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='复演真实本地 HTTP 工作流')
    parser.add_argument('workflow', choices=('compile', 'inspect', 'lookup', 'browse', 'coverage', 'compare', 'csv', 'blocks', 'repack', 'receive', 'overlay', 'overlay-budget'))
    with local_workshop() as desk:
        print(json.dumps(run(desk, parser.parse_args().workflow), ensure_ascii=False))
