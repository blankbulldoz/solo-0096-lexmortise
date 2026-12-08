from bisect import bisect_left
import re

from .faults import Rejected


def browse(bundle, prefix, limit):
    if not isinstance(prefix, str) or not re.fullmatch(r'[a-z0-9.]{0,96}', prefix) or type(limit) is not int or not 1 <= limit <= 200:
        raise Rejected('browse_options')
    entries = bundle.entries
    start = bisect_left(entries, prefix, key=lambda row: row.key)
    stop = bisect_left(entries, prefix + '{', key=lambda row: row.key)
    return {'count': stop - start, 'entries': [dict(key=row.key, target=row.target,
            languages=[lang for lang, _ in row.texts]) for row in entries[start:min(stop, start + limit)]]}
