from .faults import Rejected
from .graph import terminals


def effective_views(bundle, language):
    """Resolve every request key to what a user of language actually sees."""
    endpoints = terminals(bundle.entries)
    source = bundle.languages[0]
    views = {}
    for entry in bundle.entries:
        terminal = endpoints[entry.key]
        values = dict(terminal.texts)
        actual = language if language in values else source
        views[entry.key] = {'terminal': terminal.key, 'language': actual, 'text': values[actual]}
    return views


def language_view(left, right, language, limit):
    if not isinstance(language, str):
        raise Rejected('requested_language')
    in_left = language in left.languages
    in_right = language in right.languages
    if not in_left and not in_right:
        raise Rejected('requested_language')
    if in_left != in_right:
        return {'language': language, 'available': False, 'only_in': 'left' if in_left else 'right'}
    before = effective_views(left, language)
    after = effective_views(right, language)
    totals = dict(added=0, removed=0, changed=0, identical=0,
                  text_changed=0, language_changed=0, terminal_changed=0)
    changes = []
    for key in sorted(before.keys() | after.keys()):
        old = before.get(key)
        new = after.get(key)
        if old is None:
            reasons = ['added']
            totals['added'] += 1
        elif new is None:
            reasons = ['removed']
            totals['removed'] += 1
        else:
            reasons = []
            if old['text'] != new['text']:
                reasons.append('text_changed')
            elif old['language'] != new['language']:
                reasons.append('language_changed')
            if old['terminal'] != new['terminal']:
                reasons.append('terminal_changed')
            if reasons:
                totals['changed'] += 1
                for reason in reasons:
                    totals[reason] += 1
            else:
                totals['identical'] += 1
        if reasons and len(changes) < limit:
            changes.append({'key': key, 'reasons': reasons, 'left': old, 'right': new})
    return {'language': language, 'available': True, 'totals': totals, 'changes': changes}
