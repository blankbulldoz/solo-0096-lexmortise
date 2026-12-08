from . import grammar
from .faults import Rejected
from .graph import terminals
from .limits import MAX_LANGS, MAX_ROWS
from .model import Entry


def read_manifest(document):
    if not isinstance(document, dict) or set(document) != {'languages', 'entries'}:
        raise Rejected('manifest_shape')
    raw_languages, raw_entries = document['languages'], document['entries']
    if not isinstance(raw_languages, list) or not 1 <= len(raw_languages) <= MAX_LANGS:
        raise Rejected('language_count')
    languages = tuple(grammar.language(item) for item in raw_languages)
    if len(set(languages)) != len(languages):
        raise Rejected('language_duplicate')
    if not isinstance(raw_entries, list) or not 1 <= len(raw_entries) <= MAX_ROWS:
        raise Rejected('row_count')
    entries = {}
    source = languages[0]
    for item in raw_entries:
        if not isinstance(item, dict) or set(item) not in ({'key', 'texts'}, {'key', 'target'}):
            raise Rejected('entry_shape')
        name = grammar.key(item['key'])
        if name in entries:
            raise Rejected('key_duplicate')
        if 'target' in item:
            entries[name] = Entry(name, target=grammar.key(item['target']))
        else:
            values = item['texts']
            if not isinstance(values, dict) or source not in values or not values.keys() <= set(languages):
                raise Rejected('text_languages')
            entries[name] = Entry(name, tuple(sorted((lang, grammar.text(value)) for lang, value in values.items())))
    ordered = tuple(entries[name] for name in sorted(entries))
    terminals(ordered)
    return languages, ordered
