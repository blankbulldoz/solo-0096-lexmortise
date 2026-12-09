"""Reproduce the local receiving workflows against an isolated HTTP instance."""
import argparse
import base64
from contextlib import contextmanager
from concurrent.futures import ThreadPoolExecutor
import json
import tempfile
from pathlib import Path
import threading
from urllib.error import HTTPError
from urllib.request import urlopen

from . import review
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
    if workflow == 'review':
        return review_walkthrough(desk)
    raise ValueError(workflow)


def _review_long_manifest(total=83):
    entries = []
    for index in range(1, total + 1):
        tag = f'{index:04d}'
        entries.append({'key': f'review.long.k{tag}', 'texts': {
            'en': f'Review long term {tag} · synonymous workstation sheet line {index}.',
            'zh': f'审阅长词 {tag} · 同义长词表第 {index} 条，供翻页核对。'}})
    return {'languages': ['en', 'zh'], 'entries': entries}


def review_walkthrough(desk):
    """End-to-end review continuation across package versions (task r007 scenario)."""
    state_dir = Path(tempfile.mkdtemp(prefix='lexmortise-review-state-'))
    review.STORE = review.ReviewStore(state_dir)
    second = HTTPDesk(desk.address)  # 换一个客户端：独立的 HTTP 客户端对象

    def compile_pack(manifest, **options):
        status, wire = desk.api('compile', manifest=manifest, **options)
        assert status == 200, wire
        assert isinstance(wire, bytes) and wire
        return wire

    def lookup_rows(client, wire, keys, language='zh'):
        rows = {}
        for key in keys:
            status, payload = client.api('lookup', input=inline(wire), key=key, language=language)
            assert status == 200, payload
            rows[key] = payload['hit']
        return rows

    # ---- 1. 工位小包 + 多跳别名：前缀 s 下首页 3 键，审阅语言 zh ----
    base_doc = workshop()
    status, started = desk.api('review/start', input=example('workshop'),
                               prefix='s', language='zh', limit=3)
    assert status == 200, started
    assert started['count'] == 4
    first_keys = ['screen.glow', 'sensor.wake', 'shortcut.lock']
    assert [row['key'] for row in started['page']] == first_keys
    chained = next(row for row in started['page'] if row['key'] == 'shortcut.lock')
    assert chained['terminal'] == 'door.lock' and chained['language'] == 'zh'
    assert chained['text'] == '门已锁定' and chained['fallback'] is False
    for row in started['page']:  # 审阅页的实际查读与 /lookup 逐字一致
        _, hit = desk.api('lookup', input=example('workshop'), key=row['key'], language='zh')
        assert (hit['hit']['terminal'], hit['hit']['language'], hit['hit']['text'],
                hit['hit']['fallback']) == (row['terminal'], row['language'], row['text'], row['fallback'])
    status, confirmed = desk.api('review/confirm', record=started['record'],
                                 input=example('workshop'))
    assert status == 200, confirmed
    workshop_record = confirmed['record']
    assert [item['key'] for item in workshop_record['confirmed']] == first_keys
    assert workshop_record['cursor'] == {'last_key': 'shortcut.lock', 'count': 3}
    assert [row['key'] for row in confirmed['next_page']] == ['status.secure']

    # 1a. 新版只改前缀之外的终点 door.lock（revision 样例）-> 已审多跳别名显示变化
    status, stale = second.api('review/resume', record=workshop_record, input=example('revision'))
    assert status == 200, stale
    assert stale['status'] == 'review_required', stale
    assert stale['earliest_affected_key'] == 'shortcut.lock', stale['earliest_affected_key']
    change = next(row for row in stale['changes'] if row['key'] == 'shortcut.lock')
    assert change['kind'] == 'changed' and change['reasons'] == ['text_changed']
    assert change['old']['text'] == '门已锁定' and change['new']['text'] == '门锁已闭合'
    assert change['old']['terminal'] == change['new']['terminal'] == 'door.lock'
    assert stale['restart_page'][0]['key'] == 'shortcut.lock'
    assert stale['restart_page'][0]['text'] == '门锁已闭合'

    # 1b. 对照版只改尚未读到的 power.ready（在筛选前缀之外）-> 原样接续，看到剩余项
    untouched_doc = json.loads(json.dumps(base_doc, ensure_ascii=False))
    for entry in untouched_doc['entries']:
        if entry['key'] == 'power.ready':
            entry['texts']['zh'] = '电源就绪 · 新版只改未审术语'
    untouched_wire = compile_pack(untouched_doc)
    status, fresh = second.api('review/resume', record=workshop_record, input=inline(untouched_wire))
    assert status == 200, fresh
    assert fresh['status'] == 'current' and fresh['earliest_affected_key'] is None
    assert fresh['verified'] == {'confirmed': 3, 'unchanged': 3, 'affected': 0}
    assert [row['key'] for row in fresh['next_page']] == ['status.secure']
    assert fresh['next_page'][0]['text'] == '门已锁定'
    _, power_hit = desk.api('lookup', input=inline(untouched_wire), key='power.ready', language='zh')
    assert power_hit['hit']['text'] == '电源就绪 · 新版只改未审术语'
    assert stale['status'] != fresh['status']  # 两次处理必须不同

    # ---- 2. 83 条同义长词表的两种封装，首页 47 条，交替翻页到 83 条 ----
    prefix = 'review.long.'
    keys83 = [f'review.long.k{i:04d}' for i in range(1, 84)]
    page1, page2 = keys83[:47], keys83[47:]
    assert len(page1) == 47 and len(page2) == 36
    doc83 = _review_long_manifest()
    wire_legacy = compile_pack(doc83, version=1, width=7, mode='raw')        # 旧封装：v1 原样、7 条/块
    wire_current = compile_pack(doc83, version=2, width=13, mode='zlib')   # 新封装：v2 压缩、13 条/块
    _, info_legacy = desk.api('inspect', input=inline(wire_legacy))
    _, info_current = desk.api('inspect', input=inline(wire_current))
    assert (info_legacy['rows'], info_current['rows']) == (83, 83)
    assert (info_legacy['version'], info_current['version']) == (1, 2)
    assert (info_legacy['block_count'], info_current['block_count']) == (12, 7)
    assert info_legacy['semantic_id'] == info_current['semantic_id']  # 两种封装词义同一

    status, started_long = desk.api('review/start', input=inline(wire_legacy),
                                    prefix=prefix, language='zh', limit=47)
    assert status == 200, started_long
    assert started_long['count'] == 83
    assert [row['key'] for row in started_long['page']] == page1
    for index, row in enumerate(started_long['page'], start=1):
        assert row['terminal'] == row['key'] and row['language'] == 'zh' and row['fallback'] is False
        assert row['text'] == f'审阅长词 {index:04d} · 同义长词表第 {index} 条，供翻页核对。'
    page1_hits = lookup_rows(desk, wire_legacy, page1)
    for row in started_long['page']:  # 首页每键的实际查询结果核对
        hit = page1_hits[row['key']]
        assert (hit['terminal'], hit['language'], hit['text'], hit['fallback']) == (
            row['terminal'], row['language'], row['text'], row['fallback'])

    status, confirmed_long = desk.api('review/confirm', record=started_long['record'],
                                      input=inline(wire_legacy))
    assert status == 200, confirmed_long
    record47 = confirmed_long['record']
    assert len(record47['confirmed']) == 47
    assert record47['cursor'] == {'last_key': page1[-1], 'count': 47}
    assert [row['key'] for row in confirmed_long['confirmed_page']] == page1
    assert [row['key'] for row in confirmed_long['next_page']] == page2

    # 审阅记录落地为可交接的 JSON 文件；服务端状态目录里也有同一份记录
    handoff_dir = state_dir / 'handoff'
    handoff_dir.mkdir(parents=True, exist_ok=True)
    record_file = handoff_dir / 'first-page-confirmation.json'
    record_file.write_text(json.dumps(record47, ensure_ascii=False, indent=2), encoding='utf-8')

    # ---- 3. 换一个客户端，用同一份记录继续，并复核已确认内容 ----
    get_status, stored_record = second.request(API + 'review/records/' + record47['id'])
    assert get_status == 200 and stored_record['id'] == record47['id']
    assert len(stored_record['confirmed']) == 47 and stored_record['cursor']['last_key'] == page1[-1]
    file_record = json.loads(record_file.read_text(encoding='utf-8'))
    status, verify_file = second.api('review/verify', record=file_record, input=inline(wire_legacy))
    assert status == 200 and verify_file['ok']
    assert verify_file['recheck']['total'] == 47 and verify_file['recheck']['matched'] == 47
    status, verify_id = second.api('review/verify', record_id=record47['id'], input=inline(wire_legacy))
    assert status == 200 and verify_id['recheck']['ok'] and verify_id['recheck']['matched'] == 47

    # 交替到另一种封装续读：47 条确认证据仍一致，给出 48..83 的实际查询页
    status, alt_pack = second.api('review/resume', record=record47, input=inline(wire_current))
    assert status == 200, alt_pack
    assert alt_pack['status'] == 'current' and alt_pack['verified']['unchanged'] == 47
    assert alt_pack['baseline']['wire_id'] != alt_pack['current']['wire_id']
    assert alt_pack['baseline']['semantic_id'] == alt_pack['current']['semantic_id']
    assert [row['key'] for row in alt_pack['next_page']] == page2
    page2_hits = lookup_rows(second, wire_current, page2)
    for row in alt_pack['next_page']:
        hit = page2_hits[row['key']]
        assert (hit['terminal'], hit['language'], hit['text'], hit['fallback']) == (
            row['terminal'], row['language'], row['text'], row['fallback'])
        index = int(row['key'][-4:])
        assert row['text'] == f'审阅长词 {index:04d} · 同义长词表第 {index} 条，供翻页核对。'

    # ---- 4. 同一第一页记录，试新版 V1：已审区间加一键、删一键，总数与页末键不变 ----
    doc_v1 = json.loads(json.dumps(doc83, ensure_ascii=False))
    doc_v1['entries'] = [entry for entry in doc_v1['entries'] if entry['key'] != 'review.long.k0020']
    doc_v1['entries'].append({'key': 'review.long.k0000', 'texts': {
        'en': 'Review inserted zero · added inside the reviewed window.',
        'zh': '审阅插入零号 · 在已审区间开头新增的键。'}})
    wire_v1 = compile_pack(doc_v1, version=2, width=11, mode='auto')
    status, browse_v1 = desk.api('browse', input=inline(wire_v1), prefix=prefix, limit=200)
    assert status == 200, browse_v1
    assert browse_v1['count'] == 83  # 加一删一，条目总数保持 83
    browse_v1_keys = [row['key'] for row in browse_v1['entries']]
    assert browse_v1_keys[46] == 'review.long.k0047'  # 第 47 条页末键原样
    assert 'review.long.k0000' in browse_v1_keys and 'review.long.k0020' not in browse_v1_keys

    status, trial_v1 = second.api('review/resume', record=file_record, input=inline(wire_v1))
    assert status == 200, trial_v1
    assert trial_v1['status'] == 'review_required', trial_v1
    assert trial_v1['earliest_affected_key'] == 'review.long.k0000', trial_v1['earliest_affected_key']
    v1_changes = {row['key']: row for row in trial_v1['changes']}
    assert v1_changes['review.long.k0000']['kind'] == 'inserted'
    assert v1_changes['review.long.k0020']['kind'] == 'deleted'
    assert v1_changes['review.long.k0000']['new']['text'] == '审阅插入零号 · 在已审区间开头新增的键。'
    assert trial_v1['restart_page'][0]['key'] == 'review.long.k0000'
    assert trial_v1['restart_page'][0]['text'].startswith('审阅插入零号')
    assert trial_v1['verified'] == {'confirmed': 47, 'unchanged': 46, 'affected': 2}
    # 核对结论不推进记录位置
    status, after_v1 = second.request(API + 'review/records/' + record47['id'])
    assert after_v1['cursor'] == {'last_key': 'review.long.k0047', 'count': 47}
    assert len(after_v1['confirmed']) == 47

    # 坏包无法推进位置：resume 与 confirm 都在整包核验阶段被拒，游标原样
    status, bad_resume = second.api('review/resume', record=file_record, input=example('short'))
    assert status == 422 and bad_resume['error']['code'] == 'seal_mismatch', (status, bad_resume)
    status, bad_confirm = second.api('review/confirm', record=file_record, input=example('prefix'))
    assert status == 422 and bad_confirm['error']['code'] == 'prefix_span', (status, bad_confirm)
    status, after_bad = second.request(API + 'review/records/' + record47['id'])
    assert after_bad['cursor'] == {'last_key': 'review.long.k0047', 'count': 47}
    assert len(after_bad['confirmed']) == 47
    status, malformed = second.api('review/resume', record={'schema': 'other'}, input=inline(wire_v1))
    assert status == 422 and malformed['error']['code'] == 'review_record'
    status, missing = second.api('review/resume', record_id='rev_does_not_exist', input=inline(wire_v1))
    assert status == 404 and missing['error']['code'] == 'review_record_missing'

    # ---- 5. 同一第一页记录，试新版 V2：只改页末之后的 k0050 ----
    doc_v2 = json.loads(json.dumps(doc83, ensure_ascii=False))
    for entry in doc_v2['entries']:
        if entry['key'] == 'review.long.k0050':
            entry['texts']['zh'] = '审阅长词 0050 · 页末之后改译（新版未审区间）。'
    wire_v2 = compile_pack(doc_v2, version=2, width=17, mode='zlib')
    status, trial_v2 = second.api('review/resume', record=file_record, input=inline(wire_v2))
    assert status == 200, trial_v2
    assert trial_v2['status'] == 'current' and trial_v2['earliest_affected_key'] is None
    assert trial_v2['verified'] == {'confirmed': 47, 'unchanged': 47, 'affected': 0}
    assert 'confirmed' not in trial_v2  # 未受影响时不把已审页重新交回审阅者
    assert [row['key'] for row in trial_v2['next_page']] == page2
    changed_50 = next(row for row in trial_v2['next_page'] if row['key'] == 'review.long.k0050')
    assert changed_50['text'] == '审阅长词 0050 · 页末之后改译（新版未审区间）。'
    _, hit_v2_50 = desk.api('lookup', input=inline(wire_v2), key='review.long.k0050', language='zh')
    assert hit_v2_50['hit']['text'] == changed_50['text']
    _, hit_old_50 = desk.api('lookup', input=inline(wire_legacy), key='review.long.k0050', language='zh')
    assert hit_old_50['hit']['text'].startswith('审阅长词 0050 · 同义长词表')

    # ---- 6. 顺着另一种封装完成第二页确认，83 键序完整，记录可整体复核 ----
    status, done = desk.api('review/confirm', record=record47, input=inline(wire_current))
    assert status == 200, done
    record83 = done['record']
    assert [item['key'] for item in record83['confirmed']] == keys83
    assert record83['cursor'] == {'last_key': 'review.long.k0083', 'count': 83}
    assert done['has_more'] is False and done['next_page'] == []
    status, final_verify = second.api('review/verify', record=record83, input=inline(wire_current))
    assert status == 200 and final_verify['recheck']['ok']
    assert final_verify['recheck']['matched'] == 83 and final_verify['recheck']['total'] == 83
    # 交接文件始终是第一页确认记录，未被后续推进改写
    handoff_doc = json.loads(record_file.read_text(encoding='utf-8'))
    assert len(handoff_doc['confirmed']) == 47 and handoff_doc['cursor']['last_key'] == page1[-1]

    # ---- 7. 随仓 3072 条同义长词表 long(v2) / long-legacy(v1) 两种封装交替翻页 ----
    big_prefix = 'panel.indicator.l'
    big_first = [f'panel.indicator.l{i:04d}' for i in range(47)]
    big_second = [f'panel.indicator.l{i:04d}' for i in range(47, 94)]
    status, big_start = desk.api('review/start', input=example('long'),
                                 prefix=big_prefix, language='zh', limit=47)
    assert status == 200, big_start
    assert big_start['count'] == 3072 and [row['key'] for row in big_start['page']] == big_first
    for row in big_start['page']:  # 含 index%4==3 的多跳别名，逐键核对真实查读
        status, hit = desk.api('lookup', input=example('long'), key=row['key'], language='zh')
        assert status == 200
        assert (hit['hit']['terminal'], hit['hit']['language'], hit['hit']['text']) == (
            row['terminal'], row['language'], row['text'])
    alias_0003 = next(row for row in big_start['page'] if row['key'] == 'panel.indicator.l0003')
    assert alias_0003['terminal'] == 'panel.indicator.l0002'
    status, big_conf = desk.api('review/confirm', record=big_start['record'], input=example('long'))
    assert status == 200, big_conf
    big_record = big_conf['record']
    assert big_record['cursor'] == {'last_key': 'panel.indicator.l0046', 'count': 47}
    assert [row['key'] for row in big_conf['next_page']] == big_second
    # 换到旧封装 long-legacy 做续读核对：语义同一 -> current，第二页 47 键逐键一致
    status, big_resume = second.api('review/resume', record=big_record, input=example('long-legacy'))
    assert status == 200, big_resume
    assert big_resume['status'] == 'current' and big_resume['verified']['unchanged'] == 47
    assert [row['key'] for row in big_resume['next_page']] == big_second
    for row in big_resume['next_page']:
        status, hit = second.api('lookup', input=example('long-legacy'), key=row['key'], language='zh')
        assert status == 200
        assert (hit['hit']['terminal'], hit['hit']['language'], hit['hit']['text']) == (
            row['terminal'], row['language'], row['text'])
    # 第二页确认落在旧封装上，记录累计 94 键且键序严格连续，整份记录可在旧封装上复核
    status, big_done = desk.api('review/confirm', record=big_record, input=example('long-legacy'))
    assert status == 200, big_done
    assert [item['key'] for item in big_done['record']['confirmed']] == big_first + big_second
    status, big_verify = second.api('review/verify', record=big_done['record'], input=example('long-legacy'))
    assert status == 200 and big_verify['recheck']['matched'] == 94

    return {
        'workshop_contrast': {
            'prefix': 's', 'language': 'zh', 'reviewed': first_keys,
            'endpoint_outside_prefix': 'door.lock',
            'alias_update': {'status': stale['status'], 'earliest_affected_key': stale['earliest_affected_key'],
                             'shortcut_zh': change['new']['text']},
            'unread_only_update': {'status': fresh['status'], 'earliest_affected_key': fresh['earliest_affected_key'],
                                   'continuation': [row['key'] for row in fresh['next_page']]}},
        'long83_alternation': {
            'total': 83, 'first_page': 47, 'rest_page': 36,
            'encapsulations': [dict(version=info_legacy['version'], blocks=info_legacy['block_count'], width=7),
                               dict(version=info_current['version'], blocks=info_current['block_count'], width=13)],
            'semantic_identity_equal': info_legacy['semantic_id'] == info_current['semantic_id'],
            'confirmed_total': len(record83['confirmed']),
            'final_recheck_matched': final_verify['recheck']['matched']},
        'cross_client': {'get_by_id_status': get_status,
                         'file_record_verify_matched': verify_file['recheck']['matched'],
                         'id_record_verify_matched': verify_id['recheck']['matched'],
                         'record_file': str(record_file)},
        'variant_add_delete': {'status': trial_v1['status'],
                               'earliest_affected_key': trial_v1['earliest_affected_key'],
                               'inserted': 'review.long.k0000', 'deleted': 'review.long.k0020',
                               'count_kept': browse_v1['count'], 'page_end_kept': browse_v1_keys[46],
                               'cursor_after_assessment': after_v1['cursor']},
        'variant_after_page_end': {'status': trial_v2['status'],
                                   'earliest_affected_key': trial_v2['earliest_affected_key'],
                                   'continuation_keys': len(trial_v2['next_page']),
                                   'k0050_new_text': changed_50['text']},
        'bad_package': {'resume_code': bad_resume['error']['code'],
                         'confirm_code': bad_confirm['error']['code'],
                         'cursor_after_rejection': after_bad['cursor']},
        'shipped_long_alternation': {'samples': ['long(v2,w48)', 'long-legacy(v1,w48)'],
                                     'prefix': big_prefix, 'first_page': 47, 'second_page': 47,
                                     'confirmed_total': len(big_done['record']['confirmed']),
                                     'recheck_matched': big_verify['recheck']['matched'],
                                     'alias_l0003_terminal': alias_0003['terminal']},
    }


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='复演真实本地 HTTP 工作流')
    parser.add_argument('workflow', choices=('compile', 'inspect', 'lookup', 'browse', 'coverage', 'compare', 'csv', 'blocks', 'repack', 'receive', 'review'))
    with local_workshop() as desk:
        print(json.dumps(run(desk, parser.parse_args().workflow), ensure_ascii=False))
