from .faults import Rejected


def terminals(entries):
    rows = {entry.key: entry for entry in entries}
    resolved = {}
    for start in rows:
        cursor = start
        path = {}
        while cursor not in resolved:
            if cursor in path:
                raise Rejected('alias_cycle')
            row = rows.get(cursor)
            if row is None:
                raise Rejected('alias_missing')
            if row.target is None:
                resolved[cursor] = row
                break
            path[cursor] = None
            cursor = row.target
        endpoint = resolved[cursor]
        for name in path:
            resolved[name] = endpoint
    return resolved
