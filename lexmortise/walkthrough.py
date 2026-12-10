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

from .examples import long_manifest, workshop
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

    def timed_api(self, route, body):
        """POST one JSON request and time until the full response body is read."""
        encoded = json.dumps(body, ensure_ascii=False).encode('utf-8')
        request = Request(self.address + API + route, data=encoded,
                          headers={'Content-Type': 'application/json'}, method='POST')
        started = time.perf_counter()
        try:
            response = urlopen(request, timeout=5)
        except HTTPError as error:
            response = error
        with response:
            raw = response.read()
        elapsed_ms = (time.perf_counter() - started) * 1000.0
        payload = json.loads(raw.decode('utf-8')) if response.headers.get_content_type() == 'application/json' else raw
        return response.status, payload, elapsed_ms


def run_subpack(desk):
    """Budgeted sub-pack export: chain closure, skip-and-continue and timing."""
    chain_optional = ['power.ready', 'sensor.wake', 'shortcut.lock']
    small = dict(required=['status.secure'], optional=chain_optional, budget=147)

    # --- Small shared-chain comparison with a fixed budget of exactly 147. ---
    status, plan = desk.api('subpack', input=example('workshop'), **small)
    assert status == 200, plan
    assert plan['bytes'] == 147 and len(base64.b64decode(plan['wire'])) == 147
    assert plan['selected'] == ['door.lock', 'shortcut.lock', 'status.secure']
    assert [row['key'] for row in plan['skipped']] == ['power.ready', 'sensor.wake']
    skipped = {row['key']: row for row in plan['skipped']}
    assert skipped['power.ready']['candidate_bytes'] == 191 and skipped['power.ready']['reason'] == 'budget'
    assert skipped['sensor.wake']['candidate_bytes'] == 170
    shortcut = next(row for row in plan['decisions'] if row['key'] == 'shortcut.lock')
    assert shortcut['status'] == 'selected' and shortcut['added'] == ['shortcut.lock']
    dependency = next(row for row in plan['dependencies'] if row['key'] == 'door.lock')
    assert dependency['shared'] is True and dependency['brought_by'] == ['status.secure', 'shortcut.lock']
    # The downloaded attachment is a complete, re-verifiable pack with the
    # same semantic identity the report claims.
    inspected = desk.api('inspect', input={'bytes': plan['wire']})[1]
    assert inspected['rows'] == 3 and inspected['semantic_id'] == plan['semantic_id']
    zh = desk.api('lookup', input={'bytes': plan['wire']}, key='shortcut.lock', language='zh')[1]['hit']
    ja = desk.api('lookup', input={'bytes': plan['wire']}, key='shortcut.lock', language='ja')[1]['hit']
    assert zh == {'key': 'shortcut.lock', 'terminal': 'door.lock', 'language': 'zh',
                  'text': '门已锁定', 'fallback': False}
    assert ja['terminal'] == 'door.lock' and ja['language'] == 'en' and ja['text'] == 'Door locked' and ja['fallback']
    small_evidence = dict(budget=plan['budget'], bytes=plan['bytes'], selected=plan['selected'],
                          skipped=plan['skipped_keys'], dependencies=plan['dependencies'],
                          lookup_zh=zh, lookup_ja=ja, semantic_id=plan['semantic_id'])

    # --- Boundary: budget exactly the required closure keeps only required. ---
    boundary = dict(small, budget=132)
    status, only_required = desk.api('subpack', input=example('workshop'), **boundary)
    assert status == 200 and only_required['bytes'] == 132
    assert only_required['selected'] == ['door.lock', 'status.secure']
    assert only_required['skipped_keys'] == chain_optional

    # --- Tightened budget: required closure (132) already overflows (131). ---
    tight = dict(small, budget=131)
    status, overflow = desk.api('subpack', input=example('workshop'), **tight)
    assert status == 422 and overflow['error']['code'] == 'required_over_budget'
    error = overflow['error']
    assert error['budget'] == 131 and error['bytes'] == 132 and error['overflow'] == 1
    assert 'wire' not in overflow and 'attachment' not in overflow
    tight_evidence = dict(status=status, code=error['code'], budget=error['budget'],
                          required_bytes=error['bytes'], overflow=error['overflow'],
                          reason=error['reason'])

    # --- Unverified source packs never produce an attachment. ---
    bad_prefix = desk.api('subpack', input=example('prefix'), **small)
    bad_short = desk.api('subpack', input=example('short'), **small)
    assert bad_prefix[0] == 422 and bad_prefix[1]['error']['code'] == 'prefix_span'
    assert bad_short[0] == 422 and bad_short[1]['error']['code'] == 'seal_mismatch'
    invalid_evidence = [bad_prefix[1]['error']['code'], bad_short[1]['error']['code']]

    # --- Same parameters against the two synonymous wrappers. ---
    def wrapped(sample_name):
        status, result = desk.api('subpack', input=example(sample_name), **small)
        assert status == 200, result
        back = desk.api('inspect', input={'bytes': result['wire']})[1]
        assert back['semantic_id'] == result['semantic_id']
        return result
    workshop_plan = wrapped('workshop')
    legacy_plan = wrapped('legacy')
    assert workshop_plan['selected'] == legacy_plan['selected']
    assert workshop_plan['semantic_id'] == legacy_plan['semantic_id']
    assert workshop_plan['wire'] == legacy_plan['wire']  # normalized export packing
    cross_evidence = dict(
        workshop=dict(bytes=workshop_plan['bytes'], semantic_id=workshop_plan['semantic_id'],
                     key_set=workshop_plan['selected']),
        legacy=dict(bytes=legacy_plan['bytes'], semantic_id=legacy_plan['semantic_id'],
                    key_set=legacy_plan['selected']),
        same_key_set=True, same_semantic_id=True, same_wire=True)

    # --- Long built-in vocabulary: first 512 lex keys optional, first alias
    #     required, hard cap 8192 bytes; five identical local requests. ---
    long_keys = sorted(entry['key'] for entry in long_manifest()['entries'])[:512]
    long_rows = {entry['key']: entry for entry in long_manifest()['entries']}
    first_alias = next(key for key in long_keys if long_rows[key].get('target') is not None)
    long_body = dict(input=example('long'), required=[first_alias], optional=long_keys, budget=8192)
    runs_ms = []
    long_plan = None
    for _ in range(5):
        status, result, elapsed = desk.timed_api('subpack', long_body)
        assert status == 200, result
        assert result['bytes'] <= 8192
        runs_ms.append(round(elapsed, 2))
        long_plan = result
    median_ms = round(statistics.median(runs_ms), 2)
    assert median_ms <= 2000, (runs_ms, median_ms)
    long_evidence = dict(optional_keys=len(long_keys), required=first_alias, budget=8192,
                         runs_ms=runs_ms, median_ms=median_ms, count=long_plan['count'],
                         bytes=long_plan['bytes'], skipped=long_plan['skipped_count'],
                         semantic_id=long_plan['semantic_id'])

    return {'small_chain': small_evidence, 'boundary_required_only': {
                'budget': 132, 'bytes': only_required['bytes'], 'selected': only_required['selected']},
            'required_overflow': tight_evidence, 'invalid_inputs': invalid_evidence,
            'cross_wrapper': cross_evidence, 'long_512_timing': long_evidence}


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
    if workflow == 'subpack':
        return run_subpack(desk)
    raise ValueError(workflow)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='复演真实本地 HTTP 工作流')
    parser.add_argument('workflow', choices=('compile', 'inspect', 'lookup', 'browse', 'coverage', 'compare', 'csv', 'blocks', 'repack', 'receive', 'subpack'))
    with local_workshop() as desk:
        print(json.dumps(run(desk, parser.parse_args().workflow), ensure_ascii=False))
