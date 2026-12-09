"""按文案精确反查：规范等价归并查询，回显保留词包原文。"""
import unicodedata

from . import grammar
from .faults import Rejected
from .graph import terminals


def canonical(text):
    return unicodedata.normalize('NFC', text)


def reverse(bundle, language, text, fallback=False):
    if not isinstance(language, str) or language not in bundle.languages:
        raise Rejected('requested_language')
    if type(fallback) is not bool:
        raise Rejected('reverse_options')
    wanted = canonical(grammar.text(text))
    source = bundle.languages[0]
    endpoints = terminals(bundle.entries)
    reachable = {}
    for entry in bundle.entries:
        reachable.setdefault(endpoints[entry.key].key, []).append(entry.key)
    collisions = {}
    for entry in bundle.entries:
        if entry.target is not None:
            continue
        values = dict(entry.texts)
        if language in values:
            actual, stored = language, values[language]
        elif fallback:
            actual, stored = source, values[source]
        else:
            continue
        if canonical(stored) == wanted:
            hit = dict(terminal=entry.key, keys=sorted(reachable[entry.key]), text=stored)
            collisions.setdefault(actual, []).append(hit)
    groups = [dict(language=actual, fallback=actual != language,
                   endpoints=sorted(collisions[actual], key=lambda hit: hit['terminal']))
              for actual in sorted(collisions, key=lambda lang: lang != language)]
    return dict(language=language, fallback=fallback, groups=groups)
