"""术语审阅续读：确认记录、跨版本一致性核对与确认位置推进。

审阅者在固定筛选前缀与固定审阅语言下按页查读。每确认一页，记录中落定每条键的
实际查读证据（请求键、别名终点、实际命中语言、逐字显示文本、回退标记）与确认
游标（最后一个已确认键）。另一工位交来新版词包时，``resume`` 在同一前缀下把
全部已确认证据放到新包上重新查读，并核对已审区间（到游标键为止的前缀窗口）的
键集合：

* 证据三元组全部相同且区间无插入/删除 -> ``current``，从游标之后给出新版剩余页；
* 存在插入、删除或实际查读变化 -> ``review_required``，给出最早受影响键与变化明细，
  记录位置不推进，审阅者从该键重新检查。

记录以 JSON 文档落地到审阅状态目录（可由 ``LEXMORTISE_REVIEW_DIR`` 或
``ReviewStore(root)`` 指定），也可以随请求整体回传，因此另一个客户端仅凭同一份
记录文件即可继续。
"""
from bisect import bisect_left
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import threading

from .faults import Rejected
from .lookup import Lookup

RECORD_SCHEMA = 'lexmortise.review-record/1'
PREFIX_RE = re.compile(r'[a-z0-9.]{0,96}\Z')
RECORD_ID_RE = re.compile(r'[A-Za-z0-9_-]{1,64}\Z')
MAX_PAGE = 200


def now_stamp():
    return datetime.now(timezone.utc).isoformat(timespec='seconds').replace('+00:00', 'Z')


def new_record_id():
    import secrets
    return 'rev_' + secrets.token_hex(6)


def validate_prefix(prefix):
    if not isinstance(prefix, str) or not PREFIX_RE.fullmatch(prefix):
        raise Rejected('browse_options')
    return prefix


def validate_page_limit(limit):
    if type(limit) is not int or not 1 <= limit <= MAX_PAGE:
        raise Rejected('browse_options')
    return limit


def bundle_snapshot(bundle):
    return dict(wire_id=bundle.wire_id, semantic_id=bundle.semantic_id,
                 version=bundle.version, rows=len(bundle.entries), bytes=bundle.size,
                 languages=list(bundle.languages))


def prefix_keys(bundle, prefix):
    """Return every key matching ``prefix`` in global byte order."""
    entries = bundle.entries
    start = bisect_left(entries, prefix, key=lambda row: row.key)
    stop = bisect_left(entries, prefix + '{', key=lambda row: row.key)
    return [row.key for row in entries[start:stop]]


def observation(hit):
    return dict(key=hit['key'], terminal=hit['terminal'], language=hit['language'],
                text=hit['text'], fallback=hit['fallback'])


def read_observations(bundle, language, keys):
    """Actual read projection for each request key, using one alias graph pass."""
    reader = Lookup(bundle, language)
    result = []
    for key in keys:
        hit = reader.get(key)
        if hit is None:
            raise Rejected('review_key_missing')
        result.append(observation(hit))
    return result


def _require_string(value, field):
    if not isinstance(value, str) or not value:
        raise Rejected('review_record')
    return value


def normalize_record(document):
    """Validate a client-supplied or stored record and return a clean copy."""
    if not isinstance(document, dict) or document.get('schema') != RECORD_SCHEMA:
        raise Rejected('review_record')
    rid = document.get('id')
    if not isinstance(rid, str) or not RECORD_ID_RE.fullmatch(rid):
        raise Rejected('review_record')
    prefix = validate_prefix(document.get('prefix'))
    language = document.get('language')
    if not isinstance(language, str) or not re.fullmatch(r'[a-z][a-z0-9]*(?:-[a-z0-9]+)*', language):
        raise Rejected('review_record')
    page_size = document.get('page_size')
    if type(page_size) is not int or not 1 <= page_size <= MAX_PAGE:
        raise Rejected('review_record')
    raw_confirmed = document.get('confirmed')
    if not isinstance(raw_confirmed, list):
        raise Rejected('review_record')
    confirmed = []
    previous_key = None
    for item in raw_confirmed:
        if not isinstance(item, dict):
            raise Rejected('review_record')
        key = _require_string(item.get('key'), 'key')
        if previous_key is not None and key <= previous_key:
            raise Rejected('review_record')
        previous_key = key
        obs = {
            'key': key,
            'terminal': _require_string(item.get('terminal'), 'terminal'),
            'language': _require_string(item.get('language'), 'language'),
            'text': item.get('text'),
            'fallback': item.get('fallback'),
        }
        if not isinstance(obs['text'], str) or not isinstance(obs['fallback'], bool):
            raise Rejected('review_record')
        confirmed.append(obs)
    cursor = document.get('cursor')
    if confirmed:
        if not isinstance(cursor, dict) or cursor.get('last_key') != confirmed[-1]['key'] \
                or cursor.get('count') != len(confirmed):
            raise Rejected('review_record')
        cursor = {'last_key': confirmed[-1]['key'], 'count': len(confirmed)}
    elif cursor is not None:
        raise Rejected('review_record')
    baseline = document.get('baseline')
    if not isinstance(baseline, dict) or not isinstance(baseline.get('wire_id'), str):
        raise Rejected('review_record')
    record = {
        'schema': RECORD_SCHEMA,
        'id': rid,
        'created_at': document.get('created_at') if isinstance(document.get('created_at'), str) else now_stamp(),
        'updated_at': document.get('updated_at') if isinstance(document.get('updated_at'), str) else now_stamp(),
        'prefix': prefix,
        'language': language,
        'page_size': page_size,
        'status': document.get('status') if document.get('status') in ('reviewing', 'complete') else 'reviewing',
        'baseline': baseline,
        'confirmed': confirmed,
        'cursor': cursor,
        'checkpoints': document.get('checkpoints') if isinstance(document.get('checkpoints'), list) else [],
    }
    return record


class ReviewStore:
    """Durable per-record JSON store under one local state directory."""

    def __init__(self, root=None):
        default_root = Path(os.environ.get('LEXMORTISE_REVIEW_DIR')
                            or (Path.home() / '.lexmortise' / 'review-records'))
        self.root = Path(root) if root else default_root
        self._lock = threading.Lock()

    def path_for(self, record_id):
        if not isinstance(record_id, str) or not RECORD_ID_RE.fullmatch(record_id):
            raise Rejected('review_record_missing')
        return self.root / (record_id + '.json')

    def save(self, record):
        payload = json.dumps(record, ensure_ascii=False, indent=2, sort_keys=False) + '\n'
        with self._lock:
            self.root.mkdir(parents=True, exist_ok=True)
            target = self.path_for(record['id'])
            temporary = target.with_name(target.name + f'.tmp-{os.getpid()}')
            try:
                temporary.write_text(payload, encoding='utf-8')
                os.replace(temporary, target)
            finally:
                try:
                    temporary.unlink()
                except FileNotFoundError:
                    pass
        return record

    def load(self, record_id):
        target = self.path_for(record_id)
        try:
            document = json.loads(target.read_text(encoding='utf-8'))
        except FileNotFoundError:
            raise Rejected('review_record_missing') from None
        except (ValueError, OSError):
            raise Rejected('review_record') from None
        return normalize_record(document)

    def list(self):
        if not self.root.exists():
            return []
        items = []
        for target in sorted(self.root.glob('*.json')):
            try:
                document = json.loads(target.read_text(encoding='utf-8'))
                items.append(dict(id=document.get('id', target.stem),
                                  updated_at=document.get('updated_at'),
                                  prefix=document.get('prefix'),
                                  language=document.get('language'),
                                  confirmed=len(document.get('confirmed', [])),
                                  last_key=(document.get('cursor') or {}).get('last_key')))
            except (ValueError, OSError, AttributeError):
                continue
        return items


STORE = ReviewStore()


def resolve_record(data, store):
    document = data.get('record')
    if document is not None:
        if not isinstance(document, dict):
            raise Rejected('review_record')
        return normalize_record(document)
    record_id = data.get('record_id')
    if not isinstance(record_id, str) or not record_id:
        raise Rejected('review_record_missing')
    return store.load(record_id)


def _page_after(keys, cursor_key, limit):
    """Slice of ordered prefix keys strictly after the confirmation cursor."""
    if cursor_key is None:
        return keys[:limit], keys[limit:]
    try:
        index = keys.index(cursor_key)
    except ValueError:
        raise Rejected('review_cursor_missing') from None
    return keys[index + 1:index + 1 + limit], keys[index + 1 + limit:]


def start_review(store, bundle, data):
    prefix = validate_prefix(data.get('prefix', ''))
    language = data.get('language')
    if not isinstance(language, str) or language not in bundle.languages:
        raise Rejected('requested_language')
    limit = validate_page_limit(data.get('limit', 30))
    keys = prefix_keys(bundle, prefix)
    page_keys = keys[:limit]
    page = read_observations(bundle, language, page_keys)
    stamp = now_stamp()
    record = {
        'schema': RECORD_SCHEMA,
        'id': new_record_id(),
        'created_at': stamp,
        'updated_at': stamp,
        'prefix': prefix,
        'language': language,
        'page_size': limit,
        'status': 'reviewing',
        'baseline': bundle_snapshot(bundle),
        'confirmed': [],
        'cursor': None,
        'checkpoints': [],
    }
    store.save(record)
    return dict(record=record, count=len(keys), page=page,
                has_more=len(keys) > len(page),
                next_key=page[-1]['key'] if page else None)


def confirm_page(store, bundle, data):
    record = resolve_record(data, store)
    keys = prefix_keys(bundle, record['prefix'])
    cursor_key = record['cursor']['last_key'] if record['cursor'] else None
    page_keys, _ = _page_after(keys, cursor_key, record['page_size'])
    page = read_observations(bundle, record['language'], page_keys)
    record['confirmed'].extend(page)
    if page:
        record['cursor'] = {'last_key': page[-1]['key'], 'count': len(record['confirmed'])}
    stamp = now_stamp()
    record['updated_at'] = stamp
    record['checkpoints'].append({
        'at': stamp, 'wire_id': bundle.wire_id, 'semantic_id': bundle.semantic_id,
        'last_key': record['cursor']['last_key'] if record['cursor'] else None,
        'count': len(record['confirmed']),
    })
    if record['cursor'] and record['cursor']['count'] >= len(keys):
        record['status'] = 'complete'
    store.save(record)
    following_keys, _ = _page_after(keys, record['cursor']['last_key'] if record['cursor'] else None,
                                    record['page_size'])
    next_page = read_observations(bundle, record['language'], following_keys)
    return dict(record=record, confirmed_page=page, cursor=record['cursor'],
                count=len(keys), has_more=bool(following_keys), next_page=next_page)


def _read_window(bundle, language, keys):
    if language in bundle.languages:
        return read_observations(bundle, language, keys), True
    return [dict(key=key, terminal=None, language=None, text=None, fallback=None) for key in keys], False


def assess(record, bundle):
    """Compare the confirmed evidence and reviewed boundary against ``bundle``."""
    prefix = record['prefix']
    language = record['language']
    page_size = record['page_size']
    all_keys = prefix_keys(bundle, prefix)
    key_set = set(all_keys)
    old_confirmed = record['confirmed']
    old_keys = [item['key'] for item in old_confirmed]
    language_available = language in bundle.languages
    reader = Lookup(bundle, language) if language_available else None

    # No confirmation position yet: there is nothing to reconcile; hand out the first page.
    if not old_confirmed:
        first_keys = all_keys[:page_size]
        first_page, available = _read_window(bundle, language, first_keys)
        return dict(status='current', reason=None, record_id=record['id'], prefix=prefix,
                    language=language, page_size=page_size, cursor=None,
                    baseline=record['baseline'], current=bundle_snapshot(bundle),
                    count=len(all_keys),
                    verified=dict(confirmed=0, unchanged=0, affected=0),
                    language_available=available, earliest_affected_key=None, changes=[],
                    next_page=first_page, next_page_keys=first_keys,
                    has_more=len(all_keys) > page_size, focus_key=None,
                    restart_page=[], restart_keys=[])

    changes = []
    unchanged = 0
    for stored in old_confirmed:
        key = stored['key']
        old_view = {field: stored[field] for field in ('key', 'terminal', 'language', 'text', 'fallback')}
        if key not in key_set:
            changes.append(dict(kind='deleted', key=key, old=old_view, new=None,
                                reasons=['removed']))
            continue
        if reader is None:
            changes.append(dict(kind='changed', key=key, old=old_view, new=None,
                                reasons=['language_contract']))
            continue
        hit = reader.get(key)
        current = observation(hit)
        reasons = []
        if current['terminal'] != stored['terminal']:
            reasons.append('terminal_changed')
        if current['language'] != stored['language']:
            reasons.append('language_changed')
        if current['text'] != stored['text']:
            reasons.append('text_changed')
        if reasons:
            changes.append(dict(kind='changed', key=key, old=old_view, new=current, reasons=reasons))
        else:
            unchanged += 1

    boundary = old_keys[-1] if old_keys else None
    segment = [key for key in all_keys if boundary is None or key <= boundary]
    old_set = set(old_keys)
    for key in segment:
        if key in old_set:
            continue
        hit = reader.get(key) if reader is not None else None
        new_view = observation(hit) if hit is not None else None
        changes.append(dict(kind='inserted', key=key, old=None, new=new_view,
                            reasons=['inserted']))

    changes.sort(key=lambda row: row['key'])
    affected_keys = [row['key'] for row in changes]
    earliest = min(affected_keys) if affected_keys else None
    stale = bool(changes)
    if stale and any('language_contract' in row['reasons'] for row in changes):
        reason = 'language_contract'
    elif stale:
        reason = 'review_changed'
    else:
        reason = None

    # Clean continuation: the next page after the old cursor in the new snapshot.
    if boundary is not None and boundary in key_set:
        cursor_index = all_keys.index(boundary)
        continuation_keys = all_keys[cursor_index + 1:cursor_index + 1 + page_size]
        has_more = cursor_index + 1 + page_size < len(all_keys)
    else:
        continuation_keys = all_keys[:page_size]
        has_more = len(all_keys) > page_size
    next_page, _ = _read_window(bundle, language, continuation_keys)

    # Re-check window: start at the earliest affected key so the reviewer lands there.
    restart_keys = []
    if earliest is not None:
        focus_index = bisect_left(all_keys, earliest)
        restart_keys = all_keys[focus_index:focus_index + page_size]
    restart_page, _ = _read_window(bundle, language, restart_keys)

    return dict(status='review_required' if stale else 'current', reason=reason,
                record_id=record['id'], prefix=prefix, language=language, page_size=page_size,
                cursor=record['cursor'], baseline=record['baseline'], current=bundle_snapshot(bundle),
                count=len(all_keys),
                verified=dict(confirmed=len(old_confirmed), unchanged=unchanged,
                              affected=len(changes)),
                language_available=language_available,
                earliest_affected_key=earliest, changes=changes,
                next_page=next_page, next_page_keys=continuation_keys, has_more=has_more,
                focus_key=earliest, restart_page=restart_page, restart_keys=restart_keys)


def resume_review(store, bundle, data):
    # Assessment is read-only against the record: a new version never moves the cursor.
    record = resolve_record(data, store)
    return assess(record, bundle)


def verify_record(store, bundle, data):
    record = resolve_record(data, store)
    result = dict(record=record, ok=True, confirmed=len(record['confirmed']),
                  cursor=record['cursor'])
    if bundle is not None:
        reader = Lookup(bundle, record['language'])
        matched = 0
        mismatches = []
        for stored in record['confirmed']:
            hit = reader.get(stored['key'])
            current = observation(hit) if hit is not None else None
            expected = {field: stored[field] for field in ('key', 'terminal', 'language', 'text', 'fallback')}
            if current == expected:
                matched += 1
            else:
                mismatches.append(dict(key=stored['key'], expected=expected, actual=current))
        result['recheck'] = dict(wire_id=bundle.wire_id, semantic_id=bundle.semantic_id,
                                 total=len(record['confirmed']), matched=matched,
                                 mismatches=mismatches, ok=not mismatches)
        result['ok'] = not mismatches
    return result
