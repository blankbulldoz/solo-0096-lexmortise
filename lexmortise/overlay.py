"""Apply an increment-only supplement manifest to a frozen base bundle.

The base bundle is immutable.  A supplement may add terminology or update
already existing direct texts; it may also add aliases or re-point an existing
alias.  It may never change a term's kind, and it may not change the language
contract of the base.  Every resulting bundle is encoded and read back before
it is offered for delivery.
"""
from . import grammar
from .build import verified_pack
from .faults import Rejected
from .graph import terminals
from .limits import MAX_LANGS, MAX_ROWS
from .model import Entry


def read_supplement(document, languages):
    """Parse the delta-only manifest against the base language directory."""
    if not isinstance(document, dict) or 'entries' not in document or set(document) > {'languages', 'entries'}:
        raise Rejected('supplement_shape')
    declared = document.get('languages')
    if declared is not None:
        if not isinstance(declared, list) or not 1 <= len(declared) <= MAX_LANGS:
            raise Rejected('supplement_languages')
        values = tuple(grammar.language(value) for value in declared)
        if len(set(values)) != len(values):
            raise Rejected('language_duplicate')
        if values != tuple(languages):
            raise Rejected('supplement_languages')
    raw_entries = document['entries']
    if not isinstance(raw_entries, list) or not 1 <= len(raw_entries) <= MAX_ROWS:
        raise Rejected('supplement_rows')
    entries = []
    seen = set()
    for item in raw_entries:
        if not isinstance(item, dict) or set(item) not in ({'key', 'texts'}, {'key', 'target'}):
            raise Rejected('supplement_entry')
        name = grammar.key(item['key'])
        if name in seen:
            raise Rejected('supplement_duplicate')
        seen.add(name)
        if 'target' in item:
            entries.append(Entry(name, target=grammar.key(item['target'])))
            continue
        values = item['texts']
        if not isinstance(values, dict) or not values or not set(values) <= set(languages):
            raise Rejected('supplement_text_languages')
        entries.append(Entry(name, tuple(sorted((lang, grammar.text(value)) for lang, value in values.items()))))
    return tuple(entries)


def merge(base, supplement_document):
    """Return merged entries plus the two delivery key lists."""
    languages = base.languages
    supplement = read_supplement(supplement_document, languages)
    before = {row.key: row for row in base.entries}
    merged = dict(before)
    added, replaced = set(), set()
    for row in supplement:
        previous = before.get(row.key)
        if previous is not None and (previous.target is None) != (row.target is None):
            raise Rejected('supplement_kind_change')
        if row.target is not None:
            merged[row.key] = Entry(row.key, target=row.target)
        elif previous is not None and previous.target is None:
            values = dict(previous.texts)
            values.update(dict(row.texts))
            merged[row.key] = Entry(row.key, tuple(sorted(values.items())))
        else:
            if languages[0] not in dict(row.texts):
                raise Rejected('supplement_source')
            merged[row.key] = row
        if previous is None:
            added.add(row.key)
        elif merged[row.key] != previous:
            replaced.add(row.key)
    if len(merged) > MAX_ROWS:
        raise Rejected('row_count')
    keys = set(merged)
    for row in merged.values():
        if row.target is not None and row.target not in keys:
            raise Rejected('alias_missing')
    ordered = tuple(merged[name] for name in sorted(merged))
    terminals(ordered)
    return languages, ordered, sorted(added), sorted(replaced)


def apply_overlay(base, supplement_document, **options):
    """Merge, encode and re-read one increment delivery."""
    languages, entries, added, replaced = merge(base, supplement_document)
    pack_options = dict(version=base.version, width=base.blocks[0].count, mode='auto')
    pack_options.update(options)
    wire, bundle = verified_pack(languages, entries, **pack_options)
    report = dict(added=added, replaced=replaced, languages=list(bundle.languages),
                  version=bundle.version, rows=len(bundle.entries), block_count=len(bundle.blocks),
                  size=bundle.size, wire_id=bundle.wire_id, semantic_id=bundle.semantic_id,
                  base_wire_id=base.wire_id)
    return wire, report
