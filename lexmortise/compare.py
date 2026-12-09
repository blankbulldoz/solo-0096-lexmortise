from .faults import Rejected
from .viewpoint import language_view


def compare(left, right, limit, language=None):
    if type(limit) is not int or not 0 <= limit <= 200:
        raise Rejected('compare_options')
    before = {row.key: row for row in left.entries}
    after = {row.key: row for row in right.entries}
    changes = []
    totals = dict(added=0, removed=0, changed=0, identical=0)
    for key in sorted(before.keys() | after.keys()):
        if key not in before:
            kind = 'added'
        elif key not in after:
            kind = 'removed'
        elif before[key] != after[key]:
            kind = 'changed'
        else:
            kind = 'identical'
        totals[kind] += 1
        if kind != 'identical' and len(changes) < limit:
            changes.append(dict(key=key, kind=kind))
    result = dict(identical=left.semantic_id == right.semantic_id,
                  language_contract_changed=left.languages != right.languages,
                  totals=totals, changes=changes)
    if language is not None:
        result['language_view'] = language_view(left, right, language, limit)
    return result
